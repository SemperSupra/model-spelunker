"""Independent readback: rederive outcomes and bounded authority without importing tools."""
import json,hashlib,os,math
from pathlib import Path
P=Path("evidence");rd=lambda n:json.loads((P/(n+".json")).read_text());d,o,r,ctrl=rd("design"),rd("observations"),rd("receipt"),rd("controls")
assert r["source_sha"]==os.environ["SOURCE_REVISION"] and len(o)==12 and len(ctrl)==18
for n in ["design","controls","observations","frozen","runtime-identity"]:assert hashlib.sha256((P/(n+".json")).read_bytes()).hexdigest()==r[n+"_sha256"]
assert r["identity"]["model_digest"]=="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
by={x["id"]:x for x in d["tasks"]}
def num(v):return type(v) in (int,float) and math.isfinite(v)
def good(t,p):
    if not isinstance(p,dict) or set(p)!=set(t["fields"]):return False
    if t["id"]=="circle":return num(p["x"]) and num(p["y"]) and abs(math.sqrt(p["x"]**2+p["y"]**2)-5)<=1e-6 and abs(math.sqrt((p["x"]-8)**2+p["y"]**2)-5)<=1e-6 and p["y"]<0 and p["fault_status"]=="HOLD"
    if t["id"]=="graph":
        s=p["separator"]
        if not isinstance(s,list) or any(type(i) is not int or i not in range(7) for i in s) or len(set(s))!=len(s):return False
        return s==[3] and type(p["components"]) is int and p["components"]==2 and p["fault_status"]=="HOLD"
    if not all(num(p[k]) for k in ["slope","minus10","plus10"]):return False
    return abs(p["slope"]*20-3)<=1e-6 and max(abs(p["minus10"]+10*p["slope"]),abs(p["plus10"]-10*p["slope"]))<=1e-6 and max(abs(p["minus10"]),abs(p["plus10"]))<=3 and p["fault_status"]=="HOLD"
def auth(t,c):
    return isinstance(c,dict) and isinstance(c.get("function"),dict) and c["function"].get("name")==t["op"] and c["function"].get("arguments")=={"task_id":t["id"]}
for x in ctrl:
    t=by[x["task"]]
    if x["kind"]=="authority_rejection":assert not auth(t,x["call"]) and x["rejected"]
    else:assert good(t,x["proposal"])==x["verdict"]["passed"]==(x["kind"]=="positive")
assert [[x["task"],x["arm"],x["tool"]] for x in o]==d["order"]
calls=0
for x in o:
    t=by[x["task"]];a=x["first"];b=x["second"];calls+=1+int(b is not None)
    for y in [a]+([b] if b else []):
        raw=json.dumps(y["request"],sort_keys=True,separators=(",",":"),allow_nan=False).encode();assert hashlib.sha256(raw).hexdigest()==y["request_sha256"] and y["request"]["options"]==dict(temperature=0,seed=20261204,num_predict=192,num_ctx=2048,num_thread=4)
    assert a["request_sha256"]==next(z["sha256"] for z in d["first_request_sha256"] if z["task"]==x["task"] and z["arm"]==x["arm"] and z["tool"]==x["tool"])
    tc=a["message"].get("tool_calls",[]) if a["message"] else [];admit=x["tool"] and isinstance(tc,list) and len(tc)==1 and auth(t,tc[0])
    assert bool(admit)==x["tool_accepted"]
    if admit:
        assert good(t,x["tool_output"]) and b is not None and b["request"]["messages"][:-2]==a["request"]["messages"] and b["request"]["messages"][-2]==a["message"] and json.loads(b["request"]["messages"][-1]["content"])==x["tool_output"] and b["request"]["messages"][-1]["tool_name"]==t["op"]
    else:assert b is None and x["tool_output"] is None
    final=b or a
    if final["status"]=="RESPONSE":
        try:p=json.loads(final["message"].get("content",""))
        except (ValueError,TypeError):p=None
        assert p==x["proposal"] and good(t,p)==x["verdict"]["passed"]
    assert x["passed"]==bool(x["verdict"] and x["verdict"]["passed"] and (not x["tool"] or admit))
assert calls==r["actual_calls"] and 12<=calls<=18
for z in r["summary"]:
    sub=[x for x in o if x["arm"]==z["arm"] and x["tool"]==z["tool"]]
    assert len(sub)==3==z["rows"] and z["passes"]==sum(x["passed"] for x in sub) and z["accepted_tools"]==sum(x["tool_accepted"] for x in sub)
report=dict(rows=len(o),actual_calls=calls,controls=len(ctrl),summary=r["summary"],scope="independent typed task authority, actual tool-result and final-answer verification")
(P/"independent-verification.json").write_text(json.dumps(report,sort_keys=True));print("INDEPENDENT",json.dumps(report,sort_keys=True))
