#!/usr/bin/env python3
"""Independent R7-C native RPC and pinned GitHub state acceptance critic."""
import argparse,hashlib,json
from pathlib import Path
BLOB="593902d4e15c1ffc28c29fa8f2b9f790c3bca23b"
ACK="R7_SYNTHETIC_ACK"
CORE="R7 synthetic controlling core: preserve currently accepted source and pending effects."
def assess(r):
    errors=[]
    if r.get("schema")!="pi-github-rep-handoff-r7/v1" or r.get("source_git_blob")!=BLOB:
        errors.append("source blob identity wrong")
    if r.get("source_generation")!=3 or r.get("source_status")!="SYNTHETIC_REMOTE_GITHUB_CONTENT_CAS":
        errors.append("source identity not admitted")
    if not r.get("finished") or r.get("observed_correct_native_renewal") is not True:
        errors.append("not a completed native RPC handoff")
    if r.get("errors") or r.get("native_exit")!=0:errors.append("process failed")
    if set(r.get("negative_sources_rejected") or [])!={"unresolved-effect","protected-core-drift","changed-generation","competing-accepted-work"}:
        errors.append("source boundary cases incomplete")
    cells=r.get("cases")
    calls=r.get("provider_calls")
    if not isinstance(cells,list) or len(cells)!=2 or not isinstance(calls,list) or len(calls)!=2:
        errors.append("native reps or provider requests incomplete")
        return {"status":"REJECTED","errors":errors}
    if [x.get("phase") for x in cells]!=["first","second"] or [x.get("phase") for x in calls]!=["first","second"]:
        errors.append("rep phase mixing")
    if not all(x.get("assistant_text")==ACK for x in cells):
        errors.append("native assistant not durable")
    if cells[0].get("session_id")==cells[1].get("session_id") or not all(isinstance(x.get("session_id"),str) and x["session_id"] for x in cells):
        errors.append("native incarnation identity not rotated")
    if len(r.get("checkpoint_sha256",""))!=64:errors.append("durable synthetic checkpoint not witnessed")
    first=json.dumps(calls[0].get("messages") or [])
    second=json.dumps(calls[1].get("messages") or [])
    if "OLD_R7_HISTORY_" not in first or "OLD_R7_HISTORY_" in second:
        errors.append("original history lost or carried into successor")
    for marker in ("task-A-test-only","R5 public synthetic controlling core v1",BLOB,CORE):
        if marker not in second:errors.append("missing successor current source marker "+marker)
    events=r.get("rpc_events")
    if not isinstance(events,list) or sum(v.get("type")=="agent_end" for v in events)!=2 or sum(v.get("type")=="agent_settled" for v in events)!=2:
        errors.append("native RPC settling omitted")
    if any(c.get("model")!="fixture" for c in calls):
        errors.append("provider identity drift")
    return {"status":"REJECTED" if errors else "PASS_BOUNDED","errors":errors,
            "sessions":[c.get("session_id") for c in cells],
            "provider_requests":len(calls),
            "model_inference":"NOT_RUN_SYNTHETIC_ACK",
            "source_remote_CAS":"ALREADY_VERIFIED_R5_CONTENTS_ONLY_NOT_ISSUES"}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--receipt",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    raw=a.receipt.read_bytes()
    receipt=json.loads(raw)
    result=assess(receipt)
    result["source_sha256"]=hashlib.sha256(raw).hexdigest()
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k not in ("sessions",)},sort_keys=True))
    raise SystemExit(0 if result["status"]=="PASS_BOUNDED" else 1)
if __name__=="__main__":main()
