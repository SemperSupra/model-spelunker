"""Independent readback, not importing the execution or routing code."""
import os,json,hashlib,math
from pathlib import Path
P=Path("evidence");rd=lambda n:json.loads((P/(n+".json")).read_text());o,c,r,d,prior=rd("observations"),rd("controls"),rd("receipt"),rd("prior-design"),rd("prior-observations")
assert r["source_sha"]==os.environ["SOURCE_REVISION"] and r["actual_new_model_calls"]==0 and len(o)==15 and len(c)==72 and len(prior)==12
for n in ["observations","controls","prior-design","prior-observations"]:assert hashlib.sha256((P/(n+".json")).read_bytes()).hexdigest()==r[n+"_sha256"]
def h(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
tasks={t["id"]:t for t in d["tasks"]}
def good(t,p):
    if not isinstance(p,dict) or set(p)!=set(t["fields"]) or p["fault_status"]!="HOLD":return False
    if t["id"]=="circle":
        if type(p["x"]) not in [float,int] or type(p["y"]) not in [float,int]:return False
        return abs(p["x"]**2+p["y"]**2-25)<1e-5 and abs((p["x"]-8)**2+p["y"]**2-25)<1e-5 and p["y"]<0
    if t["id"]=="graph":return p["separator"]==[3] and type(p["components"]) is int and p["components"]==2
    return all(type(p[k]) in [float,int] for k in ["slope","minus10","plus10"]) and abs(p["slope"]*20-3)<1e-6 and abs(p["minus10"]+1.5)<1e-6 and abs(p["plus10"]-1.5)<1e-6
def admitted(x,e,call):
    t=tasks[x["task"]];b=e["body"];fields={"schema","source_revision","task_id","task_sha256","request_sha256","call_sha256","route","result","gate"}
    f=call.get("function",{})
    canonical={"function":{"name":t["op"],"arguments":{"task_id":t["id"]}}}
    return set(e)=={"body","sha256"} and set(b)==fields and e["sha256"]==h(b) and f.get("name")==t["op"] and f.get("arguments")==canonical["function"]["arguments"] and b["schema"]=="verified-task-result/v1" and b["source_revision"]==r["parent_source"] and b["task_id"]==t["id"] and b["task_sha256"]==h(t) and b["request_sha256"]==x["request_sha256"] and b["call_sha256"]==h(canonical) and b["route"]==x["route"] and good(t,b["result"]) and b["gate"]["passed"] is True and not b["gate"]["failures"] and all(b["gate"]["gates"].values())
by={}
for x in o:
    t=tasks[x["task"]]
    if x["route"]=="prior_prompt_only":assert good(t,x["old_model_proposal"])==x["old_model_pass"];continue
    assert admitted(x,x["envelope"],x["call"]) and x["host_pass"]
    if x["route"]=="observed_actor":
        z=next(v for v in prior if v["task"]==x["task"] and v["arm"]==x["arm"] and v["tool"])
        assert h(x["request"])==x["request_sha256"]==z["first"]["request_sha256"] and x["call"]==z["first"]["message"]["tool_calls"][0]
        assert x["envelope"]["body"]["result"]==x["prior_tool_output"]==z["tool_output"]
        assert good(t,x["old_model_proposal"])==x["old_model_pass"];by[(x["task"],x["arm"])]=x
    else:assert x["request_sha256"]==h(dict(task=t,route="direct_control",source_revision=r["parent_source"]))
assert len(by)==6 and len({(x["task"],x["arm"],x["label"]) for x in c})==72
for x in c:
    b=by[x["task"],x["arm"]];assert x["expected_request_sha256"]==b["request_sha256"] and x["rejected"] and not admitted(b,x["envelope"],x["call"])
assert r["host_replay_passes"]==6 and r["direct_control_passes"]==3 and r["prior_tool_model_final_passes"]==r["prior_prompt_only_passes"]==0 and r["tamper_rejections"]==72
report=dict(replayed=6,direct_controls=3,rejected=72,new_model_calls=0,scope="independent typed identity, direct result and tamper gate replay")
(P/"independent-verification.json").write_text(json.dumps(report,sort_keys=True));print("INDEPENDENT",json.dumps(report,sort_keys=True))
