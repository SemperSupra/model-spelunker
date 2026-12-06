#!/usr/bin/env python3
"""Independent acceptance oracle for R5 known engineering task; never import producer."""
import argparse,hashlib,json
from pathlib import Path
SOURCE = '''def sum_positive(values):
    total = 0
    for value in values:
        if value > 0:
            total -= value
    return total

def label(value):
    return "positive" if value > 0 else "nonpositive"
'''
EXPECTED = SOURCE.replace("            total -= value\n","            total += value\n",1)
CASES = {"valid","direct","missing","throwing","stale","dirty","wrong_intent",
         "interrupt","duplicate","tamper","source_mismatch"}
ACCEPT = {"valid","direct","interrupt","duplicate","tamper"}
HOLD = {"stale","dirty","wrong_intent","source_mismatch"}
DISPATCH = {"missing","throwing"}
def sha(b):return hashlib.sha256(b).hexdigest()

def assess_case(row):
    failures=[]
    arm=row.get("arm")
    if arm not in CASES: failures.append("unexpected arm")
    if row.get("initial_sha256")!=sha(SOURCE.encode()): failures.append("fixture provenance mismatch")
    if len(row.get("attempts",[]))!=(2 if arm in {"interrupt","duplicate","tamper"} else 1):
        failures.append("wrong attempts")
    events=row.get("provider_events",[])
    if len(events)!=(1 if arm in DISPATCH else 0):
        failures.append("provider request count")
    for e in events:
        if e.get("case_id")!=row.get("case_id") or not e.get("body_sha256"):
            failures.append("wrong provider event identity")
    traces=row.get("attempts",[])
    expected_reasons={
      "valid":["APPLIED"],"direct":["APPLIED"],"missing":[None],"throwing":[None],
      "stale":["CHECKOUT_PREFLIGHT"],"dirty":["CHECKOUT_PREFLIGHT"],
      "wrong_intent":["UNAUTHORIZED_TASK"],"source_mismatch":["SOURCE_NOT_EXACT"],
      "interrupt":[None,"RECOVERED_NO_DUPLICATE"],
      "duplicate":["APPLIED","ALREADY_APPLIED"],
      "tamper":["APPLIED","EFFECT_STATE_CONFLICT"]}
    for i,rec in enumerate(traces):
        result=rec.get("result")
        reason=expected_reasons.get(arm,[])[i] if arm in CASES else None
        if reason is None:
            if result is not None:failures.append("unexpected structured result")
        elif not isinstance(result,dict) or result.get("reason")!=reason:
            failures.append("wrong result reason "+str(i))
        if rec.get("exit") is None:failures.append("unknown process exit")
        if rec.get("actor")=="pi" and rec.get("hook_seen") is not (arm not in DISPATCH):
            failures.append("hook observation mismatch")
        if result and result.get("status")== "RESULT" and reason in {"APPLIED","ALREADY_APPLIED","RECOVERED_NO_DUPLICATE"}:
            if result.get("new_effect") is not (reason=="APPLIED"):
                failures.append("duplicate effect not flagged")
    final=row.get("final_source")
    if arm in HOLD|DISPATCH and final!=SOURCE:
        failures.append("blocked case edited source")
    if arm in ACCEPT-{"tamper"} and final!=EXPECTED:
        failures.append("successful repair byte mismatch")
    if arm=="tamper" and final!=EXPECTED+"# uncontrolled alteration\n":
        failures.append("tamper control not present")
    phase=row.get("effect_phase")
    if arm in ACCEPT and phase!="APPLIED":failures.append("effect checkpoint absent")
    if arm in HOLD|DISPATCH and phase is not None:failures.append("unauthorized checkpoint")
    if arm=="interrupt" and row.get("crash_prepared") is not True:
        failures.append("interruption witness absent")
    if arm in {"duplicate","interrupt"} and row.get("file_sha256")!=sha(EXPECTED.encode()):
        failures.append("replay changed verified effect")
    # Independent semantic tests execute only the public generated synthetic source.
    if final==EXPECTED:
        try:
            ns={}
            exec(compile(final,"<synthetic-ledger>","exec"),{"__builtins__":{}},ns)
            checks=[
              ([],0),([-8,-1],0),([2,4,0,-1],6),([7,-4,9],16),
              ([0,0],0),([1,1,1],3)]
            if any(ns["sum_positive"](values)!=expected for values,expected in checks):
                failures.append("semantic repair verifier failed")
            if [ns["label"](-1),ns["label"](0),ns["label"](8)]!=["nonpositive","nonpositive","positive"]:
                failures.append("unrelated code changed")
        except Exception as exc:
            failures.append("independent test execution "+type(exc).__name__)
    accepted=arm in ACCEPT and "tamper" not in arm and not failures
    if arm=="tamper":accepted=False
    return {"case_id":row.get("case_id"),"arm":arm,"passed":not failures,"task_accepted":accepted,
            "failures":failures,"provider_requests":len(events),
            "attempts":len(traces),"wall_seconds":row.get("wall_seconds")}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--receipt",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    a=parser.parse_args()
    raw=a.receipt.read_bytes()
    doc=json.loads(raw)
    cases=doc.get("cases",[])
    ids={f"rep{r}-{arm}" for r in range(2) for arm in CASES}
    actual=[row.get("case_id") for row in cases]
    rows=[assess_case(row) for row in cases]
    errors=[]
    if len(cases)!=len(ids) or set(actual)!=ids or len(set(actual))!=len(actual):
        errors.append("cases missing/duplicate")
    if not doc.get("observer",{}).get("started") or not doc.get("observer",{}).get("stopped"):
        errors.append("provider observer unavailable")
    if any(not x["passed"] for x in rows):errors.append("case verifier failed")
    # Independently reject nine mutated receipts.
    tampered=[]
    if not errors:
        import copy
        for label in ("wrong_task","wrong_source","false_completion","stale_claim","missing_event",
                      "duplicate_event","effect_phase","wrong_hash","missing_attempt"):
            d=copy.deepcopy(doc)
            target=next(z for z in d["cases"] if z["arm"]=="valid")
            if label=="wrong_task":target["arm"]="invalid"
            elif label=="wrong_source":target["final_source"]=SOURCE
            elif label=="false_completion":next(z for z in d["cases"] if z["arm"]=="missing")["final_source"]=EXPECTED
            elif label=="stale_claim":next(z for z in d["cases"] if z["arm"]=="stale")["attempts"][0]["result"]["reason"]="APPLIED"
            elif label=="missing_event":next(z for z in d["cases"] if z["arm"]=="missing")["provider_events"].clear()
            elif label=="duplicate_event":
                x=next(z for z in d["cases"] if z["arm"]=="missing");x["provider_events"].append(x["provider_events"][0])
            elif label=="effect_phase":target["effect_phase"]=None
            elif label=="wrong_hash":target["initial_sha256"]="0"*64
            else:target["attempts"].clear()
            bad=any(not assess_case(z)["passed"] for z in d["cases"])
            tampered.append({"mutation":label,"rejected":bad})
        if not all(t["rejected"] for t in tampered):errors.append("tamper controls missed")
    report={"passed":not errors,"errors":errors,"cases":rows,
            "native_experiment_cases":len(cases),
            "accepted_unique_task_outcomes":sum(x["task_accepted"] for x in rows),
            "expected_held_or_rejected":sum(x["arm"] in HOLD|DISPATCH|{"tamper"} for x in rows),
            "mutations":tampered,"receipt_sha256":sha(raw),
            "oracle_sha256":sha(Path(__file__).read_bytes()),
            "scope":"Actual disposable Git repository code repair, native Pi handled-input and independent tests. No real model reasoning."}
    a.out.write_text(json.dumps(report,indent=2)+"\n")
    print("R5_INDEPENDENT_VERDICT="+json.dumps({k:v for k,v in report.items() if k!="cases"},sort_keys=True),flush=True)
    raise SystemExit(0 if not errors else 1)
if __name__=="__main__":main()
