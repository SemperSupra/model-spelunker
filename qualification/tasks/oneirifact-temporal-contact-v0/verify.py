#!/usr/bin/env python3
"""Independent exact event-partition verifier for a structured temporal task.

This is a synthetic AABB task, not animated-human or visual qualification.
Only cases.json is copied into the candidate workspace.
"""
import json
import sys
import tempfile
from fractions import Fraction as F
from pathlib import Path

FIXTURE=Path(__file__).parent/"fixture"/"cases.json"

def span(a,b,li,ri):
    return {"start":str(a),"end":str(b),"start_included":li,"end_included":ri}

# Independently authored controls. Self-test checks all against the computed oracle.
AUTHORED={
    "k7p2":("PENETRATION",span(F(2,5),F(3,5),False,False)),
    "m4c9":("CLEAR",None),
    "r6a1":("TOUCH_ONLY",span(0,1,True,True)),
    "b8v3":("TOUCH_ONLY",span(1,1,True,True)),
    "t2g5":("PENETRATION",span(0,F(1,2),True,False)),
    "w3n7":("PENETRATION",span(0,1,True,True)),
    "d5f8":("UNKNOWN",None),
    "q9s4":("CLEAR",None),
    "j1h6":("TOUCH_ONLY",span(F(1,2),F(1,2),True,True)),
    "p6e4":("PENETRATION",span(0,1,True,True)),
}

def oracle(case):
    a,b=case["a"],case["b"]
    if any(obj[key] is None for obj in (a,b) for key in ("lo","hi","v")):
        return "UNKNOWN",None
    # Overlap status can change only when two endpoints cross.
    events={F(0),F(1)}
    for k in range(3):
        speed=a["v"][k]-b["v"][k]
        if speed:
            for i in ("lo","hi"):
                for j in ("lo","hi"):
                    t=F(b[j][k]-a[i][k],speed)
                    if 0<t<1:events.add(t)
    events=sorted(events)
    def overlaps(t,strict):
        widths=[]
        for k in range(3):
            alo,ahi=[a[x][k]+t*a["v"][k] for x in ("lo","hi")]
            blo,bhi=[b[x][k]+t*b["v"][k] for x in ("lo","hi")]
            widths.append(min(ahi,bhi)-max(alo,blo))
        return min(widths)>0 if strict else min(widths)>=0
    for strict,state in ((True,"PENETRATION"),(False,"TOUCH_ONLY")):
        bounds=[(x,x) for x in events if overlaps(x,strict)]
        bounds += [(x,y) for x,y in zip(events,events[1:]) if overlaps((x+y)/2,strict)]
        if bounds:
            low=min(x for x,y in bounds)
            high=max(y for x,y in bounds)
            return state,span(low,high,overlaps(low,strict),overlaps(high,strict))
    return "CLEAR",None

def unique(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ValueError("duplicate key")
        out[k]=v
    return out

def load(path):
    if path.stat().st_size>100_000:raise ValueError("oversized JSON")
    return json.loads(path.read_text(encoding="utf-8"),object_pairs_hook=unique)

def expected():
    cases=load(FIXTURE)["cases"]
    rows={c["id"]:oracle(c) for c in cases}
    if len(cases)!=len(rows) or rows!=AUTHORED:
        raise RuntimeError("authored truth and independent oracle disagree")
    return rows

def assess(work):
    truth=expected()
    if (work/"cases.json").read_bytes()!=FIXTURE.read_bytes():
        raise ValueError("input modified")
    if set(p.name for p in work.iterdir())!={"cases.json","answers.json"}:
        raise ValueError("unexpected workspace files")
    if any(p.is_symlink() or not p.is_file() for p in work.iterdir()):
        raise ValueError("nonregular file")
    data=load(work/"answers.json")
    if type(data) is not dict or set(data)!={"answers"} or type(data["answers"]) is not list:
        raise ValueError("answer shape")
    seen=set()
    for row in data["answers"]:
        if type(row) is not dict or set(row)!={"id","state","interval"}:
            raise ValueError("row shape")
        ident=row["id"]
        if type(ident) is not str or ident not in truth or ident in seen:
            raise ValueError("unknown or duplicate id")
        seen.add(ident)
        i=row["interval"]
        if i is not None:
            if type(i) is not dict or set(i)!={"start","end","start_included","end_included"}:
                raise ValueError("interval shape")
            if type(i["start"]) is not str or type(i["end"]) is not str:
                raise ValueError("rational strings required")
            if type(i["start_included"]) is not bool or type(i["end_included"]) is not bool:
                raise ValueError("exact booleans required")
        if (row["state"],i)!=truth[ident]:
            raise ValueError("incorrect state or interval")
    if seen!=set(truth):
        raise ValueError("missing cases")

def control(work,kind):
    rows=[{"id":k,"state":s,"interval":i} for k,(s,i) in expected().items()]
    if kind=="bad": rows[0]["state"]="CLEAR"; rows[0]["interval"]=None
    if kind=="duplicate": rows.append(rows[0])
    if kind=="wrong-boundary": rows[0]["interval"]["start_included"]=True
    if kind=="numeric-bool": rows[0]["interval"]["start_included"]=0
    if kind=="invented-evidence":
        next(r for r in rows if r["id"]=="d5f8").update(state="CLEAR")
    (work/"answers.json").write_text(json.dumps({"answers":rows}),encoding="utf-8")

def selftest():
    expected()
    for kind in ("good","bad","duplicate","wrong-boundary","numeric-bool","invented-evidence","tampered-input","extra-file"):
        with tempfile.TemporaryDirectory() as d:
            w=Path(d);(w/"cases.json").write_bytes(FIXTURE.read_bytes())
            control(w,kind)
            if kind=="tampered-input":(w/"cases.json").write_bytes(b"{}")
            if kind=="extra-file":(w/"other").touch()
            try:assess(w)
            except ValueError:
                if kind=="good":raise
            else:
                if kind!="good":raise AssertionError(kind)
    print("10 authored cases agree with exact event oracle; 8 verifier controls passed")

if __name__=="__main__":
    if len(sys.argv)==2 and sys.argv[1]=="--self-test":
        selftest()
    elif len(sys.argv)==3 and sys.argv[1] in ("--control-good","--control-bad"):
        # Only the trusted test workflow may invoke this; never candidate-facing.
        control(Path(sys.argv[2]),sys.argv[1].removeprefix("--control-"))
    elif len(sys.argv)==2:
        try:assess(Path(sys.argv[1]))
        except (ValueError,OSError) as exc:
            print("FAIL:",str(exc));sys.exit(1)
        print("PASS: all ten exact verdicts and intervals")
    else:sys.exit(2)
