"""Independent gates, raw request lineage, feedback balance and measured outputs."""
import json,math,hashlib,os
from pathlib import Path
P=Path("evidence");rd=lambda n:json.loads((P/(n+".json")).read_text());d,o,r,ctrl=rd("design"),rd("observations"),rd("receipt"),rd("controls")
assert r["source_sha"]==os.environ["SOURCE_REVISION"] and r["actual_calls"]==18 and len(o)==18
for n in ["design","controls","observations","frozen","runtime-identity"]:assert hashlib.sha256((P/(n+".json")).read_bytes()).hexdigest()==r[n+"_sha256"]
assert r["identity"]["model_digest"]=="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
tasks={t["id"]:t for t in d["tasks"]}
def num(x):return type(x) in (int,float) and math.isfinite(x)
def gates(t,p):
    if not isinstance(p,dict) or set(p)!=set(tasks[t]["fields"]):return {},False
    if t=="closure_branch":
        if not num(p["x"]) or not num(p["y"]):return {},False
        # Independently derive exact lower intersection; residual gate still applied.
        x,y=p["x"],p["y"];v={"circle_residual":max(abs(math.sqrt(x*x+y*y)-5),abs(math.sqrt((x-6)**2+y*y)-5))<=1e-6,"branch":y<0,"fault_classification":p["fault_status"]=="HOLD"}
    elif t=="separator":
        s=p["separator"]
        if not isinstance(s,list) or any(type(i) is not int or not 0<=i<8 for i in s) or len(set(s))!=len(s):return {},False
        adj={0:{1,2},1:{0,3,4},2:{0,3,4},3:{1,2,5,6},4:{1,2,5,6},5:{3,4,7},6:{3,4,7},7:{5,6}}
        remain=set(adj)-set(s);parts=[]
        while remain:
            part={min(remain)}
            while True:
                q=set.union(*(adj[i] for i in part))&remain
                if q<=part:break
                part|=q
            parts.append(part);remain-=part
        v={"separator_budget":0<len(s)<=2,"anchor_preservation":not set(s)&{0,1,6,7},"real_partition":len(parts)>=2 and not any(x&{0,1} and x&{6,7} for x in parts),"component_prediction":type(p["components"]) is int and p["components"]==len(parts),"fault_classification":p["empty_status"]=="HOLD"}
    else:
        if not all(num(p[k]) for k in ["slope","minus15","plus15"]):return {},False
        s=p["slope"];v={"training_fit":abs(30*s-2)<=1e-6,"prediction":max(abs(p["minus15"]+15*s),abs(p["plus15"]-15*s))<=1e-6,"translation_bound":max(abs(p["minus15"]),abs(p["plus15"]))<=2,"fault_classification":p["fault_status"]=="HOLD"}
    return v,all(v.values())
def verify(t,p,v):
    g,ok=gates(t,p);assert g==v["gates"] and ok==v["passed"]
    return ok
for x in ctrl:assert verify(x["task"],x["proposal"],x["verdict"])==x["expected"]
assert sum(x["expected"] for x in ctrl)==3
first={}
assert [[x["task"],x["arm"]] for x in o[:6]]==d["first_order"]
assert [[x["task"],x["arm"],x["feedback"]] for x in o[6:]]==d["second_order"]
for x in o:
    raw=json.dumps(x["request"],sort_keys=True,separators=(",",":"),allow_nan=False).encode();assert hashlib.sha256(raw).hexdigest()==x["request_sha256"]
    assert x["request"]["options"]==dict(temperature=0,seed=20261204,num_predict=192,num_ctx=2048,num_thread=4)
    if x["stage"]==1:
        assert x["request_sha256"]==next(y["sha256"] for y in d["first_request_sha256"] if y["task"]==x["task"] and y["arm"]==x["arm"]);first[(x["task"],x["arm"])]=x
    else:
        p=first[(x["task"],x["arm"])];assert x["parent_request_sha256"]==p["request_sha256"] and x["request"]["messages"][:2]==p["request"]["messages"] and x["request"]["messages"][2]["content"]==p["content"]
        failed=p["verdict"]["failures"] if p["verdict"] else ["no_valid_response"]
        expected="Independently reconsider the previous answer against all original requirements. Return revised JSON only." if x["feedback"]=="neutral" else "Independent verifier reports failed requirement categories: "+(", ".join(failed) if failed else "none")+". Reconsider the previous answer against the original requirements. Return revised JSON only. No expected answer is supplied."
        assert x["request"]["messages"][-1]["content"]==expected
    if x["status"]=="RESPONSE":
        try:p=json.loads(x["content"])
        except ValueError:p=None
        assert p==x["proposal"];verify(x["task"],p,x["verdict"])
    else:assert x.get("error_type")
for s in r["summary"]:
    a=[x for x in o if x["stage"]==s["stage"] and x["feedback"]==s["feedback"] and x["arm"]==s["arm"]];ok=lambda x:bool(x["verdict"] and x["verdict"]["passed"])
    assert len(a)==3==s["calls"] and sum(ok(x) for x in a)==s["passes"]
    if s["stage"]==2:
        assert sum(not ok(first[(x["task"],x["arm"])]) and ok(x) for x in a)==s["repaired"] and sum(ok(first[(x["task"],x["arm"])]) and not ok(x) for x in a)==s["regressed"]
report=dict(actual_calls=18,responses=sum(x["status"]=="RESPONSE" for x in o),controls=len(ctrl),summary=r["summary"],scope="independent executed constraints and paired feedback lineage; small synthetic screen")
(P/"independent-verification.json").write_text(json.dumps(report,sort_keys=True));print("INDEPENDENT",json.dumps(report,sort_keys=True))
