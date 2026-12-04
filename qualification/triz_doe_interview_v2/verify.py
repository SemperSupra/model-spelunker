"""Independent observation, prediction, falsifier and candidate checks."""
import hashlib,json,math,os,itertools
from pathlib import Path
P=Path("evidence")
def read(n):return json.loads((P/(n+".json")).read_text())
d=read("design");rows=read("observations");r=read("receipt");ctrl=read("controls")
assert r["source_sha"]==os.environ["SOURCE_REVISION"] and r["actual_calls"]==8 and len(rows)==8 and len(ctrl)==36
assert [list((x["task"],x["arm"])) for x in rows]==d["order"]
for n in ["design","controls","observations","frozen-execution","runtime-identity"]:assert hashlib.sha256((P/(n+".json")).read_bytes()).hexdigest()==r[n+"_sha256"]
assert r["identity"]["model_digest"]=="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
tasks={t["id"]:t for t in d["tasks"]}
correct={"factor_alias":("crossed","realized_cells_and_anchor_variation","constant_anchor_bug"),"partition_truth":("center_cut","actual_nonempty_separator_and_components","empty_separator_fallback"),"closed_loop":("rank_consistency","consistency_and_full_constraint_residual","inconsistent_closure"),"rigid_proxy":("proper_transform","pair_distance_error_and_proxy_scope","scale_injected")}
def check_execution(tid,candidate,x):
    if tid=="factor_alias":
        unique=len(set(tuple(z) for z in x["rows"]));ok=unique==4
        actual="four_distinct_cells" if ok else "two_distinct_cells" if unique==2 else "one_distinct_cell";fault="detect_missing_realized_cells" if not ok else "accept_same_row_count"
    elif tid=="partition_truth":
        sep=set(x["separator"]);parts=[set(p) for p in x["components"]];assert set.union(*parts)==set(x["vertices"])-sep and sum(map(len,parts))==len(set.union(*parts))
        for i,j in x["edges"]:
            if i not in sep and j not in sep:assert any(i in p and j in p for p in parts)
        for part in parts:
            seen={next(iter(part))}
            while True:
                more={b for a,b in x["edges"] if a in seen and b in part}|{a for a,b in x["edges"] if b in seen and a in part}
                if more<=seen:break
                seen|=more
            assert seen==part
        ok=bool(sep) and len(parts)>=2
        actual="two_or_more_interior_components" if len(parts)>=2 else "one_interior_component" if len(parts)==1 else "no_interior_components";fault="still_a_partition" if ok else "not_a_partition"
    elif tid=="closed_loop":
        a,b,c=x["x"];ds=x["d"];res=max(abs(a-b-ds[0]),abs(b-c-ds[1]),abs(a-c-ds[2]));assert abs(res-x["residual"])<1e-10
        ok=x["decision"]=="accept" and abs(ds[0]+ds[1]-ds[2])<1e-10 and res<1e-10
        actual="closure_ignored" if candidate=="drop_closure" else "consistent_loop_solved" if x["decision"]=="accept" else "consistent_loop_rejected";fault="reject_inconsistent_loop" if x["decision"]=="reject" else "accept_inconsistent_loop"
    else:
        def dist(a,b):return math.sqrt(math.fsum((u-v)**2 for u,v in zip(a,b)))
        err=max(abs(dist(x["p"][i],x["p"][j])-dist(x["q"][i],x["q"][j])) for i,j in itertools.combinations(range(len(x["p"])),2));assert abs(err-x["pair_error"])<1e-10
        ok=x["measured"] and err<=1e-10;actual="unmeasured" if not x["measured"] else "pair_distances_preserved" if ok else "pair_distances_changed";fault="detect_nonrigid_scale" if x["measured"] and err>1e-10 else "accept_nonrigid_scale"
    assert (ok,actual,fault)==(x["passed"],x["actual"],x["fault_actual"])
    return ok
def independent(tid,p,v):
    t=tasks[tid];c,metric,negative=correct[tid]
    fields={"candidate","baseline","metric","prediction","negative","fault_prediction"}
    valid=isinstance(p,dict) and set(p)==fields and all(isinstance(x,str) for x in p.values())
    if not valid or p["candidate"] not in t["choices"]:assert not v["passed"] and v["nominal"] is None;return
    nominal=check_execution(tid,p["candidate"],v["nominal"]);fault=check_execution(tid,p["candidate"],v["fault"])
    gates={"candidate":nominal and p["candidate"]==c,"baseline":p["baseline"]==t["baseline"] and p["candidate"]!=p["baseline"],"metric":p["metric"]==metric,"prediction":p["prediction"]==v["nominal"]["actual"],"negative":p["negative"]==negative,"falsifier":p["fault_prediction"]==v["fault"]["fault_actual"] and not fault}
    assert gates==v["gates"] and all(gates.values())==v["passed"]
for v in ctrl:
    independent(v["task"],v["proposal"],v["verdict"]);assert v["expected"]==v["verdict"]["passed"]
assert sum(x["expected"] for x in ctrl)==4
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
    sub=[x for x in rows if x["arm"]==arm];s=r["summary"][arm];assert len(sub)==4==s["calls"]
    assert sum(x["status"]=="RESPONSE" for x in sub)==s["responses"] and sum(bool(x.get("verdict") and x["verdict"]["passed"]) for x in sub)==s["passes"]
    for k,n in s["gate_passes"].items():assert n==sum(bool(x.get("verdict") and x["verdict"]["gates"].get(k)) for x in sub)
report=dict(actual_calls=8,responses=sum(x["status"]=="RESPONSE" for x in rows),controls=36,summary=r["summary"],scope="independent executed closed-menu predictions, counterexample outcomes and candidate checks; not open-ended reasoning quality")
(P/"independent-verification.json").write_text(json.dumps(report,sort_keys=True,indent=2));print("INDEPENDENT",json.dumps(report,sort_keys=True))
