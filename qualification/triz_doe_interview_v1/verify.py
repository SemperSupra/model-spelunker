"""Independent record/physics checks; does not import candidate solver or scorer."""
import hashlib,json,math,os,collections
from pathlib import Path
P=Path("evidence")
def read(n):return json.loads((P/(n+".json")).read_text())
d=read("design");rows=read("observations");r=read("receipt");ctrl=read("controls")
assert r["source_sha"]==os.environ["SOURCE_REVISION"] and r["actual_calls"]==6 and len(rows)==6 and len(ctrl)==12
assert [list((x["task"],x["arm"])) for x in rows]==d["order"]
for n in ["design","controls","observations","frozen-execution","runtime-identity"]:assert hashlib.sha256((P/(n+".json")).read_bytes()).hexdigest()==r[n+"_sha256"]
assert len(r["identity"]["model_digest"])==64 and r["identity"]["model_digest"].startswith("8f68893c685c")
tasks={t["id"]:t for t in d["tasks"]}
correct={"coupled_storage":("global_residual_and_storage","drop_interface"),"factor_reuse":("residual_and_valid_reuse","same_shape_matrix_change"),"ik_status":("target_feasibility_and_residual","unreachable_success_and_reachable_failure")}
def verify_exec(tid,ex):
    if ex is None:return False
    ok=[]
    for c in ex["cases"]:
        if tid=="coupled_storage":
            n=c["n"];x=c["x"];a=c["diag"];e=c["edge"];b=c["f"];assert len(x)==n
            z=max(abs(math.fsum([a[i]*x[i],-b[i],-e[i-1]*x[i-1] if i else 0.,-e[i]*x[i+1] if i<n-1 else 0.])) for i in range(n))
            assert abs(z-c["residual"])<1e-10
            passed=z<=1e-6 and c["storage"]<=3*n
        elif tid=="factor_reuse":
            a,b,k=c["a"],c["b"],c["d"];x=c["x"];f=c["f"];z=max(abs(math.fsum([a*x[0],b*x[1],-f[0]])),abs(math.fsum([b*x[0],k*x[1],-f[1]])))
            assert abs(z-c["residual"])<1e-10;passed=z<=1e-6
        else:
            feasible=abs(c["l1"]-c["l2"])<=c["r"]<=c["l1"]+c["l2"]
            expected="INFEASIBLE" if not feasible else "REACHED" if c["residual"]<=1e-6 else "FAILED";assert c["expected"]==expected
            passed=c["actual"]==expected
        assert passed==c["passed"];ok.append(passed)
    assert len(ok)=={"coupled_storage":3,"factor_reuse":4,"ik_status":6}[tid]
    good=all(ok)
    if tid=="factor_reuse":
        hits=sum(c["hit"] and c["passed"] for c in ex["cases"]);assert ex["valid_hits"]==hits;good=good and hits>0
    assert good==ex["passed"];return good
def independent(tid,p,v):
    t=tasks[tid]
    fields={"candidate","baseline","metric","negative","hypothesis"}
    valid=isinstance(p,dict) and set(p)==fields and all(isinstance(x,str) for x in p.values())
    if not valid:assert not v["passed"] and v["execution"] is None;return False
    met,fault=correct[tid];ex=verify_exec(tid,v["execution"])
    ok=ex and p["candidate"] in t["choices"] and p["baseline"]==t["baseline"] and p["candidate"]!=p["baseline"] and p["metric"]==met and p["negative"]==fault and bool(p["hypothesis"].strip()) and len(p["hypothesis"])<=500
    assert ok==v["passed"];return ok
for c in ctrl:independent(c["task"],c["proposal"],c["verdict"])
assert sum(c["verdict"]["passed"] for c in ctrl)==3
for x in rows:
    raw=json.dumps(x["request"],sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    assert hashlib.sha256(raw).hexdigest()==x["request_sha256"] and len(raw)==x["request_bytes"]
    assert x["request_sha256"]==next(q["sha256"] for q in d["requests"] if q["task"]==x["task"] and q["arm"]==x["arm"])
    assert x["request"]["options"]==dict(temperature=0,seed=20261204,num_predict=192,num_ctx=2048,num_thread=4) and x["request"]["think"] is False
    if x["status"]=="RESPONSE":
        try:p=json.loads(x["content"])
        except ValueError:p=None
        assert p==x["proposal"];independent(x["task"],p,x["verdict"])
    else:assert x.get("error_type")
for arm in d["arms"]:
    sub=[x for x in rows if x["arm"]==arm];s=r["summary"][arm]
    assert len(sub)==3==s["calls"] and sum(x["status"]=="RESPONSE" for x in sub)==s["responses"]
    assert sum(bool(x.get("verdict") and x["verdict"]["passed"]) for x in sub)==s["passes"]
report=dict(actual_calls=6,responses=sum(x["status"]=="RESPONSE" for x in rows),controls=12,summary=r["summary"],scope="independent numeric and schema checks of actual closed-menu synthetic actor outputs; no global reasoning claim")
(P/"independent-verification.json").write_text(json.dumps(report,sort_keys=True,indent=2));print("INDEPENDENT",json.dumps(report,sort_keys=True))
