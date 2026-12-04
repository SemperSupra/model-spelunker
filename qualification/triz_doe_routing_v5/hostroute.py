"""Task-bound verified result transport. No model restatement is an authority."""
import hashlib,json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"triz_doe_tools_v4"))
from tasks import TASKS,canon
from ops import execute
from oracle import assess
BASE="cf366486a3bda94397f46ba5e9cf440b7fcb24f8"
def digest(x):return hashlib.sha256(canon(x).encode()).hexdigest()
def context(task,request_sha,call,route):
    if route not in ("observed_actor","direct_control"):raise ValueError("route")
    if len(request_sha)!=64 or any(c not in "0123456789abcdef" for c in request_sha):raise ValueError("request digest")
    t=next((x for x in TASKS if x["id"]==task),None)
    if t is None:raise ValueError("unknown task")
    if not isinstance(call,dict) or not isinstance(call.get("function"),dict):raise ValueError("call")
    f=call["function"]
    if f.get("name")!=t["op"] or f.get("arguments")!={"task_id":task}:raise ValueError("authority")
    # Canonical least-authority call; discard provider-only metadata from execution.
    c={"function":{"name":t["op"],"arguments":{"task_id":task}}}
    return t,c,dict(schema="verified-task-result/v1",source_revision=BASE,task_id=task,task_sha256=digest(t),request_sha256=request_sha,call_sha256=digest(c),route=route)
def mint(task,request_sha,call,route):
    t,c,h=context(task,request_sha,call,route);p=execute(t,c);g=assess(t,p)
    if not g["passed"]:raise ValueError("independent gate")
    body={**h,"result":p,"gate":g}
    return {"body":body,"sha256":digest(body)}
def consume(envelope,task,request_sha,call,route):
    # Expected context supplied from independently admitted task/request, not the envelope.
    t,c,h=context(task,request_sha,call,route)
    if not isinstance(envelope,dict) or set(envelope)!={"body","sha256"}:raise ValueError("envelope shape")
    b=envelope["body"]
    if not isinstance(b,dict) or set(b)!=set(h)|{"result","gate"}:raise ValueError("body shape")
    if digest(b)!=envelope["sha256"]:raise ValueError("digest")
    if any(b[k]!=v for k,v in h.items()):raise ValueError("context mismatch")
    # Cheap deterministic replay; no assumption that a self-issued digest is authentication.
    expected=execute(t,c);g=assess(t,b["result"])
    if digest(expected)!=digest(b["result"]) or not g["passed"] or b["gate"]!=g:raise ValueError("result or gate")
    return json.loads(canon(b["result"]))
