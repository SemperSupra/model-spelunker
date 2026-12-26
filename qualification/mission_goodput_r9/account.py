#!/usr/bin/env python3
"""R9 goodput evidence accountant: original tasks only; zero inference or external effects.
All input is immutable public CI evidence, not authenticated production actor state.
"""
import argparse,hashlib,io,json,tarfile
from pathlib import Path
DIGEST={
 "r5":"b2cc35ca45328e337873f35f2525826b59b4f275f0924a1353a9ce58998aa521",
 "r6":"04143f99cb1f10140f66923890c0a97ef20ff90894196a99c5032af968a4110d",
 "r7":"db5cda3d420e48350cc712f9afd95cd29852ce8a1853b8091672959f5593eecb",
 "r7r":"a8143e6262613f21660a2368ed60eee8da3ef2fc8fb17c2cd5bb8f43f86d65bf",
 "r8":"d133af098b886bf30c95874bd596f0573bfc6852535f6c5745ef4d28650b4fec"}
MEMBERS={"r5":{"observations.json","independent-verdict.json"},
 "r6":{"observations.json","independent-verdict.json","llama-server.log"},
 "r7":{"observations.json","independent-verdict.json"},
 "r7r":{"corrected-independent-readback.json"},
 "r8":{"observations.json","independent-verdict.json"}}
SOURCE={"r5":"c16786d4e950d5a7c07a01448261939268424835",
"r6":"59dd6e1e6cccc87c429adeef1d0ab57c683ae3f1",
"r7":"f0a7577e74172ae7fda943791f470946a7e33dce",
"r8":"4b5d62a1709b8cad2e2b0959e3b8e67891da1101"}
RUNS={"r5":47620870974,"r6":47627766789,"r7":47652762722,"r8":47981242569}
def sha(b):return hashlib.sha256(b).hexdigest()
def load(path,label):
 raw=path.read_bytes()
 if sha(raw)!=DIGEST[label]:raise ValueError("unapproved "+label+" archive")
 with tarfile.open(fileobj=io.BytesIO(raw),mode="r:gz") as t:
  members=t.getmembers()
  if {m.name for m in members}!=MEMBERS[label] or any(not m.isfile() or m.size>250000 for m in members):
   raise ValueError("unapproved "+label+" archive members")
  return {member.name:json.load(t.extractfile(member)) for member in members if member.name.endswith(".json")}
def require(cond,reason):
 if not cond:raise ValueError(reason)
def unique(rows,key):
 index={}
 for x in rows:
  val=x.get(key)
  require(isinstance(val,str) and val not in index,"duplicate or empty "+key)
  index[val]=x
 return index
def positive_or_unknown(value):
 return value if type(value) in (float,int) and value>0 else None
def main():
 a=argparse.ArgumentParser()
 for name in DIGEST:a.add_argument("--"+name,required=True,type=Path)
 a.add_argument("--out",required=True,type=Path)
 opts=a.parse_args()
 sources={key:load(getattr(opts,key),key) for key in DIGEST}
 rows=[];receipts={}
 # R5 is known-operation *direct/native* execution and recovery, NOT model reasoning.
 obs=sources["r5"]["observations.json"];ver=sources["r5"]["independent-verdict.json"]
 require(obs.get("schema")=="mission-join-r5/native-v1","R5 original observation schema")
 require(ver.get("passed") is True and ver.get("native_experiment_cases")==22 and ver.get("accepted_unique_task_outcomes")==8,"R5 independent acceptance not proven")
 sourcecases=unique(obs.get("cases",[]),"case_id")
 judgments=unique(ver.get("cases",[]),"case_id")
 require(len(sourcecases)==len(judgments)==22 and set(sourcecases)==set(judgments),"R5 case lineage")
 for cid,decision in sorted(judgments.items()):
  attempt=sourcecases[cid]
  accepted=decision.get("task_accepted")
  require(type(accepted) is bool,"R5 independently accepted bool unavailable")
  cost=positive_or_unknown(attempt.get("wall_seconds"))
  require(cost is not None,"R5 case cost unobserved")
  rows.append({"study":"r5","source_run":RUNS["r5"],"case_id":cid,
   "work_unit":"KNOWN_OPERATION_REPETITION","model_backed":False,
   "real_model_calls":0,"original_accepted":accepted,"normalized_accepted":None,
   "unique_original_task_attempt_accepted":accepted,
   "inference_wall_seconds":None,"actor_case_wall_seconds":cost,
   "original_acceptance_source":"independent R5 exact functional/transaction oracle"})
 receipts["r5"]={"cases":22,"real_model_calls":0,"original_accepted":8,
   "experiment_oracle":"PASS","original_native_job":"SUCCESS","source_sha":SOURCE["r5"]}
 # R6 actual Qwen2.5 original model responses: task acceptance 0/4.
 obs=sources["r6"]["observations.json"];ver=sources["r6"]["independent-verdict.json"]
 require(obs.get("schema")=="mission-model-r6/v1","R6 schema drift")
 require(ver.get("evidence_complete") is True and ver.get("accepted")==0 and ver.get("attempted_real_model_calls")==4,"R6 original experiment failed custody")
 sourcecases=unique(obs.get("cells",[]),"case_id")
 decisions=unique(ver.get("rows",[]),"case")
 wire=unique(obs.get("wire",[]),"case_id")
 require(len(sourcecases)==len(decisions)==len(wire)==4 and set(sourcecases)==set(decisions)==set(wire),"R6 source/call/critic mismatch")
 for cid,decision in sorted(decisions.items()):
  accepted=decision.get("task_accepted")
  require(type(accepted) is bool,"R6 model original acceptance non-boolean")
  require(accepted is False,"R6 nonzero model-task credit fabrication")
  event=wire[cid];case=sourcecases[cid]
  callcost=positive_or_unknown(event.get("inference_wall_seconds"))
  actorcost=positive_or_unknown(case.get("pi_wall_seconds"))
  require(callcost is not None and actorcost is not None,"R6 real inference/actor elapsed unavailable")
  rows.append({"study":"r6","source_run":RUNS["r6"],"case_id":cid,
   "work_unit":"MODEL_TASK_ATTEMPT","model_backed":True,
   "real_model_calls":1,"original_accepted":accepted,"normalized_accepted":None,
   "unique_original_task_attempt_accepted":accepted,
   "inference_wall_seconds":callcost,"actor_case_wall_seconds":actorcost,
   "original_acceptance_source":"independent original one-line code/whole-workspace oracle"})
 receipts["r6"]={"cases":4,"real_model_calls":4,"original_accepted":0,
  "experiment_oracle":"PASS","original_native_job":"SUCCESS_TASK_ZERO","source_sha":SOURCE["r6"]}
 # R7 first native verdict included a correctly failed no-op adversarial mutation.
 # Only its separately authored frozen R7R reader reconciles original task acceptance.
 obs=sources["r7"]["observations.json"];first=sources["r7"]["independent-verdict.json"]
 review=sources["r7r"]["corrected-independent-readback.json"]
 require(obs.get("schema")=="mission-model-r7/prospective-v1","R7 original evidence source drift")
 require(first.get("evidence_complete") is False and first.get("strict_accepted")==2 and first.get("normalized_accepted")==2,
   "R7 original failed critic history missing")
 require(review.get("corrected_data_evidence_complete") is True and review.get("original_native_job_conclusion")=="failure" and review.get("original_actual_model_calls")==4,"R7 review/source lineage invalid")
 require(review.get("two_independent_oracle_methods_agree") is True and review.get("unchanged_positive_control_pass") is True and review.get("strict_task_accepted")==2 and review.get("normalized_task_accepted")==2 and review.get("unique_original_task_outcomes")==2,
   "R7 independent corrected task oracle not qualified")
 require(len(review.get("mutated_negative_controls",[]))==11 and all(x.get("rejected") is True for x in review["mutated_negative_controls"]),"R7 corrected independent negative controls failed")
 sourcecases=unique(obs.get("cells",[]),"case_id")
 decisions=unique(review.get("case_rows",[]),"case")
 first_decisions=unique(first.get("rows",[]),"case")
 wire=unique(obs.get("wire",[]),"case_id")
 require(len(sourcecases)==len(decisions)==len(first_decisions)==len(wire)==4 and set(sourcecases)==set(decisions)==set(first_decisions)==set(wire),"R7 case/call corrected-review disagreement")
 for cid,decision in sorted(decisions.items()):
  strict,normal=decision.get("strict"),decision.get("normalized")
  require(type(strict) is bool and type(normal) is bool,"R7 original independent accepted state invalid")
  require(strict is first_decisions[cid].get("strict_accepted") and normal is first_decisions[cid].get("normalized_accepted"),
     "R7 original and corrected task decisions mismatch")
  callcost=positive_or_unknown(wire[cid].get("wall_seconds"))
  actorcost=positive_or_unknown(sourcecases[cid].get("wall_seconds"))
  require(callcost is not None and actorcost is not None,"R7 original call wall missing")
  rows.append({"study":"r7","source_run":RUNS["r7"],"case_id":cid,
   "work_unit":"MODEL_TASK_ATTEMPT","model_backed":True,
   "real_model_calls":1,"original_accepted":strict,"normalized_accepted":normal,
   "unique_original_task_attempt_accepted":strict or normal,
   "inference_wall_seconds":callcost,"actor_case_wall_seconds":actorcost,
   "original_acceptance_source":"frozen R7R independent corrected review; original CI FAIL retained"})
 receipts["r7"]={"cases":4,"real_model_calls":4,"original_accepted":2,
  "experiment_oracle":"PASS_AFTER_SEPARATE_FROZEN_REVIEW","original_native_job":"FAIL_REVIEWER_NOOP","source_sha":SOURCE["r7"]}
 # R8 new prospective treatment, no marginal accepted work; independent exact original pass.
 obs=sources["r8"]["observations.json"];ver=sources["r8"]["independent-verdict.json"]
 require(obs.get("schema")=="mission-model-r8/prospective-v1","R8 schema drift")
 require(ver.get("evidence_complete") is True and ver.get("strict_accepted")==1 and ver.get("normalized_accepted")==1 and ver.get("calls")==4,"R8 independent source and outcome invalid")
 sourcecases=unique(obs.get("cells",[]),"case_id")
 decisions=unique(ver.get("rows",[]),"case")
 wire=unique(obs.get("wire",[]),"case_id")
 require(len(sourcecases)==len(decisions)==len(wire)==4 and set(sourcecases)==set(decisions)==set(wire),"R8 source/call/critic mismatch")
 for cid,decision in sorted(decisions.items()):
  strict,normal=decision.get("strict_accepted"),decision.get("normalized_accepted")
  require(type(strict) is bool and type(normal) is bool,"R8 output acceptance flags invalid")
  callcost=positive_or_unknown(wire[cid].get("wall_seconds"))
  actorcost=positive_or_unknown(sourcecases[cid].get("wall_seconds"))
  require(callcost is not None and actorcost is not None,"R8 original model cost unavailable")
  rows.append({"study":"r8","source_run":RUNS["r8"],"case_id":cid,
   "work_unit":"MODEL_TASK_ATTEMPT","model_backed":True,"real_model_calls":1,
   "original_accepted":strict,"normalized_accepted":normal,
   "unique_original_task_attempt_accepted":strict or normal,
   "inference_wall_seconds":callcost,"actor_case_wall_seconds":actorcost,
   "original_acceptance_source":"independent R8 original Git/function/scope oracle"})
 receipts["r8"]={"cases":4,"real_model_calls":4,"original_accepted":1,
   "experiment_oracle":"PASS","original_native_job":"SUCCESS","source_sha":SOURCE["r8"]}
 require(len(rows)==34,"not all actual known/model task attempts accounted")
 identities=[(x["study"],x["case_id"]) for x in rows]
 require(len(identities)==len(set(identities)),"duplicate task attempt charged twice")
 model_rows=[r for r in rows if r["model_backed"]]
 require(len(model_rows)==12 and sum(x["real_model_calls"] for x in model_rows)==12 and sum(x["unique_original_task_attempt_accepted"] for x in model_rows)==3,
   "model backed accepted-work reconciliation")
 require(sum(x["unique_original_task_attempt_accepted"] for x in rows if x["study"]=="r5")==8,
   "known operation results drift")
 result={"schema":"harness-crystallization-r9-goodput-ledger/v1",
   "source_archives_sha256":DIGEST,"source_commits":SOURCE,"source_runs":RUNS,
   "original_corpus_task_attempts":34,"model_task_attempts":12,"real_model_calls":12,
   "model_task_attempts_accepted_original":3,"known_operation_attempts_accepted":8,
   "posthoc_reinterpretation_task_credit":0,"original_r7_native_ci_status":"FAIL_REVIEWER_NOOP",
   "r7_independent_corrective_review":"PASS_BOUNDED","costs":{
     "real_model_inference_wall_seconds_observed":round(sum(x["inference_wall_seconds"] for x in model_rows),6),
     "native_model_actor_wall_seconds_observed":round(sum(x["actor_case_wall_seconds"] for x in model_rows),6),
     "known_operation_case_wall_seconds_observed":round(sum(x["actor_case_wall_seconds"] for x in rows if x["study"]=="r5"),6),
     "model_download_setup_wall_seconds":"UNKNOWN_NOT_ZERO",
     "exact_model_tokens":"UNKNOWN_NOT_ZERO","energy":"UNKNOWN_NOT_ZERO",
     "all_cost_denominator_complete":False},
   "comparability":"NO_CROSS_STUDY_CAUSAL_GOODPUT_CLAIM_DIFFERENT_TASKS_MODELS_COSTS",
   "receipts":receipts,"rows":rows,
   "disposition":"REFERENCE_ACCOUNTING_ONLY; model/http tool responses and posthoc parser views are not independent accepted work units"}
 out=opts.out;out.parent.mkdir(parents=True,exist_ok=True)
 out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
 print("R9_GOODPUT_ACCOUNT="+json.dumps({k:v for k,v in result.items() if k not in ("rows","receipts")},sort_keys=True))
if __name__=="__main__":main()
