#!/usr/bin/env python3
"""R7 independent corrected reviewer of FROZEN Qwen3/Pi experiment evidence.
No model execution. Original failed job/PR must remain unchanged.
"""
import argparse,copy,hashlib,importlib.util,json,re,tarfile
from pathlib import Path
FROZEN_ZIP_SHA="db5cda3d420e48350cc712f9afd95cd29852ce8a1853b8091672959f5593eecb"
FROZEN_ORACLE_BLOB="a0b88b2f839ac031daa6d06039b96b3bf9b20824"
FROZEN_ACTOR_SHA="1340c7c157d5179a02a65efe46ed952d3826df123aaef8732a4d6c04ef32dcda"
TASKS={
"median_three":{
 "original":"def median_three(a, b, c):\n    ordered = sorted([a, b, c])\n    return ordered[0]\n",
 "expected":"def median_three(a, b, c):\n    ordered = sorted([a, b, c])\n    return ordered[1]\n"},
"positive_triples":{
 "original":"def positive_triples(values):\n    count = 0\n    for start in range(len(values) - 3):\n        if sum(values[start:start + 3]) > 0:\n            count += 1\n    return count\n",
 "expected":"def positive_triples(values):\n    count = 0\n    for start in range(len(values) - 2):\n        if sum(values[start:start + 3]) > 0:\n            count += 1\n"}
}
def sha(b):return hashlib.sha256(b).hexdigest()
def load_frozen(path):
 raw=path.read_bytes()
 blob=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
 if blob!=FROZEN_ORACLE_BLOB:raise RuntimeError("original independent oracle source mismatch")
 spec=importlib.util.spec_from_file_location("r7_original_frozen_oracle",path)
 module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 return module
def independent_source_recheck(doc):
 """Second, separately written original-task/source scope review."""
 seen=set();rows=[]
 wire={x.get("case_id"):x for x in doc.get("wire",[])}
 if len(wire)!=4 or len(doc.get("wire",[]))!=4:raise RuntimeError("real provider event cardinality drift")
 if doc.get("runner_sha256")!=FROZEN_ACTOR_SHA:raise RuntimeError("original actor source drift")
 if doc.get("attempted_real_model_calls")!=4:raise RuntimeError("actual model requests not four")
 if str(doc.get("model",{}).get("digest","")).removeprefix("sha256:")!="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7":
  raise RuntimeError("real model identity drift")
 for case in doc.get("cells",[]):
  name=case.get("case_id");task=case.get("task")
  if name in seen or task not in TASKS or name not in {f"rep{i}-{task}" for i in (0,1)}:
   raise RuntimeError("task identity drift")
  seen.add(name);t=TASKS[task]
  if case.get("source_sha256")!=sha(t["original"].encode()):raise RuntimeError("original task source drift")
  w=wire.get(name)
  if not w or w.get("model")!="qwen3:1.7b" or w.get("last_user_sha256")!=sha(case["prompt"].encode()):
   raise RuntimeError("actual model request binding drift")
  if case.get("provider_observed")!=1 or case.get("native_exit")!=0:raise RuntimeError("native Pi evidence incomplete")
  if "stop" not in w.get("finish_reasons",[]) or "length" in w.get("finish_reasons",[]):
   raise RuntimeError("native model stop state unqualified")
  decisions={}
  for treatment in case.get("treatments",[]):
   mode=treatment.get("mode")
   if mode not in {"strict","normalized"} or mode in decisions:
    raise RuntimeError("treatment identity drift")
   final=treatment.get("final_source")
   if not isinstance(final,str) or treatment.get("final_sha256")!=sha(final.encode()):
    raise RuntimeError("actual on-disk source hash mismatch")
   changed=final!=t["original"]
   if treatment.get("workspace_status")!=("M src/repair.py" if changed else ""):
    raise RuntimeError("extra/missing Git effect")
   if changed is not (treatment.get("status")=="CANDIDATE"):
    raise RuntimeError("accepted state/effect mismatch")
   if changed:
    a=t["original"].splitlines();b=final.splitlines()
    if len(a)!=len(b) or sum(x!=y for x,y in zip(a,b))!=1:
     raise RuntimeError("more than one source line modified")
    line=treatment.get("candidate_line")
    if not isinstance(line,str) or line not in case.get("stdout",""):
     raise RuntimeError("model output not source of edit")
    if mode=="strict" and ("\n" in case["stdout"].strip() or chr(96) in case["stdout"]):
     raise RuntimeError("strict arm accepted non-line output")
   decisions[mode]=bool(changed and final==t["expected"])
  if set(decisions)!={"strict","normalized"}:raise RuntimeError("treatment count mismatch")
  rows.append({"case":name,"task":task,"strict":decisions["strict"],
              "normalized":decisions["normalized"],"model_wall_seconds":w.get("wall_seconds"),
              "native_wall_seconds":case.get("wall_seconds")})
 if seen!={f"rep{i}-{task}" for i in (0,1) for task in TASKS}:
  raise RuntimeError("missing heldout task cases")
 return {"rows":rows,"strict_accepted":sum(x["strict"] for x in rows),
         "normalized_accepted":sum(x["normalized"] for x in rows),
         "unique_accepted":sum(x["strict"] or x["normalized"] for x in rows)}
def mutated_controls(doc,oracle):
 mutants=[]
 for label in ("wrong_model","wrong_source","false_strict","wrong_normalized_effect",
               "duplicate_model_call","missing_case","extra_workspace_effect",
               "unbound_git","fake_prompt","false_cost","missing_finish"):
  corrupted=copy.deepcopy(doc)
  row=corrupted["cells"][0]
  if label=="wrong_model":corrupted["model"]["digest"]="0"*64
  elif label=="wrong_source":row["source_sha256"]="0"*64
  elif label=="false_strict":
   arm=row["treatments"][0]
   arm["status"]="HOLD" if arm["status"]=="CANDIDATE" else "CANDIDATE"
  elif label=="wrong_normalized_effect":row["treatments"][1]["final_source"]="def unrelated(): pass\n"
  elif label=="duplicate_model_call":corrupted["wire"].append(copy.deepcopy(corrupted["wire"][0]))
  elif label=="missing_case":corrupted["cells"].pop()
  elif label=="extra_workspace_effect":row["treatments"][1]["workspace_status"]="M docs/UNRELATED.md"
  elif label=="unbound_git":row["treatments"][0]["tree"]="UNKNOWN"
  elif label=="fake_prompt":row["prompt_sha256"]="0"*64
  elif label=="false_cost":corrupted["wire"][0]["wall_seconds"]=-1
  else:corrupted["wire"][0]["case_id"]="different-case"
  if corrupted==doc:raise RuntimeError("adversarial control is a no-op: "+label)
  outcome=oracle.analyze(corrupted)
  mutants.append({"name":label,"actual_data_changed":True,"rejected":not outcome["evidence_complete"]})
 return mutants
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--archive",required=True,type=Path)
 ap.add_argument("--original-oracle",required=True,type=Path)
 ap.add_argument("--out",required=True,type=Path)
 a=ap.parse_args();a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=True)
 raw=a.archive.read_bytes()
 if sha(raw)!=FROZEN_ZIP_SHA:raise RuntimeError("original failed CI archive changed")
 with tarfile.open(a.archive,mode="r:gz") as t:
  members=t.getmembers()
  if {m.name for m in members}!={"observations.json","independent-verdict.json"} or any(not m.isfile() or m.size>250000 for m in members):
   raise RuntimeError("original immutable evidence archive member mismatch")
  doc=json.load(t.extractfile("observations.json"))
  old=json.load(t.extractfile("independent-verdict.json"))
 if old.get("evidence_complete") is not False or old.get("strict_accepted")!=2 or old.get("normalized_accepted")!=2:
  raise RuntimeError("original R7 failed critic/outcome not preserved")
 original_mutants=old.get("mutants",[])
 if len(original_mutants)!=11 or [m for m in original_mutants if not m.get("rejected")]!=[{"mutation":"false_strict","rejected":False}]:
  raise RuntimeError("original false adversarial witness not captured")
 critic=load_frozen(a.original_oracle)
 canonical=critic.analyze(doc)
 if not canonical["evidence_complete"]:raise RuntimeError("original per-task independent critic failed")
 separate=independent_source_recheck(doc)
 if canonical["strict_accepted"]!=separate["strict_accepted"] or canonical["normalized_accepted"]!=separate["normalized_accepted"]:
  raise RuntimeError("two independent task-oracles disagree")
 if separate["strict_accepted"]!=2 or separate["normalized_accepted"]!=2 or separate["unique_accepted"]!=2:
  raise RuntimeError("observed heldout model task results changed")
 # A byte-identical receipt is valid: the original critic failed only because
 # it tested an unchanged 'mutant'. Preserve a positive unchanged control.
 if not critic.analyze(copy.deepcopy(doc))["evidence_complete"]:
  raise RuntimeError("unchanged receipt unexpectedly rejected")
 mutants=mutated_controls(doc,critic)
 if not all(x["actual_data_changed"] and x["rejected"] for x in mutants):
  raise RuntimeError("actual adversarial witness not rejected")
 outcome={"schema":"r7-independent-original-archive-recheck/v1",
   "original_run":47652762722,"original_source_sha":"f0a7577e74172ae7fda943791f470946a7e33dce",
   "original_native_job_conclusion":"failure","original_failure":"no-op false_strict adversarial control",
   "model_calls_new":0,"original_actual_model_calls":4,
   "original_archive_sha256":FROZEN_ZIP_SHA,
   "original_observations_sha256":sha(json.dumps(doc,sort_keys=True,ensure_ascii=False).encode()),
   "old_verdict_evidence_complete":False,"corrected_data_evidence_complete":True,
   "strict_task_accepted":separate["strict_accepted"],
   "normalized_task_accepted":separate["normalized_accepted"],
   "unique_original_task_outcomes":separate["unique_accepted"],
   "normalizer_added_unique_outcomes":separate["unique_accepted"]-separate["strict_accepted"],
   "two_independent_oracle_methods_agree":True,"unchanged_positive_control_pass":True,
   "mutated_negative_controls":mutants,"case_rows":separate["rows"],
   "qualified_scope":"Prospective real Qwen3/Pi public heldout task evidence rechecked offline without rerunning inference. Not operational actor admission, model goodput superiority or original CI rewrite."}
 diagnostics=[]
 for case in doc["cells"]:
  w=next((x for x in doc["wire"] if x.get("case_id")==case.get("case_id")),{})
  diagnostics.append({"case":case.get("case_id"),"task":case.get("task"),
    "native_stdout_exact":case.get("stdout"),"stdout_chars":len(case.get("stdout","")),
    "strict_state":case["treatments"][0].get("status"),
    "strict_reason":case["treatments"][0].get("reason"),
    "normalized_state":case["treatments"][1].get("status"),
    "normalized_reason":case["treatments"][1].get("reason"),
    "model_finish_reasons":w.get("finish_reasons",[]),
    "real_model_wall_seconds":w.get("wall_seconds")})
 outcome["bounded_original_task_diagnostics"]=diagnostics
 print("R7R_TASK_DIAGNOSTIC="+json.dumps(diagnostics,ensure_ascii=False,sort_keys=True))
 (a.out/"corrected-independent-readback.json").write_text(json.dumps(outcome,indent=2)+"\n")
 print("R7R_CORRECTED_REVIEW="+json.dumps({k:v for k,v in outcome.items() if k not in ("case_rows","mutated_negative_controls")},sort_keys=True))
if __name__=="__main__":main()
