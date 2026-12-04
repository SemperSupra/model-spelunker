import json,hashlib,os,time,urllib.request,urllib.error
from pathlib import Path
from tasks import TASKS,ARMS,canon,initial,follow,payload,design
from oracle import assess,controls
P=Path("evidence");P.mkdir(exist_ok=True)
def write(n,x):(P/(n+".json")).write_text(canon(x))
def call(t,arm,stage,feedback,messages):
    data=payload(messages);raw=canon(data).encode();r=dict(task=t["id"],arm=arm,stage=stage,feedback=feedback,request=data,request_sha256=hashlib.sha256(raw).hexdigest(),content="",proposal=None,verdict=None,status="FAIL")
    start=time.monotonic()
    try:
        req=urllib.request.Request("http://127.0.0.1:11434/api/chat",data=raw,headers={"Content-Type":"application/json"},method="POST")
        with urllib.request.urlopen(req,timeout=45) as response:b=response.read(500001)
        if len(b)>500000:raise ValueError("response cap")
        v=json.loads(b);content=v.get("message",{}).get("content","")
        if not isinstance(content,str):raise ValueError("content type")
        r.update(content=content,status="RESPONSE",prompt_tokens=v.get("prompt_eval_count"),output_tokens=v.get("eval_count"),done_reason=v.get("done_reason"))
        try:r["proposal"]=json.loads(content)
        except (ValueError,TypeError):pass
        r["verdict"]=assess(t,r["proposal"])
    except (urllib.error.URLError,TimeoutError,OSError,ValueError,KeyError) as e:r["error_type"]=type(e).__name__
    r["wall_seconds"]=round(time.monotonic()-start,6)
    return r
def main():
    d=design();write("design",d);write("controls",controls(TASKS))
    ident=json.loads((P/"runtime-identity.json").read_text());assert ident["source_sha"]==os.environ["SOURCE_REVISION"] and ident["model_digest"]=="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
    write("frozen",dict(source_sha=os.environ["SOURCE_REVISION"],design_sha256=hashlib.sha256((P/"design.json").read_bytes()).hexdigest(),identity=ident,rule=d["feedback_rule"]))
    by={t["id"]:t for t in TASKS};first={};rows=[]
    for tid,arm in d["first_order"]:
        t=by[tid];r=call(t,arm,1,"none",initial(t,arm))
        assert r["request_sha256"]==next(x["sha256"] for x in d["first_request_sha256"] if x["task"]==tid and x["arm"]==arm)
        rows.append(r);first[(tid,arm)]=r;write("observations",rows)
    for tid,arm,fb in d["second_order"]:
        prev=first[(tid,arm)];f=prev["verdict"]["failures"] if prev["verdict"] else ["no_valid_response"]
        r=call(by[tid],arm,2,fb,follow(by[tid],arm,prev["content"],fb,f));r["parent_request_sha256"]=prev["request_sha256"];rows.append(r);write("observations",rows)
    summary=[]
    for stage,fb in [(1,"none"),(2,"neutral"),(2,"diagnostic")]:
        for arm in ARMS:
            a=[r for r in rows if r["stage"]==stage and r["feedback"]==fb and r["arm"]==arm]
            passed=lambda x:bool(x["verdict"] and x["verdict"]["passed"])
            summary.append(dict(stage=stage,feedback=fb,arm=arm,calls=len(a),responses=sum(x["status"]=="RESPONSE" for x in a),passes=sum(passed(x) for x in a),repaired=sum(not passed(first[(x["task"],arm)]) and passed(x) for x in a) if stage==2 else 0,regressed=sum(passed(first[(x["task"],arm)]) and not passed(x) for x in a) if stage==2 else 0,prompt_tokens=sum(x.get("prompt_tokens") or 0 for x in a),output_tokens=sum(x.get("output_tokens") or 0 for x in a)))
    r=dict(source_sha=os.environ["SOURCE_REVISION"],identity=ident,task=d["task_id"],actual_calls=len(rows),responses=sum(x["status"]=="RESPONSE" for x in rows),summary=summary,scope=d["scope"],model_or_method_promotion=False)
    for n in ["design","controls","observations","frozen","runtime-identity"]:r[n+"_sha256"]=hashlib.sha256((P/(n+".json")).read_bytes()).hexdigest()
    write("receipt",r);print("ACTOR_RECEIPT",canon(r))
    for x in rows:print("ACTOR_CASE",canon(dict(task=x["task"],arm=x["arm"],stage=x["stage"],feedback=x["feedback"],proposal=x["proposal"],status=x["status"],failures=x["verdict"]["failures"] if x["verdict"] else [],wall_seconds=x["wall_seconds"])))
if __name__=="__main__":main()
