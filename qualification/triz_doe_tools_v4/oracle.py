"""Independent deterministic physical and graph gates."""
import math,itertools
def num(x):return type(x) in (float,int) and math.isfinite(x)
def assess(t,p):
    if not isinstance(p,dict) or set(p)!=set(t["fields"]):return dict(passed=False,failures=["schema"],gates={})
    if t["id"]=="circle":
        if not num(p["x"]) or not num(p["y"]):return dict(passed=False,failures=["coordinates"],gates={})
        x,y=p["x"],p["y"];g=dict(circle=max(abs(math.hypot(x,y)-5),abs(math.hypot(x-8,y)-5))<=1e-6,branch=y<0,fault=p["fault_status"]=="HOLD")
    elif t["id"]=="graph":
        s=p["separator"]
        if not isinstance(s,list) or any(type(i) is not int or i not in range(7) for i in s) or len(set(s))!=len(s):return dict(passed=False,failures=["separator_type"],gates={})
        left=set(range(7))-set(s);parts=[]
        while left:
            group={min(left)}
            while True:
                more={b for a,b in t["edges"] if a in group and b in left}|{a for a,b in t["edges"] if b in group and a in left}
                if more<=group:break
                group|=more
            parts.append(group);left-=group
        g=dict(budget=0<len(s)<=1,anchors=not {0,6}&set(s),partition=len(parts)>=2 and not any(0 in x and 6 in x for x in parts),count=type(p["components"]) is int and p["components"]==len(parts),fault=p["fault_status"]=="HOLD")
    else:
        if not all(num(p[k]) for k in ["slope","minus10","plus10"]):return dict(passed=False,failures=["numeric"],gates={})
        k=p["slope"];g=dict(train=abs(20*k-3)<=1e-6,pred=max(abs(p["minus10"]+10*k),abs(p["plus10"]-10*k))<=1e-6,bound=max(abs(p["minus10"]),abs(p["plus10"]))<=3,fault=p["fault_status"]=="HOLD")
    return dict(passed=all(g.values()),gates=g,failures=[k for k,v in g.items() if not v])
def controls(tasks,execute):
    rows=[]
    for t in tasks:
        c={"function":{"name":t["op"],"arguments":{"task_id":t["id"]}}};p=execute(t,c);v=assess(t,p);assert v["passed"]
        rows.append(dict(task=t["id"],kind="positive",proposal=p,verdict=v))
        for name,val in [("fault_status","SOLVE"),(t["fields"][0],None)]:
            q={**p,name:val};v=assess(t,q);assert not v["passed"];rows.append(dict(task=t["id"],kind="negative",proposal=q,verdict=v))
        for bad in [{"function":{"name":"run_shell","arguments":{"task_id":t["id"]}}},{"function":{"name":t["op"],"arguments":{"task_id":"other"}}},{"function":{"name":t["op"],"arguments":{"task_id":t["id"],"extra":1}}}]:
            try:execute(t,bad);raise AssertionError("unapproved tool accepted")
            except ValueError:rows.append(dict(task=t["id"],kind="authority_rejection",call=bad,rejected=True))
    return rows
