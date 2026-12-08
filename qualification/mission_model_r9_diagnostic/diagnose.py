#!/usr/bin/env python3
"""Read only frozen actual R8 native Pi/Qwen3 output. No inference and no edits."""
import argparse,hashlib,json,tarfile
from pathlib import Path
ARCHIVE_SHA="d133af098b886bf30c95874bd596f0573bfc6852535f6c5745ef4d28650b4fec"
TASKS={"ascending_pairs","nonnegative_count"}
def sha(raw):return hashlib.sha256(raw).hexdigest()
def load(path):
 raw=path.read_bytes()
 if sha(raw)!=ARCHIVE_SHA:raise ValueError("R8 original archive identity drift")
 with tarfile.open(fileobj=__import__("io").BytesIO(raw),mode="r:gz") as t:
  members=t.getmembers()
  if {m.name for m in members}!={"observations.json","independent-verdict.json"} or any(not m.isfile() or m.size>250000 for m in members):
   raise ValueError("R8 original members invalid")
  obs=json.load(t.extractfile("observations.json"))
  verdict=json.load(t.extractfile("independent-verdict.json"))
 return obs,verdict
def shape(output):
 stripped=output.strip()
 if not stripped:return "EMPTY"
 if chr(96)*3 in stripped:return "FENCED_OR_MARKDOWN"
 if "\n" in stripped:return "MULTILINE"
 return "ONE_LINE"
def main():
 p=argparse.ArgumentParser()
 p.add_argument("--archive",required=True,type=Path)
 p.add_argument("--out",required=True,type=Path)
 a=p.parse_args()
 obs,verdict=load(a.archive)
 if obs.get("schema")!="mission-model-r8/prospective-v1":raise ValueError("wrong original schema")
 if obs.get("attempted_real_model_calls")!=4 or len(obs.get("cells",[]))!=4 or len(obs.get("wire",[]))!=4:
  raise ValueError("actual native model call/attempt ledger mismatch")
 if verdict.get("evidence_complete") is not True or verdict.get("strict_accepted")!=1 or verdict.get("normalized_accepted")!=1:
  raise ValueError("original independent acceptance history drift")
 cases=set()
 rows=[]
 wires={w.get("case_id"):w for w in obs["wire"]}
 if len(wires)!=4:raise ValueError("duplicate or missing wire event")
 for cell in obs["cells"]:
  key=cell.get("case_id")
  if key in cases or cell.get("task") not in TASKS or key not in {f"rep{i}-{cell['task']}" for i in (0,1)}:
   raise ValueError("incorrect case identity")
  cases.add(key)
  stdout=cell.get("stdout")
  if not isinstance(stdout,str):raise ValueError("no original response text")
  treatments=cell.get("treatments")
  if not isinstance(treatments,list) or [a.get("mode") for a in treatments]!=["strict","normalized"]:
   raise ValueError("original treatment identity drift")
  wire=wires.get(key)
  if not wire or wire.get("model")!="qwen3:1.7b":raise ValueError("unmatched exact model event")
  state={
   "case_id":key,"task":cell["task"],"rep":cell["rep"],
   "original_output":stdout,"output_sha256":sha(stdout.encode()),
   "output_character_count":len(stdout),"shape":shape(stdout),
   "trailing_colon":stdout.strip().endswith(":"),
   "native_exit":cell.get("native_exit"),
   "provider_observed":cell.get("provider_observed"),
   "model_request_sha256":wire.get("request_sha256"),
   "model_finish_reasons":wire.get("finish_reasons"),
   "model_call_wall_seconds":wire.get("wall_seconds"),
   "actor_wall_seconds":cell.get("wall_seconds"),
   "strict_status":treatments[0].get("status"),
   "strict_reason":treatments[0].get("reason"),
   "normalized_status":treatments[1].get("status"),
   "normalized_reason":treatments[1].get("reason"),
   "strict_original_accepted":next(x["strict_accepted"] for x in verdict["rows"] if x.get("case")==key),
   "normalized_original_accepted":next(x["normalized_accepted"] for x in verdict["rows"] if x.get("case")==key)}
  rows.append(state)
 if cases!={f"rep{i}-{task}" for i in (0,1) for task in TASKS}:
  raise ValueError("R8 task/case omissions")
 out={"schema":"r9-frozen-r8-failure-taxonomy/v1","original_run":47981242569,
   "original_source_sha":"4b5d62a1709b8cad2e2b0959e3b8e67891da1101",
   "original_gzip_sha256":ARCHIVE_SHA,"native_model_calls_original":4,"new_model_calls":0,
   "original_strict_accepted":1,"original_normalized_accepted":1,
   "source_task_accepted_cases":sorted(x["case_id"] for x in rows if x["strict_original_accepted"]),
   "rows":rows,
   "disposition":"OBSERVATION_ONLY: categorical source/format/finish classification, no model behavior rewrite or task credit."}
 a.out.parent.mkdir(parents=True,exist_ok=True)
 a.out.write_text(json.dumps(out,sort_keys=True,indent=2,ensure_ascii=False)+"\n")
 print("R9_FAILURE_DIAGNOSIS="+json.dumps({"rows":len(rows),"new_model_calls":0,
  "original_accepted":1,"output_classes":{s:sum(r["shape"]==s for r in rows) for s in ("EMPTY","FENCED_OR_MARKDOWN","MULTILINE","ONE_LINE")},
  "details":[{"case":r["case_id"],"shape":r["shape"],"len":r["output_character_count"],"strict":r["strict_reason"],"normalized":r["normalized_reason"],"finish":r["model_finish_reasons"]} for r in rows]},sort_keys=True))
if __name__=="__main__":main()
