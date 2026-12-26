import json,hashlib,os,time,urllib.request,urllib.error
from pathlib import Path
from tasks import TASKS,ARMS,canon,design,payload
from ops import execute
from oracle import assess,controls
P=Path("evidence");P.mkdir(exist_ok=True)
def write(n,x):(P/(n+".json")).write_text(canon(x))
def call(p):
    raw=canon(p).encode();r=dict(request=p,request_sha256=hashlib.sha256(raw).hexdigest(),status="FAIL",message=None);t=time.monotonic()
    try:
        req=urllib.request.Request("http://127.0.0.1:11434/api/chat",data=raw,headers={"Content-Type":"application/json"},method="POST")
        with urllib.request.urlopen(req,timeout=45) as f:b=f.read(500001)
        if len(b)>500000:raise ValueError("response cap")
        v=json.loads(b);msg=v.get("message",{});assert isinstance(msg,dict)
        r.update(status="RESPONSE",message=msg,prompt_tokens=v.get("prompt_eval_count"),output_tokens=v.get("eval_count"),done_reason=v.get("done_reason"))
    except (ValueError,TypeError,KeyError,OSError,TimeoutError,urllib.error.URLError,AssertionError) as e:r["error_type"]=type(e).__name__
    r["wall_seconds"]=round(time.monotonic()-t,6);return r
def main():
    d=design();write("design",d);write("controls",controls(TASKS,execute));ident=json.loads((P/"runtime-identity.json").read_text())
    assert ident["source_sha"]==os.environ["SOURCE_REVISION"] and ident["model_digest"]=="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
    write("frozen",dict(source_sha=os.environ["SOURCE_REVISION"],design_sha256=hashlib.sha256((P/"design.json").read_bytes()).hexdigest(),identity=ident,tool_policy=d["tool_policy"]))
    rows=[];by={t["id"]:t for t in TASKS}
    for tid,arm,enabled in d["order"]:
        t=by[tid];p=payload(t,arm,enabled);first=call(p);assert first["request_sha256"]==next(x["sha256"] for x in d["first_request_sha256"] if x["task"]==tid and x["arm"]==arm and x["tool"]==enabled)
        r=dict(task=tid,arm=arm,tool=enabled,first=first,tool_accepted=False,tool_output=None,tool_error=None,second=None,proposal=None,verdict=None,passed=False)
        final=first
        if enabled and first["status"]=="RESPONSE":
            calls=first["message"].get("tool_calls",[])
            try:
                if not isinstance(calls,list) or len(calls)!=1:raise ValueError("expected exactly one call")
                output=execute(t,calls[0]);r["tool_accepted"]=True;r["tool_output"]=output
                messages=p["messages"]+[first["message"],{"role":"tool","tool_name":t["op"],"content":canon(output)}]
                final=call(payload(t,arm,enabled,messages,True));r["second"]=final
            except (ValueError,TypeError,KeyError) as e:r["tool_error"]=str(e)
        if final["status"]=="RESPONSE":
            try:r["proposal"]=json.loads(final["message"].get("content",""))
            except (ValueError,TypeError):pass
            r["verdict"]=assess(t,r["proposal"])
            r["passed"]=r["verdict"]["passed"] and (not enabled or r["tool_accepted"] and r["second"] is not None)
        rows.append(r);write("observations",rows)
    summary=[]
    for a in ARMS:
        for e in [False,True]:
            sub=[x for x in rows if x["arm"]==a and x["tool"]==e]
            summary.append(dict(arm=a,tool=e,rows=len(sub),passes=sum(x["passed"] for x in sub),first_responses=sum(x["first"]["status"]=="RESPONSE" for x in sub),accepted_tools=sum(x["tool_accepted"] for x in sub),final_responses=sum(x["second"] is not None and x["second"]["status"]=="RESPONSE" for x in sub),actual_calls=sum(1+int(x["second"] is not None) for x in sub)))
    receipt=dict(source_sha=os.environ["SOURCE_REVISION"],identity=ident,task=d["task_id"],rows=len(rows),actual_calls=sum(1+int(x["second"] is not None) for x in rows),summary=summary,scope=d["scope"],model_or_method_promotion=False)
    for n in ["design","controls","observations","frozen","runtime-identity"]:receipt[n+"_sha256"]=hashlib.sha256((P/(n+".json")).read_bytes()).hexdigest()
    write("receipt",receipt);print("ACTOR_RECEIPT",canon(receipt))
    for x in rows:print("ACTOR_CASE",canon(dict(task=x["task"],arm=x["arm"],tool=x["tool"],tool_accepted=x["tool_accepted"],tool_error=x["tool_error"],proposal=x["proposal"],passed=x["passed"],failures=x["verdict"]["failures"] if x["verdict"] else [])))
if __name__=="__main__":main()
