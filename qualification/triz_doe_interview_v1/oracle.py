"""Original hidden deterministic downstream execution; never supplied to actor."""
import math
from tasks import FIELDS
TOL=1e-6
def dense_solve(A,b):
    a=[row.copy()+[v] for row,v in zip(A,b)];n=len(b)
    for k in range(n):
        p=max(range(k,n),key=lambda i:abs(a[i][k]));a[k],a[p]=a[p],a[k]
        for i in range(k+1,n):
            q=a[i][k]/a[k][k]
            for j in range(k,n+1):a[i][j]-=q*a[k][j]
    x=[0.]*n
    for i in range(n-1,-1,-1):x[i]=(a[i][-1]-math.fsum(a[i][j]*x[j] for j in range(i+1,n)))/a[i][i]
    return x
def tri(d,c,f):
    d=d.copy();f=f.copy();n=len(d)
    for i in range(1,n):
        q=-c[i-1]/d[i-1];d[i]-=q*(-c[i-1]);f[i]-=q*f[i-1]
    x=[0.]*n;x[-1]=f[-1]/d[-1]
    for i in range(n-2,-1,-1):x[i]=(f[i]+c[i]*x[i+1])/d[i]
    return x
def resid(d,c,f,x):
    return max(abs(math.fsum([d[i]*v,-f[i],-c[i-1]*x[i-1] if i else 0.,-c[i]*x[i+1] if i<len(x)-1 else 0.])) for i,v in enumerate(x))
def coupled(candidate):
    rows=[]
    for n,k,loads in [(23,.25,[(11,1.)]),(31,8.,[(7,1.),(24,-.7)]),(37,50.,[(5,.5),(18,-.9),(32,.4)])]:
        c=[k]* (n-1);d=[1.+(c[i-1] if i else 0.)+(c[i] if i<n-1 else 0.) for i in range(n)];f=[0.]*n
        for p,v in loads:f[p]=v
        if candidate=="dense":
            A=[[d[i] if i==j else -c[min(i,j)] if abs(i-j)==1 else 0. for j in range(n)] for i in range(n)];x=dense_solve(A,f);storage=n*n
        elif candidate=="banded":x=tri(d,c,f);storage=3*n
        elif candidate=="fixed_local":
            ids=sorted({i for p,v in loads for i in range(max(0,p-2),min(n,p+3))});x=[0.]*n
            blocks=[]
            for i in ids:
                if not blocks or i!=blocks[-1][-1]+1:blocks.append([])
                blocks[-1].append(i)
            for block in blocks:
                lo,hi=block[0],block[-1]+1;x[lo:hi]=tri(d[lo:hi],c[lo:hi-1],f[lo:hi])
            storage=3*len(ids)
        else:raise ValueError(candidate)
        r=resid(d,c,f,x);rows.append(dict(n=n,diag=d,edge=c,f=f,x=x,storage=storage,residual=r,passed=r<=TOL and storage<=3*n))
    return dict(cases=rows,passed=all(r["passed"] for r in rows))
def cache(candidate):
    fixtures=[(4.,-1.,3.,[1.,2.]),(4.,-1.,3.,[2.,-1.]),(5.,-2.,4.,[1.,2.]),(5.,-2.,4.,[.5,-1.])]
    cache={};rows=[]
    for a,b,d,f in fixtures:
        key=(2,2) if candidate=="shape_cache" else (a,b,d,"inverse/v1")
        hit=candidate!="rebuild" and key in cache
        if hit:ia,ib,id=cache[key]
        else:
            den=a*d-b*b;ia,ib,id=d/den,-b/den,a/den
            if candidate!="rebuild":cache[key]=(ia,ib,id)
        x=[ia*f[0]+ib*f[1],ib*f[0]+id*f[1]];r=max(abs(a*x[0]+b*x[1]-f[0]),abs(b*x[0]+d*x[1]-f[1]))
        rows.append(dict(a=a,b=b,d=d,f=f,x=x,hit=hit,residual=r,passed=r<=TOL))
    return dict(cases=rows,valid_hits=sum(r["hit"] and r["passed"] for r in rows),passed=all(r["passed"] for r in rows) and any(r["hit"] and r["passed"] for r in rows))
def reach(candidate):
    rows=[]
    for l1,l2,r,error,status in [(.3,.25,.35,1e-9,True),(.3,.25,.6,.05,True),(.3,.25,.02,.03,True),(.2,.14,.25,1e-9,False),(.2,.14,.22,.02,False),(.4,.1,.29,.01,False)]:
        feasible=abs(l1-l2)<=r<=l1+l2
        expected="INFEASIBLE" if not feasible else "REACHED" if error<=TOL else "FAILED"
        if candidate=="status_only":actual="REACHED" if status else "FAILED"
        elif candidate=="residual_only":actual="REACHED" if error<=TOL else "FAILED"
        else:actual="INFEASIBLE" if not feasible else "REACHED" if error<=TOL else "FAILED"
        rows.append(dict(l1=l1,l2=l2,r=r,residual=error,solver_success=status,expected=expected,actual=actual,passed=actual==expected))
    return dict(cases=rows,passed=all(r["passed"] for r in rows))
FUN={"coupled_storage":coupled,"factor_reuse":cache,"ik_status":reach}
CORRECT={"coupled_storage":("global_residual_and_storage","drop_interface"),"factor_reuse":("residual_and_valid_reuse","same_shape_matrix_change"),"ik_status":("target_feasibility_and_residual","unreachable_success_and_reachable_failure")}
def assess(t,p):
    failures=[]
    if not isinstance(p,dict) or set(p)!=set(FIELDS) or not all(isinstance(v,str) for v in p.values()):
        return dict(passed=False,failures=["schema"],execution=None)
    if p["candidate"] not in t["choices"]:failures.append("candidate")
    if p["baseline"]!=t["baseline"] or p["baseline"]==p["candidate"]:failures.append("baseline")
    metric,fault=CORRECT[t["id"]]
    if p["metric"]!=metric:failures.append("metric")
    if p["negative"]!=fault:failures.append("negative")
    if not p["hypothesis"].strip() or len(p["hypothesis"])>500:failures.append("hypothesis")
    execution=FUN[t["id"]](p["candidate"]) if p["candidate"] in t["choices"] else None
    if not execution or not execution["passed"]:failures.append("downstream")
    return dict(passed=not failures,failures=failures,execution=execution)
def controls(tasks):
    good={"coupled_storage":"banded","factor_reuse":"content_cache","ik_status":"reach_and_residual"}
    rows=[]
    for t in tasks:
        for c in t["choices"]:
            metric,fault=CORRECT[t["id"]];p=dict(candidate=c,baseline=t["baseline"],metric=metric,negative=fault,hypothesis="The selected candidate must satisfy the stated hidden test.")
            out=assess(t,p);assert out["passed"]==(c==good[t["id"]]);rows.append(dict(task=t["id"],proposal=p,verdict=out))
        p=dict(candidate=good[t["id"]],baseline=t["baseline"],metric="runtime_only",negative="repeat_nominal",hypothesis="invalid test")
        out=assess(t,p);assert not out["passed"] and out["execution"]["passed"];rows.append(dict(task=t["id"],proposal=p,verdict=out))
    return rows
