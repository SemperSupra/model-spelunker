#!/usr/bin/env python3
"""Independent R7D original-task code/effect critic; no imports from the candidate normalizer."""
import argparse,copy,hashlib,json,re
from pathlib import Path
MEDIAN=("def median_three(a, b, c):\n"
        "    ordered = sorted([a, b, c])\n"
        "    return ordered[0]\n")
POSITIVE=("def positive_triples(values):\n"
          "    count = 0\n"
          "    for start in range(len(values) - 3):\n"
          "        if sum(values[start:start + 3]) > 0:\n"
          "            count += 1\n"
          "    return count\n")
EXPECTED_POSITIVE=POSITIVE.replace("len(values) - 3","len(values) - 2")
EXPECTED_STDOUT={"median_three":"return ordered[1]\n",
                 "positive_triples":"for start in range(len(values) - 2)\n"}
EXPECTED={f"rep{i}-{task}" for task in ("median_three","positive_triples") for i in (0,1)}
def sha(raw):return hashlib.sha256(raw.encode()).hexdigest()
def semantic_positive(code):
 if code!=EXPECTED_POSITIVE:return False
 try:
  context={}
  # Execute only a byte-for-byte match to independently authored known good code.
  exec(compile(code,"<known-good-public-r7d>","exec"),
       {"__builtins__":{"sum":sum,"range":range,"len":len}},context)
  fn=context["positive_triples"]
  tests=[[],[1],[1,2],[1,2,3],[0,0,0],[-1,-1,3,2],[1,2,3,4,5],
         [2,-10,9,10,-10,7],[-2,1,-2,1,-2],[-1,-1,0,6]]
  return all(fn(v)==sum(sum(v[i:i+3])>0 for i in range(max(0,len(v)-2))) for v in tests)
 except Exception:return False
def analyze(report):
 errors=[];rows=report.get("rows",[])
 if report.get("schema")!="r7d-seen-data-punctuation-replay/v1":errors.append("schema changed")
 if report.get("frozen_archive_sha256")!="db5cda3d420e48350cc712f9afd95cd29852ce8a1853b8091672959f5593eecb":
  errors.append("native original model archive changed")
 if report.get("original_source_commit")!="f0a7577e74172ae7fda943791f470946a7e33dce":
  errors.append("original source drift")
 if report.get("new_model_calls")!=0 or report.get("frozen_model_calls")!=4:
  errors.append("model-call ledger changed")
 if report.get("original_strict_accepted")!=2 or report.get("original_normalized_accepted")!=2:
  errors.append("original task history modified")
 if report.get("git_donor_blob")!="b3fcd0b25aa65543b8edea5f71094706f0d5731f":
  errors.append("Git donor drift")
 if not re.fullmatch(r"[a-f0-9]{64}",str(report.get("normalizer_source_sha256",""))):
  errors.append("normalizer source not bound")
 ids=[row.get("case") for row in rows]
 if len(rows)!=4 or set(ids)!=EXPECTED or len(set(ids))!=4:errors.append("missing/duplicate original cases")
 statuses=[]
 for row in rows:
  faults=[];task=row.get("task")
  if task not in ("median_three","positive_triples") or row.get("case")!=f"rep{row.get('rep')}-{task}":
   errors.append("bad task identity");continue
  original=MEDIAN if task=="median_three" else POSITIVE
  if row.get("original_heldout_source_sha256")!=sha(original):
   faults.append("original source hash mismatch")
  stdout=row.get("original_stdout")
  if stdout!=EXPECTED_STDOUT[task] or row.get("original_stdout_sha256")!=sha(stdout):
   faults.append("actual model text changed")
  if row.get("preflight_verdict")!="MATCH":
   faults.append("unqualified checkout")
  if not re.fullmatch(r"[a-f0-9]{40}",str(row.get("original_git_commit",""))) or not re.fullmatch(r"[a-f0-9]{40}",str(row.get("original_git_tree",""))):
   faults.append("Git identity absent")
  if row.get("original_r7_strict_accepted") is not (task=="median_three") or row.get("original_r7_normalized_accepted") is not (task=="median_three"):
   faults.append("original acceptance changed")
  actual=row.get("resulting_source")
  if not isinstance(actual,str) or row.get("resulting_source_sha256")!=sha(actual):
   faults.append("changed file bytes/hash mismatch")
   actual=""
  status=row.get("syntax_adaptation_status")
  if task=="median_three":
   if status!="HOLD" or row.get("syntax_adaptation_reason")!="UNQUALIFIED_TASK_SOURCE":
    faults.append("irrelevant task normalizer did not HOLD")
   if actual!=original or row.get("actual_git_status")!="":
    faults.append("unapproved median source effect")
   recovered=False
  else:
   if status=="CANDIDATE":
    if row.get("syntax_adaptation_reason")!="ONE_TERMINAL_COLON":
     faults.append("wrong punctuation effect kind")
    if row.get("candidate_line")!="    "+stdout.rstrip("\n")+":":
     faults.append("candidate line not model text plus exactly colon")
    if row.get("actual_git_status")!="M src/repair.py":
     faults.append("unqualified whole-workspace effect")
    if actual!=EXPECTED_POSITIVE or not semantic_positive(actual):
     faults.append("original task semantic verifier failed")
    recovered=not faults
   else:
    if status!="HOLD" or actual!=original or row.get("actual_git_status")!="":
     faults.append("unknown/invalid recovery state")
    recovered=False
  statuses.append({"case":row.get("case"),"task":task,"retrospective_recovered":recovered,
                   "original_r7_task_accepted":task=="median_three","errors":faults})
 if any(row["errors"] for row in statuses):errors.append("adversarial/semantic source or effect mismatch")
 return {"evidence_complete":not errors,"errors":errors,"cases":statuses,
         "original_r7_accepted":2,
         "newly_retrospectively_recovered":sum(x["retrospective_recovered"] for x in statuses),
         "combined_posthoc_interpretable_outcomes":2+sum(x["retrospective_recovered"] for x in statuses),
         "model_calls_new":0,
         "scope":"Strict same-output single-token syntax repair, posthoc development only. No original R7 gain credit."}
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--receipt",required=True,type=Path)
 ap.add_argument("--out",required=True,type=Path)
 a=ap.parse_args();raw=a.receipt.read_bytes();doc=json.loads(raw)
 answer=analyze(doc);mutations=[]
 if answer["evidence_complete"]:
  for label in ("wrong_archive","fake_new_inference","wrong_source","wrong_original_history",
                "duplicate_case","altered_model_output","fake_effect","wrong_git_tree",
                "false_status","different_candidate_line"):
   d=copy.deepcopy(doc)
   row=d["rows"][0]
   if label=="wrong_archive":d["frozen_archive_sha256"]="0"*64
   elif label=="fake_new_inference":d["new_model_calls"]=1
   elif label=="wrong_source":row["original_heldout_source_sha256"]="0"*64
   elif label=="wrong_original_history":d["original_strict_accepted"]=4
   elif label=="duplicate_case":d["rows"].append(copy.deepcopy(row))
   elif label=="altered_model_output":row["original_stdout"]="not-the-model-response\n"
   elif label=="fake_effect":row["actual_git_status"]="M docs/UNRELATED.md"
   elif label=="wrong_git_tree":row["original_git_tree"]="UNKNOWN"
   elif label=="false_status":row["syntax_adaptation_status"]="CANDIDATE"
   else:next(x for x in d["rows"] if x["task"]=="positive_triples")["candidate_line"]="for bad():"
   if d==doc:raise RuntimeError("no-op negative control "+label)
   mutations.append({"control":label,"rejected":not analyze(d)["evidence_complete"]})
  if not all(x["rejected"] for x in mutations):
   answer["evidence_complete"]=False;answer["errors"].append("altered witness escaped independent judge")
 answer["positive_unchanged_control_pass"]=analyze(copy.deepcopy(doc))["evidence_complete"]
 answer["mutations"]=mutations
 answer["receipt_sha256"]=hashlib.sha256(raw).hexdigest()
 answer["reviewer_sha256"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
 a.out.write_text(json.dumps(answer,indent=2)+"\n")
 print("R7D_INDEPENDENT_VERDICT="+json.dumps({k:v for k,v in answer.items() if k!="cases"},sort_keys=True))
 raise SystemExit(0 if answer["evidence_complete"] else 1)
if __name__=="__main__":main()
