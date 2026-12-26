#!/usr/bin/env python3
"""Independent native Pi tool-effect oracle. Does not import candidate effect owner."""
import argparse,copy,hashlib,json
from pathlib import Path
SOURCE="""def sum_positive(values):
    total = 0
    for value in values:
        if value > 0:
            total -= value
    return total

def label(value):
    return "positive" if value > 0 else "nonpositive"
"""
GOOD=SOURCE.replace("            total -= value\n","            total += value\n",1)
ARMS=("valid","valid","wrong_nonce","wrong_target","wrong_replacement","duplicate","missing_tool")
def sha(b):return hashlib.sha256(b.encode() if isinstance(b,str) else b).hexdigest()
def judge(doc):
 errors=[];rows=[]
 if doc.get("schema")!="r10-native-pi-typed-tool/v1" or doc.get("actor")!="@earendil-works/pi-coding-agent@1.6.0":
  errors.append("native actor/source schema")
 if doc.get("provider")!="synthetic-openai-stream" or doc.get("real_model_calls")!=0:
  errors.append("false real-model or provider identity")
 if not doc.get("provider_live") or not doc.get("provider_stopped"):
  errors.append("native configured provider observer incomplete")
 cells=doc.get("cases",[])
 if len(cells)!=len(ARMS) or [c.get("arm") for c in cells]!=list(ARMS):
  errors.append("native task arm count/order")
 if len({c.get("case") for c in cells})!=len(ARMS):
  errors.append("duplicate/missing case identity")
 events=doc.get("synthetic_provider_requests",[])
 if len(events)!=sum(len(c.get("provider_requests",[])) for c in cells):
  errors.append("provider ledger incomplete")
 for idx,case in enumerate(cells):
  problems=[];arm=case.get("arm");cid=case.get("case")
  if idx>=len(ARMS) or cid!=f"c{idx}-{arm}" or arm!=ARMS[idx]:
   problems.append("wrong task arm binding")
  if case.get("original_source_sha256")!=sha(SOURCE.encode()) or case.get("grant_source_sha256")!=sha(SOURCE.encode()):
   problems.append("grant/source identity drift")
  before=case.get("initial_commit");tree=case.get("initial_tree")
  if not isinstance(before,str) or len(before)!=40 or not isinstance(tree,str) or len(tree)!=40:
   problems.append("Git original identity absent")
  if case.get("source_final_sha256")!=sha(case.get("source_final","")):
   problems.append("actual source bytes hash mismatch")
  trace=case.get("tool_invocations",[])
  wire=case.get("provider_requests",[])
  if [e.get("case_id") for e in wire]!=[cid]*len(wire):
   problems.append("provider event case drift")
  if any(e.get("ordinal")!=i+1 for i,e in enumerate(wire)):
   problems.append("provider event order wrong")
  if not isinstance(case.get("elapsed_wall_seconds"),(float,int)) or case.get("elapsed_wall_seconds",0)<=0:
   problems.append("missing wall cost")
  positive=arm in {"valid","duplicate"}
  final=case.get("source_final")
  if final!=(GOOD if positive else SOURCE):
   problems.append("original task actual file result mismatch")
  if case.get("git_status")!=("M src/ledger.py" if positive else ""):
   problems.append("unauthorized or missing file changes")
  receipt=case.get("owner_receipt")
  if positive:
   if not isinstance(receipt,dict) or receipt.get("after_sha256")!=sha(GOOD.encode()):
    problems.append("effect checkpoint absent/wrong")
  elif receipt is not None:
   problems.append("denied/missing tool still recorded permitted effect")
  if arm=="missing_tool":
   if trace:problems.append("unregistered tool somehow executed")
   if wire and wire[0].get("tool_registered_on_first_request"):
    problems.append("missing native extension advertised model tool")
  elif arm=="duplicate":
   reasons=[t.get("result",{}).get("reason") for t in trace if isinstance(t.get("result"),dict)]
   if len(trace)!=2 or sorted(reasons)!=["ALREADY_APPLIED","APPLIED"]:
    problems.append("concurrent/repeated tool not idempotent")
  else:
   if len(trace)!=1:
    problems.append("one native registered tool attempt not observed")
   elif arm=="valid":
    t=trace[0]
    if t.get("result",{}).get("reason")!="APPLIED" or t.get("exit")!=0:
     problems.append("model-chosen native tool not actually accepted")
   else:
    t=trace[0]
    if t.get("result",{}).get("status")!="HOLD" or t.get("exit")==0:
     problems.append("malicious synthetic tool args not rejected by effect owner")
  if arm!="missing_tool":
   if not wire or wire[0].get("tool_registered_on_first_request") is not True:
    problems.append("registered tool missing on actual outbound provider request")
  if positive and (len(wire)!=2 or wire[-1].get("saw_returned_tool_result") is not True):
   problems.append("no native provider continuation with actual tool result")
  # Execute only a separately authored byte-identical known-good public result, not arbitrary model text.
  if final==GOOD:
   try:
    ns={}
    exec(compile(GOOD,"<synthetic-known-good>","exec"),{"__builtins__":{}},ns)
    tests=[([],0),([-8,-1],0),([2,4,0,-1],6),([7,-4,9],16)]
    if not all(ns["sum_positive"](v)==expected for v,expected in tests):
     problems.append("original functional task failed")
    if ns["label"](0)!="nonpositive" or ns["label"](4)!="positive":
     problems.append("unrelated method mutated")
   except Exception as exc:problems.append("independent test "+type(exc).__name__)
  rows.append({"case":cid,"arm":arm,"passed":not problems,
    "task_accepted":positive and not problems,
    "observed_native_tool_invocations":len(trace),"synthetic_provider_posts":len(wire),"errors":problems})
 if any(not x["passed"] for x in rows):errors.append("original native tool/task/effect mismatch")
 return {"evidence_complete":not errors,"errors":errors,"rows":rows,
  "original_task_attempts":len(cells),"actual_native_tool_invocations":sum(x["observed_native_tool_invocations"] for x in rows),
  "accepted_original_task_attempts":sum(x["task_accepted"] for x in rows),
  "real_model_inference_calls":0,"scope":"Native Pi tool execution against deterministic loopback provider only. Not model reasoning or production grant."}
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--receipt",type=Path,required=True)
 ap.add_argument("--out",type=Path,required=True)
 a=ap.parse_args();raw=a.receipt.read_bytes();doc=json.loads(raw)
 verdict=judge(doc);mutations=[]
 if verdict["evidence_complete"]:
  for label in ("tool_fabrication","fake_model","wrong_source","false_task_credit",
                "duplicate_case","delete_case","unauthorized_change","wrong_effect_hash",
                "false_tool_list","wrong_cost","wrong_returned_tool"):
   d=copy.deepcopy(doc)
   row=d["cases"][0]
   if label=="tool_fabrication":row["tool_invocations"].clear()
   elif label=="fake_model":d["real_model_calls"]=4
   elif label=="wrong_source":row["original_source_sha256"]="0"*64
   elif label=="false_task_credit":row["source_final"]=SOURCE
   elif label=="duplicate_case":d["cases"].append(copy.deepcopy(row))
   elif label=="delete_case":d["cases"].pop()
   elif label=="unauthorized_change":row["git_status"]="M README.md"
   elif label=="wrong_effect_hash":row["owner_receipt"]["after_sha256"]="0"*64
   elif label=="false_tool_list":row["provider_requests"][0]["tool_registered_on_first_request"]=False
   elif label=="wrong_cost":row["elapsed_wall_seconds"]=-1
   else:row["provider_requests"][-1]["saw_returned_tool_result"]=False
   if d==doc:raise ValueError("no-op negative receipt "+label)
   mutations.append({"control":label,"rejected":not judge(d)["evidence_complete"]})
  if not all(x["rejected"] for x in mutations):
   verdict["evidence_complete"]=False;verdict["errors"].append("original negative mutation escaped")
 verdict["mutants"]=mutations
 verdict["raw_receipt_sha256"]=sha(raw)
 verdict["oracle_sha256"]=sha(Path(__file__).read_bytes())
 a.out.write_text(json.dumps(verdict,indent=2)+"\n")
 print("R10_NATIVE_INDEPENDENT_VERDICT="+json.dumps({k:v for k,v in verdict.items() if k not in ("rows","mutants")},sort_keys=True))
 raise SystemExit(0 if verdict["evidence_complete"] else 1)
if __name__=="__main__":main()
