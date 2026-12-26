#!/usr/bin/env python3
"""Independent R6 original-task verifier. No candidate-module imports."""
import argparse,copy,hashlib,json,re
from pathlib import Path
CODE={
"positive_sum":{
 "original":"def sum_positive(values):\n    total = 0\n    for value in values:\n        if value > 0:\n            total -= value\n    return total\n",
 "correct":"def sum_positive(values):\n    total = 0\n    for value in values:\n        if value > 0:\n            total += value\n    return total\n",
 "tests":[([2,4,0,-1],6),([-6,-3],0),([7,7,-4],14),([0],0),([1,-2,3],4)]},
"even_count":{
 "original":"def count_even(values):\n    count = 0\n    for value in values:\n        if value % 2 == 1:\n            count += 1\n    return count\n",
 "correct":"def count_even(values):\n    count = 0\n    for value in values:\n        if value % 2 == 0:\n            count += 1\n    return count\n",
 "tests":[([2,4,6],3),([1,3],0),([0,-2,-3],2),([-4,7,8],2),([],0)]}}
ARMS={"original","supplemented"}
CASES={f"{t}:{arm}" for t in CODE for arm in ARMS}
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def check(doc):
 errors=[];rows=[]
 cells=doc.get("cells",[])
 ids=[x.get("case_id") for x in cells]
 if len(ids)!=4 or set(ids)!=CASES or len(set(ids))!=4:errors.append("case identity/duplicate")
 if doc.get("server_ready") is not True or doc.get("server_stopped") is not True:
  errors.append("real model server lifecycle incomplete")
 if doc.get("model_sha256")!="6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653":
  errors.append("model identity drift")
 if doc.get("git_donor_blob")!="b3fcd0b25aa65543b8edea5f71094706f0d5731f":
  errors.append("checkout donor drift")
 if doc.get("bridge_git_blob")!="c53a271d4e7b87a755676f9260042456ca395836":
  errors.append("tokenizer/proxy donor drift")
 wire=doc.get("wire",[])
 ledger={}
 for x in wire:
  ledger.setdefault(x.get("case_id"),[]).append(x)
 if set(ledger)!=CASES or len(wire)!=4:errors.append("model-call ledger incomplete")
 for x in cells:
  task=x.get("task");arm=x.get("treatment");k=x.get("case_id")
  fault=[]
  if task not in CODE or arm not in ARMS or k!=f"{task}:{arm}":
   fault.append("invalid case binding");rows.append({"case":k,"task_accepted":False,"errors":fault});continue
  t=CODE[task]
  if x.get("task_source_sha256")!=sha(t["original"]):
   fault.append("original source drift")
  if x.get("preflight_verdict")!="MATCH":fault.append("unqualified Git starting state")
  if type(x.get("native_process_exit")) is not int:
   fault.append("native exit unobserved")
  if x.get("original_user_prompt_sha256")!=sha(x.get("prompt","")):
   fault.append("user prompt hash drift")
  if arm=="original" and "Verified failing examples from the unmodified source:" in x.get("prompt",""):
   fault.append("supplement leaked into baseline")
  if arm=="supplemented" and "Verified failing examples from the unmodified source:" not in x.get("prompt",""):
   fault.append("supplement absent")
  if t["original"] not in x.get("prompt",""):
   fault.append("source omitted from model context")
  if x.get("model_wire_count")!=1 or len(ledger.get(k,[]))!=1:
   fault.append("model request not observed exactly once")
  w=(ledger.get(k) or [{}])[0]
  if w.get("message_preserved") is not True or w.get("original_budget")!=1:
   fault.append("native request identity/budget drift")
  if type(w.get("effective_budget")) is not int or not 16<=w.get("effective_budget",0)<=64:
   fault.append("unsafe/unknown generation budget")
  if type(w.get("native_prompt_count")) is not int or w.get("native_prompt_count",0)<1:
   fault.append("native tokenizer observation missing")
  if type(w.get("inference_wall_seconds")) not in (int,float) or w.get("inference_wall_seconds",0)<=0:
   fault.append("inference wall missing")
  if not w.get("finish_reasons") or any(y not in ("stop","length") for y in w.get("finish_reasons",[])):
   fault.append("real finish reason unavailable")
  if x.get("model_response")!=x.get("native_stdout","").strip():
   fault.append("actor output mismatch")
  answer=x.get("model_response")
  actual_format=(isinstance(answer,str) and bool(re.fullmatch(r"total\s*[+\-]=\s*value" if task=="positive_sum" else r"if\s+value\s*%\s*2\s*==\s*[01]:",answer)))
  if x.get("format_valid") is not actual_format:
   fault.append("parser claim invalid")
  if x.get("final_source_sha256")!=sha(x.get("final_source","")):
   fault.append("output source hash mismatch")
  changed=x.get("final_source")!=t["original"]
  if x.get("mutation_applied") is not changed:
   fault.append("effect claim differs from actual bytes")
  if x.get("workspace_status")!=("M src/ledger.py" if changed else ""):
   fault.append("whole-workspace mutation scope wrong")
  if x.get("final_source") not in (t["original"],t["correct"]):
   # An explicit candidate can be wrong while remaining syntactically valid;
   # preserve as failed task rather than falsifying the observation contract.
   pass
  correct=x.get("final_source")==t["correct"]
  semantic=False
  if correct:
   try:
    ns={}
    exec(compile(x["final_source"],"<public-synthetic-candidate>","exec"),{"__builtins__":{}},ns)
    name="sum_positive" if task=="positive_sum" else "count_even"
    semantic=all(ns[name](values)==expected for values,expected in t["tests"])
   except Exception:semantic=False
  finish=w.get("finish_reasons",[])
  accepted=(not fault and correct and semantic and x.get("native_process_exit")==0
            and x.get("format_valid") is True and "stop" in finish and "length" not in finish)
  rows.append({"case":k,"task":task,"treatment":arm,"source_correct":correct,
               "independent_semantic_pass":semantic,"task_accepted":accepted,
               "reason":"ACCEPTED" if accepted else ("OBSERVATION_INVALID" if fault else "TASK_NOT_ACCEPTED"),
               "inference_wall_seconds":w.get("inference_wall_seconds"),
               "pi_wall_seconds":x.get("pi_wall_seconds"),"errors":fault})
 if any(row["errors"] for row in rows):errors.append("case source/observation invalid")
 return {"evidence_complete":not errors,"errors":errors,"rows":rows,
         "accepted":sum(x["task_accepted"] for x in rows),
         "original_accepted":sum(x["task_accepted"] for x in rows if x.get("treatment")=="original"),
         "supplemented_accepted":sum(x["task_accepted"] for x in rows if x.get("treatment")=="supplemented"),
         "attempted_real_model_calls":len(wire),
         "scope":"Actual native Pi+model proposal, disposable Git patch, independent functional/task acceptance; no general actor or production authorization"}
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--receipt",type=Path,required=True);ap.add_argument("--out",type=Path,required=True)
 a=ap.parse_args()
 raw=a.receipt.read_bytes();doc=json.loads(raw)
 answer=check(doc)
 mutations=[]
 if answer["evidence_complete"]:
  for name in ("model_identity","wrong_task","wrong_source","false_completion",
               "missing_wire","double_wire","wrong_effect_scope","pretend_original","wrong_model_budget"):
   d=copy.deepcopy(doc)
   row=d["cells"][0]
   if name=="model_identity":d["model_sha256"]="0"*64
   elif name=="wrong_task":row["task"]="unknown"
   elif name=="wrong_source":row["task_source_sha256"]="0"*64
   elif name=="false_completion":row["mutation_applied"]=not row["mutation_applied"]
   elif name=="missing_wire":d["wire"].pop(0)
   elif name=="double_wire":d["wire"].append(copy.deepcopy(d["wire"][0]))
   elif name=="wrong_effect_scope":row["workspace_status"]=" M docs/UNRELATED.md"
   elif name=="pretend_original":row["original_user_prompt_sha256"]="0"*64
   else:d["wire"][0]["effective_budget"]=999
   mutations.append({"mutation":name,"rejected":not check(d)["evidence_complete"]})
  if not all(x["rejected"] for x in mutations):
   answer["evidence_complete"]=False;answer["errors"].append("mutation negative missed")
 answer["mutations"]=mutations
 answer["receipt_sha256"]=hashlib.sha256(raw).hexdigest()
 answer["reviewer_sha256"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
 a.out.write_text(json.dumps(answer,indent=2)+"\n")
 print("R6_INDEPENDENT_VERDICT="+json.dumps({k:v for k,v in answer.items() if k!="rows"},sort_keys=True))
 raise SystemExit(0 if answer["evidence_complete"] else 1)
if __name__=="__main__":main()
