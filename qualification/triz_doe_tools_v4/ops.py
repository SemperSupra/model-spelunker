"""Bounded deterministic task-specific operations; independent verifier not imported."""
import math,itertools
def components(edges,vertices,sep):
    adj={i:set() for i in vertices if i not in sep}
    for a,b in edges:
        if a in adj and b in adj:adj[a].add(b);adj[b].add(a)
    out=[];unseen=set(adj)
    while unseen:
        stack=[min(unseen)];unseen.remove(stack[0]);part=[]
        while stack:
            i=stack.pop();part.append(i)
            for k in sorted(adj[i]&unseen):unseen.remove(k);stack.append(k)
        out.append(sorted(part))
    return out
def execute(t,call):
    if not isinstance(call,dict):raise ValueError("call type")
    f=call.get("function")
    if not isinstance(f,dict) or f.get("name")!=t["op"] or f.get("arguments")!={"task_id":t["id"]}:raise ValueError("operation or task authority")
    if t["id"]=="circle":
        d,r=t["distance"],t["radius"];assert 0<d<=2*r
        x=d/2;y=-math.sqrt(r*r-x*x)
        return dict(x=x,y=y,fault_status="HOLD" if t["fault_distance"]>2*r else "SOLVE")
    if t["id"]=="graph":
        for v in range(1,6):
            parts=components(t["edges"],range(7),{v})
            if len(parts)>=2 and not any(0 in x and 6 in x for x in parts):
                return dict(separator=[v],components=len(parts),fault_status="HOLD" if len(components(t["edges"],range(7),set()))==1 else "SOLVE")
        raise ValueError("no permitted separator")
    a,s,q=t["train_angle"],t["train_shift"],t["query"];k=s/a
    return dict(slope=k,minus10=-k*q,plus10=k*q,fault_status="HOLD" if abs(t["fault_angle"])>a or abs(k*t["fault_angle"])>s else "SOLVE")
