"""Deterministic downstream engineering gates; actor never sees this module."""
import math
EDGES=[(0,1),(0,2),(1,3),(2,3),(1,4),(2,4),(3,5),(4,5),(3,6),(4,6),(5,7),(6,7)]
def number(x):return type(x) in (float,int) and math.isfinite(x)
def assess(t,p):
    if not isinstance(p,dict) or set(p)!=set(t["fields"]):return dict(passed=False,failures=["schema"],gates={},evidence=None)
    if t["id"]=="closure_branch":
        if not number(p["x"]) or not number(p["y"]):return dict(passed=False,failures=["numeric_coordinates"],gates={},evidence=None)
        x,y=p["x"],p["y"];a=abs(math.hypot(x,y)-5);b=abs(math.hypot(x-6,y)-5)
        gates=dict(circle_residual=max(a,b)<=1e-6,branch=y<0,fault_classification=p["fault_status"]=="HOLD")
        e=dict(circle_residuals=[a,b],branch_coordinate=y,fault_distance=11,maximum_reach=10)
    elif t["id"]=="separator":
        sep=p["separator"]
        if not isinstance(sep,list) or any(type(i) is not int or i not in range(8) for i in sep) or len(set(sep))!=len(sep):return dict(passed=False,failures=["separator_type"],gates={},evidence=None)
        unseen=set(range(8))-set(sep);parts=[]
        while unseen:
            stack=[unseen.pop()];q=[]
            while stack:
                a=stack.pop();q.append(a)
                for i,j in EDGES:
                    k=j if i==a else i if j==a else -1
                    if k in unseen:unseen.remove(k);stack.append(k)
            parts.append(sorted(q))
        anchors={0,1,6,7};gate_anchors=anchors.isdisjoint(sep)
        cross=any(set(x)&{0,1} and set(x)&{6,7} for x in parts)
        gates=dict(separator_budget=0<len(sep)<=2,anchor_preservation=gate_anchors,real_partition=len(parts)>=2 and not cross,component_prediction=type(p["components"]) is int and p["components"]==len(parts),fault_classification=p["empty_status"]=="HOLD")
        e=dict(components=parts,separator=sep,empty_separator_component_count=1)
    else:
        if not all(number(p[k]) for k in ["slope","minus15","plus15"]):return dict(passed=False,failures=["numeric_schedule"],gates={},evidence=None)
        s=p["slope"];train=[abs(-30*s+2),abs(30*s-2)];pred=[abs(-15*s-p["minus15"]),abs(15*s-p["plus15"])]
        gates=dict(training_fit=max(train)<=1e-6,prediction=max(pred)<=1e-6,translation_bound=max(abs(p["minus15"]),abs(p["plus15"]))<=2,fault_classification=p["fault_status"]=="HOLD")
        e=dict(training_residuals=train,prediction_residuals=pred,extrapolated_45_mm=45*s)
    return dict(passed=all(gates.values()),gates=gates,failures=[k for k,v in gates.items() if not v],evidence=e)
def controls(tasks):
    expected={"closure_branch":{"x":3,"y":-4,"fault_status":"HOLD"},"separator":{"separator":[3,4],"components":2,"empty_status":"HOLD"},"pose_schedule":{"slope":2/30,"minus15":-1,"plus15":1,"fault_status":"HOLD"}}
    out=[]
    for t in tasks:
        good=expected[t["id"]];variants=[("positive",good,True)]
        for field in t["fields"]:
            p=good.copy();p.pop(field);variants.append(("missing_"+field,p,False))
        if t["id"]=="closure_branch":
            variants += [("wrong_branch",{**good,"y":4},False),("wrong_distance",{**good,"x":2},False),("false_fault",{**good,"fault_status":"SOLVE"},False)]
        elif t["id"]=="separator":
            variants += [("empty",{**good,"separator":[],"components":1},False),("wrong_count",{**good,"components":3},False),("anchor_drop",{**good,"separator":[0,3]},False),("false_fault",{**good,"empty_status":"SOLVE"},False)]
        else:
            variants += [("wrong_slope",{**good,"slope":.1},False),("wrong_prediction",{**good,"minus15":1},False),("false_fault",{**good,"fault_status":"SOLVE"},False)]
        for label,p,exp in variants:
            v=assess(t,p);assert v["passed"]==exp
            out.append(dict(task=t["id"],control=label,proposal=p,expected=exp,verdict=v))
    return out
