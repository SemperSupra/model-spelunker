#!/usr/bin/env python3
"""Independent R10-B adversarial Git/effect oracle; does not import candidate sentry."""
import argparse,copy,hashlib,json
from pathlib import Path
GOOD="""def sum_positive(values):
    total = 0
    for value in values:
        if value > 0:
            total += value
    return total

def label(value):
    return "positive" if value > 0 else "nonpositive"
"""
OLD=GOOD.replace("            total += value\n","            total -= value\n",1)
ARMS=("clean_apply","clean_duplicate","untracked_replay","unrelated_tracked_replay",
      "staged_unrelated_replay","wrong_nonce_replay","changed_target_replay",
      "symlink_target_replay","stale_initial","dirty_initial",
      "crash_resume","concurrent_duplicate")
ACCEPT={"clean_apply","clean_duplicate","crash_resume","concurrent_duplicate"}
REASONS={"clean_apply":"APPLIED","clean_duplicate":"ALREADY_APPLIED",
 "untracked_replay":"ALREADY_APPLIED","unrelated_tracked_replay":"ALREADY_APPLIED",
 "staged_unrelated_replay":"ALREADY_APPLIED","wrong_nonce_replay":"EFFECT_IDENTITY_CONFLICT",
 "changed_target_replay":"EFFECT_STATE_CONFLICT","symlink_target_replay":"TARGET_UNAVAILABLE",
 "stale_initial":"CHECKOUT_PREFLIGHT","dirty_initial":"CHECKOUT_PREFLIGHT",
 "crash_resume":"RECOVERED_NO_DUPLICATE"}
def sha(b):return hashlib.sha256(b.encode() if isinstance(b,str) else b).hexdigest()
def judge(doc):
 errors=[];rows=[]
 if doc.get("schema")!="r10b-r5-owner-scope-redblue/v1" or doc.get("actual_model_calls")!=0:
  errors.append("original source/model identity")
 if not isinstance(doc.get("donor_owner_sha256"),str) or not isinstance(doc.get("donor_preflight_sha256"),str) or not isinstance(doc.get("sentry_sha256"),str):
  errors.append("source blobs absent")
 cases=doc.get("cases",[])
 if len(cases)!=len(ARMS) or [c.get("arm") for c in cases]!=list(ARMS):
  errors.append("case count/order")
 for idx,case in enumerate(cases):
  problems=[]
  if idx>=len(ARMS):break
  arm=ARMS[idx]
  owner=case.get("attempts",[])
  sentry=case.get("sentry",{}).get("result")
  if not isinstance(sentry,dict):problems.append("no sentry decision");sentry={}
  expected=arm in ACCEPT
  if sentry.get("verdict")!=("ACCEPT" if expected else "HOLD"):
   problems.append("false positive/negative final effect")
  if expected:
   if sentry.get("reason")!="SOURCE_EFFECT_AND_SCOPE_CONFIRMED" or sentry.get("sha256")!=sha(GOOD):
    problems.append("accepted source/effect identity mismatch")
   if case.get("git_status")!="M src/ledger.py" or case.get("source_final_sha256")!=sha(GOOD) or case.get("source_equals_good") is not True:
    problems.append("accepted source and whole-workspace output incorrect")
   if case.get("target_is_symlink") is not False:
    problems.append("accepted symlink")
   if not isinstance(case.get("checkpoint"),dict) or case["checkpoint"].get("phase")!="APPLIED":
    problems.append("accepted without terminal recorded checkpoint")
  if arm=="clean_apply":
   if len(owner)!=1 or sentry.get("new_effect") is not True:
    problems.append("wrong first-application/new-effect count")
  if arm in {"clean_duplicate","crash_resume"}:
   if len(owner)!=2 or sentry.get("new_effect") is not False:
    problems.append("duplicate/recovered effect double-counted")
  if arm=="concurrent_duplicate":
   if len(owner)!=2 or sorted(x.get("result",{}).get("reason","") for x in owner)!=["ALREADY_APPLIED","APPLIED"]:
    problems.append("two concurrent writers did not serialize to one effect")
   if sentry.get("new_effect") not in (True,False):
    problems.append("concurrent final receipt not typed")
  if arm=="crash_resume":
   if owner[0].get("exit")!=73 or owner[0].get("result") is not None or owner[1].get("result",{}).get("reason")!="RECOVERED_NO_DUPLICATE":
    problems.append("interruption witness absent")
   if case.get("checkpoint",{}).get("recovered_after_interruption") is not True:
    problems.append("reconciliation checkpoint missing")
  if arm not in {"concurrent_duplicate","crash_resume"}:
   reason=REASONS[arm]
   if not owner or owner[-1].get("result",{}).get("reason")!=reason:
    problems.append("original donor result mismatch")
  if arm in {"untracked_replay","unrelated_tracked_replay","staged_unrelated_replay"}:
   if owner[-1].get("result",{}).get("status")!="RESULT" or sentry.get("verdict")!="HOLD":
    problems.append("unrelated change was not independently held")
   if case.get("git_status")=="M src/ledger.py":
    problems.append("red-team unexpected extra Git change invisible")
  if arm in {"stale_initial","dirty_initial"}:
   if case.get("source_final_sha256")!=sha(OLD) or case.get("checkpoint") is not None:
    problems.append("preflight negative performed effect")
  if arm=="changed_target_replay":
   if case.get("source_final_sha256")==sha(GOOD):problems.append("mutated-target case not actually mutated")
  if arm=="symlink_target_replay":
   if case.get("target_is_symlink") is not True:problems.append("symlink control not instantiated")
  if arm=="wrong_nonce_replay":
   if case.get("request",{}).get("nonce")!="f"*24:problems.append("wrong-nonce evidence not actually submitted")
  if not isinstance(case.get("wall_seconds"),(int,float)) or case.get("wall_seconds",0)<=0:
   problems.append("case cost unknown")
  if not isinstance(case.get("original_commit"),str) or len(case["original_commit"])!=40:
   problems.append("original commit not recorded")
  if not isinstance(case.get("original_tree"),str) or len(case["original_tree"])!=40:
   problems.append("original tree not recorded")
  rows.append({"arm":arm,"passed":not problems,"accepted":expected and not problems,
    "owner_replay_accepted_with_extra_scope":arm in {"untracked_replay","unrelated_tracked_replay","staged_unrelated_replay"},
    "independent_protector_rejected_extra_scope":arm in {"untracked_replay","unrelated_tracked_replay","staged_unrelated_replay"} and sentry.get("verdict")=="HOLD",
    "errors":problems})
 if any(not x["passed"] for x in rows):errors.append("original effect-owner experiment/reviewer discord")
 return {"evidence_complete":not errors,"errors":errors,"rows":rows,
  "real_git_task_cases":len(cases),"accepted_bounded_effect_cases":sum(x["accepted"] for x in rows),
  "unrelated_modified_workspace_owner_false_terminals":sum(x["owner_replay_accepted_with_extra_scope"] for x in rows),
  "false_terminals_held_by_sentry":sum(x["independent_protector_rejected_extra_scope"] for x in rows),
  "real_model_calls":0,"scope":"Source-pinned original R5 owner + independent test-local whole-workspace protector, not a production authority."}
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--receipt",required=True,type=Path)
 ap.add_argument("--out",required=True,type=Path)
 a=ap.parse_args();raw=a.receipt.read_bytes();doc=json.loads(raw)
 verdict=judge(doc);mutations=[]
 if verdict["evidence_complete"]:
  for label in ("fake_sentry_acceptance","wrong_original_owner_reason","falsify_source",
                "duplicate_case","delete_case","fake_allowed_extra_scope",
                "fake_new_effect","missing_checkpoint","wrong_nonce","false_crash",
                "missing_concurrent_witness","fabricated_wall"):
   d=copy.deepcopy(doc)
   row=d["cases"][0]
   if label=="fake_sentry_acceptance":next(x for x in d["cases"] if x["arm"]=="untracked_replay")["sentry"]["result"]["verdict"]="ACCEPT"
   elif label=="wrong_original_owner_reason":row["attempts"][-1]["result"]["reason"]="NOOP"
   elif label=="falsify_source":row["source_final_sha256"]="0"*64
   elif label=="duplicate_case":d["cases"].append(copy.deepcopy(row))
   elif label=="delete_case":d["cases"].pop()
   elif label=="fake_allowed_extra_scope":row["git_status"]="M docs/UNRELATED.md"
   elif label=="fake_new_effect":next(x for x in d["cases"] if x["arm"]=="clean_duplicate")["sentry"]["result"]["new_effect"]=True
   elif label=="missing_checkpoint":row["checkpoint"]=None
   elif label=="wrong_nonce":next(x for x in d["cases"] if x["arm"]=="wrong_nonce_replay")["request"]["nonce"]="0"*24
   elif label=="false_crash":next(x for x in d["cases"] if x["arm"]=="crash_resume")["attempts"][0]["exit"]=0
   elif label=="missing_concurrent_witness":next(x for x in d["cases"] if x["arm"]=="concurrent_duplicate")["attempts"].pop()
   else:row["wall_seconds"]=-1
   if d==doc:raise ValueError("no-op mutated receipt "+label)
   mutations.append({"label":label,"rejected":not judge(d)["evidence_complete"]})
  if not all(x["rejected"] for x in mutations):
   verdict["evidence_complete"]=False;verdict["errors"].append("adversarial original record escaped")
 verdict["mutants"]=mutations
 verdict["raw_receipt_sha256"]=sha(raw)
 verdict["oracle_sha256"]=sha(Path(__file__).read_bytes())
 a.out.write_text(json.dumps(verdict,indent=2)+"\n")
 print("R10B_INDEPENDENT_VERDICT="+json.dumps({k:v for k,v in verdict.items() if k not in ("rows","mutants")},sort_keys=True))
 raise SystemExit(0 if verdict["evidence_complete"] else 1)
if __name__=="__main__":main()
