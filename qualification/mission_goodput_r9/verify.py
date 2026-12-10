#!/usr/bin/env python3
"""Independent R9 goodput ledger critic, reading original CI sources, never importing accountant."""
import argparse,copy,hashlib,io,json,tarfile
from pathlib import Path
DIGEST={"r5":"b2cc35ca45328e337873f35f2525826b59b4f275f0924a1353a9ce58998aa521",
"r6":"04143f99cb1f10140f66923890c0a97ef20ff90894196a99c5032af968a4110d",
"r7":"db5cda3d420e48350cc712f9afd95cd29852ce8a1853b8091672959f5593eecb",
"r7r":"a8143e6262613f21660a2368ed60eee8da3ef2fc8fb17c2cd5bb8f43f86d65bf",
"r8":"d133af098b886bf30c95874bd596f0573bfc6852535f6c5745ef4d28650b4fec"}
SOURCES={"r5":"c16786d4e950d5a7c07a01448261939268424835",
"r6":"59dd6e1e6cccc87c429adeef1d0ab57c683ae3f1",
"r7":"f0a7577e74172ae7fda943791f470946a7e33dce",
"r8":"4b5d62a1709b8cad2e2b0959e3b8e67891da1101"}
RUNS={"r5":47620870974,"r6":47627766789,"r7":47652762722,"r8":47981242569}
FILES={"r5":{"observations.json","independent-verdict.json"},
"r6":{"observations.json","independent-verdict.json","llama-server.log"},
"r7":{"observations.json","independent-verdict.json"},
"r7r":{"corrected-independent-readback.json"},
"r8":{"observations.json","independent-verdict.json"}}
def digest(b):return hashlib.sha256(b).hexdigest()
def load(path,key):
 raw=path.read_bytes()
 if digest(raw)!=DIGEST[key]:raise ValueError("unapproved raw CI "+key)
 with tarfile.open(fileobj=io.BytesIO(raw),mode="r:gz") as t:
  members=t.getmembers()
  if {m.name for m in members}!=FILES[key] or any(not m.isfile() or m.size>250000 for m in members):
   raise ValueError("invalid original member set "+key)
  return {x.name:json.load(t.extractfile(x)) for x in members if x.name.endswith(".json")}
def raw_expected(sources):
 rows={}
 r5=sources["r5"];o=r5["observations.json"];v=r5["independent-verdict.json"]
 if v.get("passed") is not True or v.get("accepted_unique_task_outcomes")!=8:raise ValueError("R5 original verifier false")
 known={x["case_id"]:x for x in o["cases"]}
 for x in v["cases"]:
  key=("r5",x["case_id"]);source=known[x["case_id"]]
  rows[key]={"accepted":x["task_accepted"],"normal":None,"model":False,
   "model_calls":0,"model_wall":None,"actor_wall":source["wall_seconds"]}
 r6=sources["r6"];o=r6["observations.json"];v=r6["independent-verdict.json"]
 if v.get("evidence_complete") is not True or v.get("accepted")!=0:raise ValueError("R6 raw acceptance invalid")
 cells={x["case_id"]:x for x in o["cells"]}
 wire={x["case_id"]:x for x in o["wire"]}
 for x in v["rows"]:
  key=("r6",x["case"]);c=cells[x["case"]];w=wire[x["case"]]
  rows[key]={"accepted":x["task_accepted"],"normal":None,"model":True,
   "model_calls":1,"model_wall":w["inference_wall_seconds"],"actor_wall":c["pi_wall_seconds"]}
 r7=sources["r7"];o=r7["observations.json"];v=r7["independent-verdict.json"]
 c=sources["r7r"]["corrected-independent-readback.json"]
 if v.get("evidence_complete") is not False or v.get("strict_accepted")!=2 or c.get("corrected_data_evidence_complete") is not True or c.get("two_independent_oracle_methods_agree") is not True or c.get("original_native_job_conclusion")!="failure":raise ValueError("R7 native fail/review mismatch")
 if c.get("strict_task_accepted")!=2 or c.get("normalized_task_accepted")!=2 or c.get("unique_original_task_outcomes")!=2:raise ValueError("R7 review accepted drift")
 cells={x["case_id"]:x for x in o["cells"]}
 wire={x["case_id"]:x for x in o["wire"]}
 for x in c["case_rows"]:
  key=("r7",x["case"]);r=cells[x["case"]];w=wire[x["case"]]
  rows[key]={"accepted":x["strict"],"normal":x["normalized"],"model":True,
   "model_calls":1,"model_wall":w["wall_seconds"],"actor_wall":r["wall_seconds"]}
 r8=sources["r8"];o=r8["observations.json"];v=r8["independent-verdict.json"]
 if v.get("evidence_complete") is not True or v.get("strict_accepted")!=1 or v.get("normalized_accepted")!=1:raise ValueError("R8 original independent verdict invalid")
 cells={x["case_id"]:x for x in o["cells"]};wire={x["case_id"]:x for x in o["wire"]}
 for x in v["rows"]:
  key=("r8",x["case"]);r=cells[x["case"]];w=wire[x["case"]]
  rows[key]={"accepted":x["strict_accepted"],"normal":x["normalized_accepted"],"model":True,
   "model_calls":1,"model_wall":w["wall_seconds"],"actor_wall":r["wall_seconds"]}
 if len(rows)!=34 or len({key for key in rows if key[0]=="r5"})!=22 or any(len({key for key in rows if key[0]==s})!=4 for s in ("r6","r7","r8")):
  raise ValueError("missing/duplicated original source cases")
 return rows
def audit(ledger,original):
 errors=[]
 if ledger.get("schema")!="harness-crystallization-r9-goodput-ledger/v1":errors.append("schema")
 if ledger.get("source_archives_sha256")!=DIGEST or ledger.get("source_commits")!=SOURCES or ledger.get("source_runs")!=RUNS:errors.append("immutable source identities")
 if ledger.get("original_corpus_task_attempts")!=34 or ledger.get("model_task_attempts")!=12 or ledger.get("real_model_calls")!=12:errors.append("all actual attempts/calls")
 if ledger.get("model_task_attempts_accepted_original")!=3 or ledger.get("known_operation_attempts_accepted")!=8:errors.append("accepted-work fabrication")
 if ledger.get("posthoc_reinterpretation_task_credit")!=0:errors.append("posthoc promoted")
 if ledger.get("original_r7_native_ci_status")!="FAIL_REVIEWER_NOOP" or ledger.get("r7_independent_corrective_review")!="PASS_BOUNDED":errors.append("original R7 critic fail hidden")
 if ledger.get("comparability")!="NO_CROSS_STUDY_CAUSAL_GOODPUT_CLAIM_DIFFERENT_TASKS_MODELS_COSTS":errors.append("fabricated cross-task comparison")
 if ledger.get("disposition")!="REFERENCE_ACCOUNTING_ONLY; model/http tool responses and posthoc parser views are not independent accepted work units":errors.append("unapproved authority")
 rows=ledger.get("rows",[])
 keys=[(r.get("study"),r.get("case_id")) for r in rows]
 if len(keys)!=34 or len(set(keys))!=34 or set(keys)!=set(original):errors.append("task attempt duplicate/omission")
 mapped={key:r for key,r in zip(keys,rows)}
 for key,source in original.items():
  if key not in mapped:continue
  row=mapped[key];study,case=key
  for field,want in [("source_run",RUNS[study]),("work_unit","KNOWN_OPERATION_REPETITION" if study=="r5" else "MODEL_TASK_ATTEMPT"),
                     ("model_backed",source["model"]),("real_model_calls",source["model_calls"]),
                     ("original_accepted",source["accepted"]),("normalized_accepted",source["normal"]),
                     ("unique_original_task_attempt_accepted",source["accepted"] if source["normal"] is None else source["accepted"] or source["normal"]),
                     ("inference_wall_seconds",source["model_wall"]),("actor_case_wall_seconds",source["actor_wall"])]:
   if row.get(field)!=want or type(row.get(field)) not in (type(want),) and want is not None:
    errors.append(study+":"+case+":"+field)
  source_kind=("independent R5 exact functional/transaction oracle" if study=="r5" else
     "independent original one-line code/whole-workspace oracle" if study=="r6" else
     "frozen R7R independent corrected review; original CI FAIL retained" if study=="r7" else
     "independent R8 original Git/function/scope oracle")
  if row.get("original_acceptance_source")!=source_kind:errors.append(study+":"+case+":source acceptance")
 c=ledger.get("costs",{})
 model=[r for k,r in original.items() if r["model"]]
 known=[r for k,r in original.items() if not r["model"]]
 if len(model)!=12 or len(known)!=22 or any(type(r["model_wall"]) not in (int,float) or r["model_wall"]<=0 for r in model):errors.append("unobserved model call costs")
 if c.get("real_model_inference_wall_seconds_observed")!=round(sum(r["model_wall"] for r in model),6):errors.append("model cost drift")
 if c.get("native_model_actor_wall_seconds_observed")!=round(sum(r["actor_wall"] for r in model),6):errors.append("actor cost drift")
 if c.get("known_operation_case_wall_seconds_observed")!=round(sum(r["actor_wall"] for r in known),6):errors.append("known operation cost drift")
 for field in ("model_download_setup_wall_seconds","exact_model_tokens","energy"):
  if c.get(field)!="UNKNOWN_NOT_ZERO":errors.append("unknown cost fabricated as numeric zero")
 if c.get("all_cost_denominator_complete") is not False:errors.append("false complete cost denominator")
 receipts=ledger.get("receipts",{})
 if set(receipts)!={"r5","r6","r7","r8"}:errors.append("run receipts missing")
 else:
  for study,n,accepted,calls in (("r5",22,8,0),("r6",4,0,4),("r7",4,2,4),("r8",4,1,4)):
   r=receipts[study]
   if r.get("cases")!=n or r.get("real_model_calls")!=calls or r.get("original_accepted")!=accepted or r.get("source_sha")!=SOURCES[study]:
    errors.append(study+":run receipt")
  if receipts["r7"].get("original_native_job")!="FAIL_REVIEWER_NOOP":errors.append("R7 original CI failed result hidden")
 return errors
def main():
 a=argparse.ArgumentParser()
 for key in DIGEST:a.add_argument("--"+key,required=True,type=Path)
 a.add_argument("--ledger",required=True,type=Path)
 a.add_argument("--out",required=True,type=Path)
 args=a.parse_args()
 data={key:load(getattr(args,key),key) for key in DIGEST}
 originals=raw_expected(data)
 raw=args.ledger.read_bytes();ledger=json.loads(raw)
 errors=audit(ledger,originals)
 mutated=[]
 if not errors:
  names=("source_digest","forged_acceptance","promote_posthoc","unknown_token_zero",
   "task_double_count","drop_task","model_call_fabrication","r7_failed_ci_hidden",
   "actor_cost_falsified","wrong_task_origin","false_complete_denominator","false_comparable",
   "r7_wrong_reviewer","model_task_as_known","original_acceptance_rate_fabrication")
  for name in names:
   doc=copy.deepcopy(ledger)
   row=doc["rows"][0]
   if name=="source_digest":doc["source_archives_sha256"]["r7"]="0"*64
   elif name=="forged_acceptance":row["original_accepted"]=not row["original_accepted"]
   elif name=="promote_posthoc":doc["posthoc_reinterpretation_task_credit"]=2
   elif name=="unknown_token_zero":doc["costs"]["exact_model_tokens"]=0
   elif name=="task_double_count":doc["rows"].append(copy.deepcopy(row))
   elif name=="drop_task":doc["rows"].pop()
   elif name=="model_call_fabrication":doc["real_model_calls"]=11
   elif name=="r7_failed_ci_hidden":doc["original_r7_native_ci_status"]="SUCCESS"
   elif name=="actor_cost_falsified":row["actor_case_wall_seconds"]=0
   elif name=="wrong_task_origin":row["original_acceptance_source"]="SELF_REPORTED"
   elif name=="false_complete_denominator":doc["costs"]["all_cost_denominator_complete"]=True
   elif name=="false_comparable":doc["comparability"]="CAUSAL_GAIN"
   elif name=="r7_wrong_reviewer":doc["receipts"]["r7"]["original_native_job"]="SUCCESS"
   elif name=="model_task_as_known":doc["rows"][22]["work_unit"]="KNOWN_OPERATION_REPETITION"
   else:doc["model_task_attempts_accepted_original"]=4
   if doc==ledger:raise ValueError("no-op goodput adversarial control "+name)
   mutated.append({"name":name,"modified":True,"rejected":bool(audit(doc,originals))})
  if not all(x["rejected"] for x in mutated):errors.append("corrupt goodput control not rejected")
 outcome={"schema":"r9-independent-goodput-verdict/v1","evidence_complete":not errors,
   "errors":errors,"source_archives_checked":5,"original_task_attempts":34,
   "actual_real_model_calls":12,"original_model_accepted_attempts":3,
   "known_operation_accepted_attempts":8,"posthoc_promoted":0,
   "r7_original_native_ci":"FAIL_REVIEWER_NOOP",
   "unknown_full_costs_remain_unknown":True,
   "positive_unchanged_control_passed":not audit(copy.deepcopy(ledger),originals),
   "mutated_negative_controls":mutated,"ledger_sha256":digest(raw),
   "reviewer_sha256":digest(Path(__file__).read_bytes())}
 args.out.parent.mkdir(parents=True,exist_ok=True)
 args.out.write_text(json.dumps(outcome,sort_keys=True,indent=2)+"\n")
 print("R9_GOODPUT_INDEPENDENT_VERDICT="+json.dumps({k:v for k,v in outcome.items() if k!="mutated_negative_controls"},sort_keys=True))
 raise SystemExit(0 if not errors else 1)
if __name__=="__main__":main()
