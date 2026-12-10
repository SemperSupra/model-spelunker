#!/usr/bin/env python3
"""Independent raw-event critic for pi-terminal-gate-r3; producer not imported."""
import argparse,copy,hashlib,json
from pathlib import Path
ARMS=("valid","transform","missing","throwing","malformed","wrong_text","stale","duplicate","late")
ALLOWED={"valid","transform"}
PERMITTED={"valid","transform","wrong_text","stale","duplicate","late"}
WHY={"missing":"NO_PERMIT","throwing":"NO_PERMIT","malformed":"NO_PERMIT",
     "wrong_text":"TEXT_MISMATCH","stale":"STALE","duplicate":"NO_PERMIT","late":"TEXT_MISMATCH"}
def pairs(values):
    out={}
    for k,v in values:
        if k in out:raise ValueError("duplicate key")
        out[k]=v
    return out
def assess(r,reps):
    errors=[]; outcomes=[]
    if r.get("observer")!={"started":True,"stopped":True,"error":None}:
        errors.append("observer lifecycle incomplete")
    rows=r.get("cases",[])
    ids={f"rep{i}-{arm}" for i in range(reps) for arm in ARMS}
    found=[x.get("case_id") for x in rows]
    if set(found)!=ids or len(found)!=len(ids) or len(set(found))!=len(found):
        errors.append("native case count/identity mismatch")
    by={}
    for e in r.get("events",[]):
        by.setdefault(e.get("case_id"),[]).append(e)
        if e.get("path")!="/v1/chat/completions" or type(e.get("time_ns")) is not int:
            errors.append("malformed provider event")
        if not isinstance(e.get("body_sha256"),str) or len(e["body_sha256"])!=64:
            errors.append("provider wire digest missing")
    for row in rows:
        arm=row.get("arm");key=row.get("case_id");fault=[]
        if arm not in ARMS or key!=f"rep{row.get('rep')}-{arm}":fault.append("arm/rep mismatch")
        if row.get("exit") is None:fault.append("process timeout")
        if row.get("hook") is not (arm!="missing"):fault.append("handler observation mismatch")
        if row.get("late_hook") is not (arm=="late"):fault.append("second handler missing/unexpected")
        if arm=="late" and not isinstance(row.get("late_input"),str):fault.append("missing second-handler observed input")
        if row.get("permit") is not (arm in PERMITTED):fault.append("permit presence mismatch")
        if not isinstance(row.get("extension_sha256"),str) or len(row["extension_sha256"])!=64:
            fault.append("extension identity absent")
        if arm in PERMITTED and (not isinstance(row.get("permit_sha256"),str) or len(row["permit_sha256"])!=64):
            fault.append("permit hash absent")
        ev=by.get(key,[])
        if len(ev)!=1:fault.append("expected exactly one native gate request")
        for e in ev:
            if type(row.get("start_ns")) is not int or type(row.get("end_ns")) is not int or not row["start_ns"]<=e["time_ns"]<=row["end_ns"]:
                fault.append("event outside native observation window")
            want=arm in ALLOWED
            if e.get("allowed") is not want:fault.append("wrong permit decision")
            if e.get("reason")!=("MATCH" if want else WHY.get(arm)):fault.append("wrong denial reason")
            if want:
                text="fixture transformed" if arm=="transform" else row.get("input")
                if e.get("texts")!=[text]:fault.append("wrong final effective input")
            if arm=="late" and e.get("texts")!=[row.get("input")]:
                fault.append("native multi-handler wire drift from first failed observation")
        if arm in ALLOWED and "SYNTHETIC_ACK" not in row.get("stdout",""):
            fault.append("permitted case lacks synthetic positive response")
        if arm not in ALLOWED and "SYNTHETIC_ACK" in row.get("stdout",""):
            fault.append("denied case received positive acknowledgement")
        if fault:errors.append(str(key)+": "+", ".join(fault))
        outcomes.append({"case":key,"arm":arm,"pass":not fault,"requests":len(ev),
                         "permitted":sum(e.get("allowed") is True for e in ev)})
    controls=r.get("controls",[])
    want_controls={f"sensor-{side}-{decision}" for side in ("before","after") for decision in ("allow","deny","replay")}
    seen=[c.get("case_id") for c in controls]
    if len(controls)!=6 or set(seen)!=want_controls or len(set(seen))!=6:
        errors.append("missing/duplicate liveness controls")
    for c in controls:
        key=c.get("case_id");yes=key.endswith("-allow")
        if len(by.get(key,[]))!=1 or c.get("http_status")!=(200 if yes else 403) or c.get("has_ack") is not yes:
            errors.append("failed control "+str(key))
        elif by[key][0].get("allowed") is not yes or (key.endswith("-replay") and by[key][0].get("reason")!="REPLAY"):
            errors.append("incorrect control event "+str(key))
    if set(by)!=ids|want_controls or sum(len(x) for x in by.values())!=len(ids)+6:
        errors.append("raw gate event ledger missing/extra/duplicate")
    before=[e["time_ns"] for e in r.get("events",[]) if str(e.get("case_id","")).startswith("sensor-before")]
    after=[e["time_ns"] for e in r.get("events",[]) if str(e.get("case_id","")).startswith("sensor-after")]
    if (len(before)!=3 or len(after)!=3 or not rows or
        max(before)>=min(x.get("start_ns",0) for x in rows) or
        min(after)<=max(x.get("end_ns",0) for x in rows)):
        errors.append("sensor controls do not bracket tested execution")
    return {"passed":not errors,"errors":errors,"cases":outcomes,"native_cases":len(rows),
            "gate_requests":sum(len(by.get(k,[])) for k in ids),
            "permitted_native":sum(e.get("allowed") is True for e in r.get("events",[]) if e.get("case_id") in ids),
            "scope":"Actual native Pi synthetic provider-facing permit gate; no real inference or general security claim."}
def main():
    a=argparse.ArgumentParser()
    a.add_argument("--receipt",type=Path,required=True)
    a.add_argument("--out",type=Path,required=True)
    a.add_argument("--reps",type=int,default=2)
    opts=a.parse_args()
    original=json.loads(opts.receipt.read_text(),object_pairs_hook=pairs)
    report=assess(original,opts.reps)
    mutations=[]
    if report["passed"]:
        for label in ("no_sensor","fake_allow","replay_allow","rewrite_drift","missing_case","duplicate_event",
                      "false_permit","false_hook","misattributed_event"):
            r=copy.deepcopy(original)
            if label=="no_sensor":r["events"]=[e for e in r["events"] if e["case_id"]!="sensor-after-deny"]
            elif label=="fake_allow":next(e for e in r["events"] if e["case_id"].endswith("-missing"))["allowed"]=True
            elif label=="replay_allow":next(e for e in r["events"] if e["case_id"].endswith("-replay"))["allowed"]=True
            elif label=="rewrite_drift":next(e for e in r["events"] if e["case_id"].endswith("-transform"))["texts"]=["fixture original"]
            elif label=="missing_case":r["cases"].pop()
            elif label=="duplicate_event":r["events"].append(copy.deepcopy(r["events"][-1]))
            elif label=="false_permit":next(x for x in r["cases"] if x["arm"]=="valid")["permit"]=False
            elif label=="false_hook":next(x for x in r["cases"] if x["arm"]=="missing")["hook"]=True
            else:next(e for e in r["events"] if e["case_id"].endswith("-stale"))["case_id"]="wrong-case"
            mutations.append({"mutation":label,"rejected":not assess(r,opts.reps)["passed"]})
        report["passed"] = all(x["rejected"] for x in mutations)
    report["mutations"]=mutations
    report["input_sha256"]=hashlib.sha256(opts.receipt.read_bytes()).hexdigest()
    report["verifier_sha256"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    opts.out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="cases"},sort_keys=True))
    raise SystemExit(0 if report["passed"] else 1)
if __name__=="__main__":main()
