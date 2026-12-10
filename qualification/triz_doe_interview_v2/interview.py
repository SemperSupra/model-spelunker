import hashlib,json,os,time,urllib.request,urllib.error
from pathlib import Path
from tasks import TASKS,ARMS,canonical,design,payload
from oracle import assess,controls
P=Path("evidence");P.mkdir(exist_ok=True)
def write(name,obj):(P/(name+".json")).write_text(canonical(obj))
def main():
    des=design();write("design",des);write("controls",controls(TASKS))
    identity=json.loads((P/"runtime-identity.json").read_text())
    assert identity["source_sha"]==os.environ["SOURCE_REVISION"] and identity["model_digest"]=="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
    write("frozen-execution",dict(design_sha256=hashlib.sha256((P/"design.json").read_bytes()).hexdigest(),identity=identity,source_sha=os.environ["SOURCE_REVISION"],actor="direct local Ollama /api/chat, no tools",temperature=0,seed=des["seed"],limit=192,timeout=90))
    by={t["id"]:t for t in TASKS};rows=[]
    for tid,arm in des["order"]:
        t=by[tid];request=payload(t,arm);raw=canonical(request).encode();sha=hashlib.sha256(raw).hexdigest();assert sha==next(x["sha256"] for x in des["requests"] if x["task"]==tid and x["arm"]==arm)
        start=time.monotonic();rec=dict(task=tid,arm=arm,request_sha256=sha,request_bytes=len(raw),request=request,status="FAIL",content="",proposal=None,verdict=None)
        try:
            req=urllib.request.Request("http://127.0.0.1:11434/api/chat",data=raw,headers={"Content-Type":"application/json"},method="POST")
            with urllib.request.urlopen(req,timeout=90) as response:data=response.read(500001)
            if len(data)>500000:raise ValueError("response bound")
            v=json.loads(data);content=v.get("message",{}).get("content","")
            if not isinstance(content,str):raise ValueError("response content type")
            rec.update(content=content,done=v.get("done"),done_reason=v.get("done_reason"),prompt_eval_count=v.get("prompt_eval_count"),eval_count=v.get("eval_count"),status="RESPONSE")
            try:rec["proposal"]=json.loads(content)
            except (ValueError,TypeError):rec["parse_error"]=True
            rec["verdict"]=assess(t,rec["proposal"])
        except (urllib.error.URLError,TimeoutError,OSError,ValueError,KeyError) as e:rec.update(error_type=type(e).__name__)
        rec["wall_seconds"]=round(time.monotonic()-start,6);rows.append(rec);write("observations",rows)
    summary={}
    for arm in ARMS:
        sub=[r for r in rows if r["arm"]==arm]
        summary[arm]=dict(calls=len(sub),responses=sum(r["status"]=="RESPONSE" for r in sub),passes=sum(bool(r.get("verdict") and r["verdict"]["passed"]) for r in sub),gate_passes={g:sum(bool(r.get("verdict") and r["verdict"]["gates"].get(g)) for r in sub) for g in ["candidate","baseline","metric","prediction","negative","falsifier"]},prompt_tokens=sum(r.get("prompt_eval_count") or 0 for r in sub),output_tokens=sum(r.get("eval_count") or 0 for r in sub))
    receipt=dict(source_sha=os.environ["SOURCE_REVISION"],identity=identity,task_id=des["task_id"],actual_calls=len(rows),summary=summary,scope=des["scope"],model_or_method_promotion=False)
    for name in ["design","controls","observations","frozen-execution","runtime-identity"]:receipt[name+"_sha256"]=hashlib.sha256((P/(name+".json")).read_bytes()).hexdigest()
    write("receipt",receipt);print("ACTOR_RECEIPT",canonical(receipt))
    for r in rows:print("ACTOR_CASE",canonical(dict(task=r["task"],arm=r["arm"],status=r["status"],proposal=r["proposal"],failures=r["verdict"]["failures"] if r["verdict"] else [],wall_seconds=r["wall_seconds"])))
if __name__=="__main__":main()
