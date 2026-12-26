#!/usr/bin/env python3
"""Independent source/semantic acceptance of R6B normalized real-model replies."""
import argparse,copy,hashlib,json,re
from pathlib import Path
SOURCE={
 "positive_sum":"def sum_positive(values):\n    total = 0\n    for value in values:\n        if value > 0:\n            total -= value\n    return total\n",
 "even_count":"def count_even(values):\n    count = 0\n    for value in values:\n        if value % 2 == 1:\n            count += 1\n    return count\n"}
CORRECT={
 "positive_sum":SOURCE["positive_sum"].replace("total -= value","total += value"),
 "even_count":SOURCE["even_count"].replace("if value % 2 == 1:","if value % 2 == 0:")}
GRAMMAR={
 "positive_sum":re.compile(r"total\s*[+\-]=\s*value\Z"),
 "even_count":re.compile(r"if\s+value\s*%\s*2\s*==\s*[01]:\Z")}
CASES={f"{x}:{y}" for x in SOURCE for y in ("original","supplemented")}
def sha(text):return hashlib.sha256(text.encode()).hexdigest()
def judge(doc):
 errors=[];rows=doc.get("rows",[])
 if doc.get("source_run")!=47627766789 or doc.get("source_model_calls")!=4 or doc.get("source_original_accepted")!=0:
  errors.append("original source history rewritten")
 if doc.get("source_archive_sha256")!="04143f99cb1f10140f66923890c0a97ef20ff90894196a99c5032af968a4110d":
  errors.append("source archive drift")
 if not isinstance(doc.get("normalizer_source_sha256"),str) or len(doc["normalizer_source_sha256"])!=64:
  errors.append("missing normalizer source binding")
 keys=[x.get("case_id") for x in rows]
 if len(keys)!=4 or set(keys)!=CASES or len(set(keys))!=4:
  errors.append("case count/binding drift")
 verdicts=[]
 for cell in rows:
  fault=[];task=cell.get("task");key=cell.get("case_id")
  arm=cell.get("treatment")
  if task not in SOURCE or arm not in ("original","supplemented") or key!=task+":"+arm:
   verdicts.append({"case":key,"task_accepted":False,"errors":["invalid task/case"]})
   errors.append("unknown task/case");continue
  orig=SOURCE[task];final=cell.get("final_source")
  if cell.get("original_R6_accepted") is not False:
   fault.append("original R6 negative outcome changed")
  if cell.get("original_source_sha256")!=sha(orig):
   fault.append("original source mismatch")
  if not cell.get("real_git_before_clean"):
   fault.append("checkout not clean")
  if not isinstance(cell.get("real_git_commit"),str) or not re.fullmatch(r"[a-f0-9]{40}",cell["real_git_commit"]):
   fault.append("unbound original Git commit")
  if not isinstance(cell.get("real_git_tree"),str) or not re.fullmatch(r"[a-f0-9]{40}",cell["real_git_tree"]):
   fault.append("unbound original Git tree")
  answer=cell.get("original_model_output")
  if not isinstance(answer,str) or cell.get("original_model_output_sha256")!=sha(answer):
   fault.append("original native Pi output unbound")
  if not isinstance(final,str) or cell.get("final_source_sha256")!=sha(final):
   fault.append("effect output hash mismatch")
  status=cell.get("normalizer_status")
  if status not in ("CANDIDATE","HOLD"):
   fault.append("invalid normalizer state")
  if status=="HOLD":
   if final!=orig or cell.get("real_git_status")!="":
    fault.append("hold mutated original source")
   if cell.get("candidate_line") is not None or cell.get("normalized_source_sha256") is not None:
    fault.append("hold claimed candidate")
  else:
   if not isinstance(final,str) or final==orig or cell.get("real_git_status")!="M src/ledger.py":
    fault.append("candidate effect missing or extra workspace edits")
   if cell.get("normalized_source_sha256")!=sha(final):
    fault.append("normalization source mutation")
   line=cell.get("candidate_line")
   if not isinstance(line,str) or not GRAMMAR[task].fullmatch(line):
    fault.append("candidate outside permitted source grammar")
   elif line not in answer:
    fault.append("candidate not from model output")
   if isinstance(final,str):
    before_lines=orig.splitlines()
    after_lines=final.splitlines()
    if len(before_lines)!=len(after_lines) or len([i for i,(a,b) in enumerate(zip(before_lines,after_lines)) if a!=b])!=1:
     fault.append("more than one source line changed")
  semantically_correct=final==CORRECT[task]
  if semantically_correct:
   try:
    ns={}
    exec(compile(final,"<r6b-candidate>","exec"),{"__builtins__":{}},ns)
    if task=="positive_sum":
     tests=[([],0),([-8,-1],0),([2,4,0,-1],6),([7,-4,9],16),([1,-2,3],4)]
     fn=ns["sum_positive"]
    else:
     tests=[([],0),([2,4,6],3),([1,3],0),([0,-2,-3],2),([-4,7,8],2)]
     fn=ns["count_even"]
    semantically_correct=all(fn(vals)==value for vals,value in tests)
   except Exception:semantically_correct=False
  accepted=not fault and status=="CANDIDATE" and semantically_correct
  verdicts.append({"case":key,"task":task,"treatment":arm,"format_recovered":status=="CANDIDATE",
    "semantic_task_accepted_retrospectively":accepted,"errors":fault})
 if any(row["errors"] for row in verdicts):errors.append("invalid replay/source provenance")
 return {"evidence_complete":not errors,"errors":errors,"rows":verdicts,
  "original_r6_accepted":0,"retrospective_accepted":sum(z["semantic_task_accepted_retrospectively"] for z in verdicts),
  "normalized_candidates":sum(z["format_recovered"] for z in verdicts),
  "scope":"Posthoc development-only reprocessing, no new model calls, no retrospective credit to original R6"}
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--receipt",type=Path,required=True)
 ap.add_argument("--out",type=Path,required=True)
 a=ap.parse_args();raw=a.receipt.read_bytes();doc=json.loads(raw)
 verdict=judge(doc);mutations=[]
 if verdict["evidence_complete"]:
  for label in ("duplicate_case","wrong_archive","fake_original_acceptance",
                "bad_original_source","wrong_model_output_hash","unapproved_edit",
                "unbound_git","fake_effect_state","fake_normalizer_hash"):
   d=copy.deepcopy(doc)
   row=d["rows"][0]
   if label=="duplicate_case":d["rows"].append(copy.deepcopy(row))
   elif label=="wrong_archive":d["source_archive_sha256"]="0"*64
   elif label=="fake_original_acceptance":row["original_R6_accepted"]=True
   elif label=="bad_original_source":row["original_source_sha256"]="0"*64
   elif label=="wrong_model_output_hash":row["original_model_output_sha256"]="0"*64
   elif label=="unapproved_edit":row["final_source"]+="\n# extraneous edit\n"
   elif label=="unbound_git":row["real_git_commit"]="UNKNOWN"
   elif label=="fake_effect_state":row["real_git_status"]="M docs/UNRELATED.md"
   else:d["normalizer_source_sha256"]=""
   mutations.append({"case":label,"rejected":not judge(d)["evidence_complete"]})
  if not all(m["rejected"] for m in mutations):
   verdict["evidence_complete"]=False;verdict["errors"].append("mutation control escaped")
 verdict["mutations"]=mutations
 verdict["input_sha256"]=hashlib.sha256(raw).hexdigest()
 verdict["reviewer_sha256"]=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
 a.out.write_text(json.dumps(verdict,indent=2)+"\n")
 print("R6B_INDEPENDENT_VERDICT="+json.dumps({k:v for k,v in verdict.items() if k!="rows"},sort_keys=True))
 raise SystemExit(0 if verdict["evidence_complete"] else 1)
if __name__=="__main__":main()
