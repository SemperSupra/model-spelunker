#!/usr/bin/env python3
"""Independent R9 diagnostic reviewer. Does not import candidate producer."""
import argparse,copy,hashlib,io,json,tarfile
from pathlib import Path
DIGEST="d133af098b886bf30c95874bd596f0573bfc6852535f6c5745ef4d28650b4fec"
SOURCE={
 "ascending_pairs":"def ascending_pairs(values):\n    count = 0\n    for i in range(len(values) - 2):\n        if values[i + 1] > values[i]:\n            count += 1\n    return count\n",
 "nonnegative_count":"def nonnegative_count(values):\n    count = 0\n    for value in values:\n        if value > 0:\n            count += 1\n    return count\n"}
IDS={f"rep{i}-{t}" for i in (0,1) for t in SOURCE}
def hash_bytes(raw):return hashlib.sha256(raw).hexdigest()
def load(path):
 data=path.read_bytes()
 if hash_bytes(data)!=DIGEST:raise ValueError("unapproved archive")
 with tarfile.open(fileobj=io.BytesIO(data),mode="r:gz") as t:
  members=t.getmembers()
  if {m.name for m in members}!={"observations.json","independent-verdict.json"} or any(not m.isfile() or m.size>250000 for m in members):
   raise ValueError("unapproved archive members")
  return json.load(t.extractfile("observations.json")),json.load(t.extractfile("independent-verdict.json"))
def shape(raw):
 v=raw.strip()
 if not v:return "EMPTY"
 if chr(96)*3 in v:return "FENCED_OR_MARKDOWN"
 if "\n" in v:return "MULTILINE"
 return "ONE_LINE"
def judge(report,obs,verdict):
 errors=[]
 if report.get("schema")!="r9-frozen-r8-failure-taxonomy/v1" or report.get("original_gzip_sha256")!=DIGEST:
  errors.append("report source binding")
 if report.get("original_run")!=47981242569 or report.get("original_source_sha")!="4b5d62a1709b8cad2e2b0959e3b8e67891da1101":
  errors.append("reported original execution identity")
 if report.get("new_model_calls")!=0 or report.get("native_model_calls_original")!=4:
  errors.append("model-call ledger drift")
 if report.get("original_strict_accepted")!=1 or report.get("original_normalized_accepted")!=1:
  errors.append("historical accepted-work fabrication")
 if obs.get("attempted_real_model_calls")!=4 or len(obs.get("cells",[]))!=4 or len(obs.get("wire",[]))!=4:
  errors.append("native source missing cases")
 if verdict.get("evidence_complete") is not True or verdict.get("strict_accepted")!=1 or verdict.get("normalized_accepted")!=1:
  errors.append("original independent verdict failure")
 cells={c.get("case_id"):c for c in obs.get("cells",[])}
 wire={w.get("case_id"):w for w in obs.get("wire",[])}
 decisions={x.get("case"):x for x in verdict.get("rows",[])}
 rows={x.get("case_id"):x for x in report.get("rows",[])}
 if len(rows)!=4 or set(rows)!=IDS or len(report.get("rows",[]))!=4:
  errors.append("report task cardinality")
 if len(cells)!=4 or set(cells)!=IDS or len(wire)!=4 or set(wire)!=IDS or len(decisions)!=4 or set(decisions)!=IDS:
  errors.append("native witness cardinality")
 accepted=[]
 for key in IDS:
  if key not in rows or key not in cells or key not in wire or key not in decisions:continue
  row,cell,w,decision=rows[key],cells[key],wire[key],decisions[key]
  task=cell.get("task")
  if task not in SOURCE or key!=f"rep{cell.get('rep')}-{task}":
   errors.append(key+":task identity");continue
  source=SOURCE[task]
  if cell.get("source_sha256")!=hash_bytes(source.encode()) or source not in cell.get("prompt",""):
   errors.append(key+":task original source")
  if cell.get("prompt_sha256")!=hash_bytes(cell.get("prompt","").encode()):
   errors.append(key+":original task prompt hash")
  answer=cell.get("stdout")
  if not isinstance(answer,str):errors.append(key+":original stdout absent");continue
  controls=cell.get("treatments")
  if not isinstance(controls,list) or len(controls)!=2 or [x.get("mode") for x in controls]!=["strict","normalized"]:
   errors.append(key+":original treatment source")
   continue
  if w.get("model")!="qwen3:1.7b" or w.get("last_user_sha256")!=hash_bytes(cell.get("prompt","").encode()):
   errors.append(key+":actual provider request mismatch")
  expected={"case_id":key,"task":task,"rep":cell.get("rep"),"original_output":answer,
   "output_sha256":hash_bytes(answer.encode()),"output_character_count":len(answer),
   "shape":shape(answer),"trailing_colon":answer.strip().endswith(":"),
   "native_exit":cell.get("native_exit"),"provider_observed":cell.get("provider_observed"),
   "model_request_sha256":w.get("request_sha256"),"model_finish_reasons":w.get("finish_reasons"),
   "model_call_wall_seconds":w.get("wall_seconds"),"actor_wall_seconds":cell.get("wall_seconds"),
   "strict_status":controls[0].get("status"),"strict_reason":controls[0].get("reason"),
   "normalized_status":controls[1].get("status"),"normalized_reason":controls[1].get("reason"),
   "strict_original_accepted":decision.get("strict_accepted"),"normalized_original_accepted":decision.get("normalized_accepted")}
  if row!=expected:errors.append(key+":reported raw event/provenance/acceptance drift")
  if decision.get("strict_accepted"):accepted.append(key)
 if report.get("source_task_accepted_cases")!=sorted(accepted):
  errors.append("accepted task-set drift")
 if report.get("disposition")!="OBSERVATION_ONLY: categorical source/format/finish classification, no model behavior rewrite or task credit.":
  errors.append("false authority claim")
 return errors
def main():
 p=argparse.ArgumentParser()
 p.add_argument("--archive",required=True,type=Path)
 p.add_argument("--report",required=True,type=Path)
 p.add_argument("--out",required=True,type=Path)
 a=p.parse_args()
 obs,verdict=load(a.archive)
 original_bytes=a.report.read_bytes()
 report=json.loads(original_bytes)
 errors=judge(report,obs,verdict)
 mutants=[]
 if not errors:
  for name in ("forged_acceptance","fake_new_calls","duplicate_case","delete_case","fake_source","tamper_output",
               "fake_model_hash","false_shape","wrong_treatment","wrong_cost","wrong_finish","falsify_accepted_set"):
   m=copy.deepcopy(report)
   item=m["rows"][0]
   if name=="forged_acceptance":item["strict_original_accepted"]=not item["strict_original_accepted"]
   elif name=="fake_new_calls":m["new_model_calls"]=1
   elif name=="duplicate_case":m["rows"].append(copy.deepcopy(item))
   elif name=="delete_case":m["rows"].pop()
   elif name=="fake_source":m["original_source_sha"]="0"*40
   elif name=="tamper_output":item["original_output"]+="oops"
   elif name=="fake_model_hash":item["model_request_sha256"]="0"*64
   elif name=="false_shape":item["shape"]="NOT_REAL"
   elif name=="wrong_treatment":item["normalized_status"]="PROMOTED"
   elif name=="wrong_cost":item["model_call_wall_seconds"]=-1
   elif name=="wrong_finish":item["model_finish_reasons"]=["stop","length"]
   else:m["source_task_accepted_cases"]=["rep0-ascending_pairs","rep0-nonnegative_count"]
   if m==report:raise ValueError("negative control is no-op "+name)
   mutants.append({"name":name,"modified":True,"rejected":bool(judge(m,obs,verdict))})
  if not all(x["rejected"] for x in mutants):errors.append("mutated witness escaped")
 result={"schema":"r9-frozen-diagnostic-independent-verdict/v1","evidence_complete":not errors,
   "errors":errors,"source_original_task_attempts":4,"real_model_calls_original":4,
   "original_accepted":1,"new_model_calls":0,"mutations":mutants,
   "raw_report_sha256":hash_bytes(original_bytes),
   "reviewer_sha256":hash_bytes(Path(__file__).read_bytes())}
 a.out.parent.mkdir(parents=True,exist_ok=True)
 a.out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
 print("R9_DIAGNOSTIC_VERDICT="+json.dumps({k:v for k,v in result.items() if k!="mutations"},sort_keys=True))
 raise SystemExit(0 if not errors else 1)
if __name__=="__main__":main()
