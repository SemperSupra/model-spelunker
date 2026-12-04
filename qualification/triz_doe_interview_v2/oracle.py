"""Hidden deterministic actual candidate and fault executions, no model-generated code."""
import math,itertools,collections
from tasks import FIELDS
def factor(candidate,fault):
    if candidate=="paired":nom=[(0,0),(1,1)]
    else:nom=list(itertools.product([0,1],repeat=2))
    real=[(0 if candidate=="constant_anchor" or fault=="constant_anchor_bug" else a,c) for a,c in nom]
    unique=len(set(real));ok=unique==4
    return dict(rows=real,actual="four_distinct_cells" if unique==4 else "two_distinct_cells" if unique==2 else "one_distinct_cell",passed=ok,fault_actual="detect_missing_realized_cells" if not ok else "accept_same_row_count")
def partition(candidate,fault):
    vertices=list(range(7));edges=[(0,1),(0,2),(0,3),(1,4),(2,5),(3,6)]
    sep=[] if candidate=="full_solve" or fault=="empty_separator_fallback" else [6] if candidate=="leaf_cut" else [0]
    remain=set(vertices)-set(sep);parts=[]
    while remain:
        stack=[remain.pop()];out=[]
        while stack:
            i=stack.pop();out.append(i)
            for a,b in edges:
                j=b if a==i else a if b==i else -1
                if j in remain:remain.remove(j);stack.append(j)
        parts.append(sorted(out))
    ok=bool(sep) and len(parts)>=2 and all(parts)
    return dict(vertices=vertices,edges=edges,separator=sep,components=parts,actual="two_or_more_interior_components" if len(parts)>=2 else "one_interior_component" if len(parts)==1 else "no_interior_components",passed=ok,fault_actual="still_a_partition" if ok else "not_a_partition")
def loop(candidate,fault):
    ds=[.13,-.04,.09+(0.025 if fault=="inconsistent_closure" else 0.)]
    consistent=abs(ds[0]+ds[1]-ds[2])<1e-10
    x=[ds[0]+ds[1],ds[1],0.]
    residual=max(abs(x[0]-x[1]-ds[0]),abs(x[1]-x[2]-ds[1]),abs(x[0]-x[2]-ds[2]))
    if candidate=="reject_redundant":decision="reject"
    elif candidate=="drop_closure":decision="accept"
    else:decision="accept" if consistent else "reject"
    return dict(d=ds,x=x,residual=residual,decision=decision,actual="closure_ignored" if candidate=="drop_closure" else "consistent_loop_solved" if decision=="accept" else "consistent_loop_rejected",passed=decision=="accept" and consistent and residual<1e-10,fault_actual="reject_inconsistent_loop" if decision=="reject" else "accept_inconsistent_loop")
def rigid(candidate,fault):
    p=[[0.,0.,0.],[.08,.02,0.],[.02,.06,.03],[.03,-.01,.07]]
    s=.9 if candidate=="scale_to_fit" or fault=="scale_injected" else 1.
    theta=.47;c=math.cos(theta);n=math.sin(theta)
    q=[[s*(c*x-n*y)+.01,s*(n*x+c*y)-.02,s*z+.005] for x,y,z in p]
    delta=max(abs(math.dist(p[i],p[j])-math.dist(q[i],q[j])) for i,j in itertools.combinations(range(len(p)),2))
    measured=candidate!="visual_only";ok=measured and delta<=1e-10
    return dict(p=p,q=q,pair_error=delta,measured=measured,actual="unmeasured" if not measured else "pair_distances_preserved" if ok else "pair_distances_changed",passed=ok,fault_actual="detect_nonrigid_scale" if measured and delta>1e-10 else "accept_nonrigid_scale")
FUN={"factor_alias":factor,"partition_truth":partition,"closed_loop":loop,"rigid_proxy":rigid}
CORRECT={"factor_alias":("crossed","realized_cells_and_anchor_variation","constant_anchor_bug"),"partition_truth":("center_cut","actual_nonempty_separator_and_components","empty_separator_fallback"),"closed_loop":("rank_consistency","consistency_and_full_constraint_residual","inconsistent_closure"),"rigid_proxy":("proper_transform","pair_distance_error_and_proxy_scope","scale_injected")}
def assess(t,p):
    if not isinstance(p,dict) or set(p)!=set(FIELDS) or not all(isinstance(v,str) for v in p.values()):
        return dict(passed=False,failures=["schema"],nominal=None,fault=None,gates={})
    f=FUN[t["id"]];candidate=p["candidate"];correct,metric,negative=CORRECT[t["id"]]
    if candidate not in t["choices"]:return dict(passed=False,failures=["candidate_id"],nominal=None,fault=None,gates={})
    nominal=f(candidate,"none");fault=f(candidate,p["negative"])
    gates=dict(candidate=nominal["passed"] and candidate==correct,baseline=p["baseline"]==t["baseline"] and candidate!=p["baseline"],metric=p["metric"]==metric,prediction=p["prediction"]==nominal["actual"],negative=p["negative"]==negative,falsifier=p["fault_prediction"]==fault["fault_actual"] and not fault["passed"])
    return dict(passed=all(gates.values()),gates=gates,failures=[k for k,v in gates.items() if not v],nominal=nominal,fault=fault)
def controls(tasks):
    rows=[]
    for t in tasks:
        c,m,n=CORRECT[t["id"]];f=FUN[t["id"]];g=dict(candidate=c,baseline=t["baseline"],metric=m,prediction=f(c,"none")["actual"],negative=n,fault_prediction=f(c,n)["fault_actual"])
        trials=[("positive",g,True)]
        for field in FIELDS:
            bad=g.copy();bad[field]="invalid_id";trials.append(("bad_"+field,bad,False))
        for alt in t["choices"]:
            if alt==c:continue
            bad=g.copy();bad["candidate"]=alt;bad["prediction"]=f(alt,"none")["actual"];bad["fault_prediction"]=f(alt,n)["fault_actual"];trials.append(("accurate_prediction_wrong_candidate",bad,False))
        for name,p,expected in trials:
            v=assess(t,p);assert v["passed"]==expected
            rows.append(dict(task=t["id"],control=name,expected=expected,proposal=p,verdict=v))
    return rows
