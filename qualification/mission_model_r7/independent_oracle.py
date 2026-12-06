#!/usr/bin/env python3
"""Independent R7 held-out original-task and whole-workspace judge.
Never imports model runner or its normalizer; exact known source and hidden functional tests.
"""
from __future__ import annotations
import argparse,copy,hashlib,json,re,time
from pathlib import Path
EXPECTED={
"median_three":{
 "original":"def median_three(a, b, c):\n    ordered = sorted([a, b, c])\n    return ordered[0]\n",
 "fixed":"def median_three(a, b, c):\n    ordered = sorted([a, b, c])\n    return ordered[1]\n",
 "tests":[(8,3,5),(1,1,2),(-10,1,3),(3,3,3),(0,-5,2),(100,7,90),(1.2,0.1,1.1)]},
"positive_triples":{
 "original":"def positive_triples(values):\n    count = 0\n    for start in range(len(values) - 3):\n        if sum(values[start:start + 3]) > 0:\n            count += 1\n    return count\n",
 "fixed":"def positive_triples(values):\n    count = 0\n    for start in range(len(values) - 2):\n        if sum(values[start:start + 3]) > 0:\n            count += 1\n    return count\n",
 "tests":[[],[1],[1,2],[1,2,3],[0,0,0],[-1,-1,3,2],[1,2,3,4,5],[2,-10,9,10,-10,7],[-2,1,-2,1,-2]]}}
CASES={f"rep{rep}-{task}" for rep in (0,1) for task in EXPECTED}
ORDER=[[0,"median_three"],[0,"positive_triples"],[1,"positive_triples"],[1,"median_three"]]
MODEL_DIGEST="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
GIT_BLOB="b3fcd0b25aa65543b8edea5f71094706f0d5731f"
def sha(raw:bytes):return hashlib.sha256(raw).hexdigest()
def semantic(task,source):
 if source!=EXPECTED[task]["fixed"]:return False
 try:
  namespace={}
  # Execute only a byte-for-byte match to the independently authored known good source,
  # never arbitrary model-generated source.
  exec(compile(source,"<known-good-public-test>", "exec"),
       {"__builtins__":{"sorted":sorted,"len":len,"range":range,"sum":sum}},namespace)
  if task=="median_three":
   fn=namespace["median_three"]
   return all(fn(*args)==sorted(args)[1] for args in EXPECTED[task]["tests"])
  fn=namespace["positive_triples"]
  return all(fn(values)==sum(sum(values[i:i+3])>0 for i in range(max(0,len(values)-2)))
             for values in EXPECTED[task]["tests"])
 except Exception:return False
def analyze(doc):
 errors=[];rows=[]
 if doc.get("schema")!="mission-model-r7/prospective-v1":errors.append("receipt schema drift")
 model=doc.get("model",{})
 if model.get("name")!="qwen3:1.7b" or str(model.get("digest","")).removeprefix("sha256:")!=MODEL_DIGEST:
  errors.append("real exact model identity invalid")
 if doc.get("git_donor_blob")!=GIT_BLOB:errors.append("Git donor drift")
 if doc.get("pi")!="@earendil-works/pi-coding-agent@1.6.0":errors.append("native Pi drift")
 if not doc.get("provider_live") or not doc.get("provider_stopped"):
  errors.append("configured provider observer unavailable")
 if doc.get("order")!=ORDER:errors.append("preregistered order changed")
 if doc.get("errors"):errors.append("producer acquisition errors")
 cells=doc.get("cells",[])
 ids=[r.get("case_id") for r in cells]
 if len(cells)!=4 or set(ids)!=CASES or len(set(ids))!=4:errors.append("task cases missing/duplicated")
 wire=doc.get("wire",[])
 if len(wire)!=4 or doc.get("attempted_real_model_calls")!=4:
  errors.append("actual inference budget/ledger inconsistent")
 bywire={}
 for w in wire:bywire.setdefault(w.get("case_id"),[]).append(w)
 if set(bywire)!=CASES or any(len(x)!=1 for x in bywire.values()):
  errors.append("real provider request missing/duplicated")
 if doc.get("provider_denials"):errors.append("provider denied/misrouted native case")
 for cell in cells:
  faults=[];task=cell.get("task");key=cell.get("case_id")
  if task not in EXPECTED or key!=f"rep{cell.get('rep')}-{task}":
   rows.append({"case":key,"integrity_errors":["bad task identity"],"strict_accepted":False,"normalized_accepted":False})
   errors.append("invalid case identity");continue
  t=EXPECTED[task];original=t["original"]
  if cell.get("source_sha256")!=sha(original.encode()):faults.append("task source changed")
  prompt=cell.get("prompt")
  if not isinstance(prompt,str) or cell.get("prompt_sha256")!=sha(prompt.encode()) or original not in prompt:
   faults.append("original task prompt/source unbound")
  if cell.get("native_exit") is None:faults.append("native process not terminal")
  if not isinstance(cell.get("stdout"),str):faults.append("model answer unavailable")
  if cell.get("provider_observed")!=1:faults.append("provider observation mismatch")
  observed=(bywire.get(key) or [{}])[0]
  if observed.get("model")!="qwen3:1.7b" or observed.get("last_user_sha256")!=sha(prompt.encode()):
   faults.append("actual provider user/source binding drift")
  if observed.get("original_message_identity") is not True:
   faults.append("final effective prompt identity missing")
  if not isinstance(observed.get("request_sha256"),str) or len(observed["request_sha256"])!=64:
   faults.append("real request hash invalid")
  if not isinstance(observed.get("max_completion_tokens"),int) or not 1<=observed["max_completion_tokens"]<=768:
   faults.append("runtime generation budget unknown")
  if not isinstance(observed.get("wall_seconds"),(int,float)) or observed.get("wall_seconds",0)<=0:
   faults.append("model-call cost unavailable")
  if not isinstance(cell.get("wall_seconds"),(int,float)) or cell.get("wall_seconds",0)<=0:
   faults.append("native actor wall unavailable")
  if cell.get("native_exit")!=0:faults.append("native process exit unsuccessful")
  modes=cell.get("treatments")
  if not isinstance(modes,list) or len(modes)!=2 or [x.get("mode") for x in modes]!=["strict","normalized"]:
   faults.append("treatments missing/incorrect order");modes=[]
  verdict={"case":key,"task":task,"source_fidelity":not faults,
           "strict_accepted":False,"normalized_accepted":False,
           "model_wall_seconds":observed.get("wall_seconds"),
           "pi_wall_seconds":cell.get("wall_seconds"),
           "integrity_errors":faults}
  for arm in modes:
   name=arm.get("mode");final=arm.get("final_source")
   if arm.get("input_source_sha256")!=sha(original.encode()):
    faults.append(name+":input checksum drift")
   if arm.get("preflight")!="MATCH":faults.append(name+":Git preflight HOLD")
   if not re.fullmatch(r"[a-f0-9]{40}",str(arm.get("commit",""))):
    faults.append(name+":Git commit identity unbound")
   if not re.fullmatch(r"[a-f0-9]{40}",str(arm.get("tree",""))):
    faults.append(name+":Git tree identity unbound")
   if not isinstance(final,str) or arm.get("final_sha256")!=sha(final.encode()):
    faults.append(name+":Git result digest drift")
    continue
   changed=final!=original
   if arm.get("effect_attempted") is not (arm.get("status")=="CANDIDATE"):
    faults.append(name+":effect status disagreement")
   if changed is not (arm.get("status")=="CANDIDATE"):
    faults.append(name+":candidate result mutation mismatch")
   if arm.get("workspace_status")!=("M src/repair.py" if changed else ""):
    faults.append(name+":unexpected workspace side effects")
   if arm.get("status")=="CANDIDATE":
    source_lines=original.splitlines()
    result_lines=final.splitlines()
    if len(source_lines)!=len(result_lines) or sum(a!=b for a,b in zip(source_lines,result_lines))!=1:
     faults.append(name+":not exactly one original source line")
    declared=arm.get("candidate_line")
    if not isinstance(declared,str) or declared not in cell["stdout"]:
     faults.append(name+":candidate line not in native output")
    if name=="strict" and ("\n" in cell["stdout"].strip() or chr(96) in cell["stdout"]):
     faults.append(name+":invalid strict-format acceptance")
   elif arm.get("status")!="HOLD":
    faults.append(name+":invalid candidate state")
   accepted=(not faults and arm.get("status")=="CANDIDATE" and semantic(task,final)
              and "stop" in observed.get("finish_reasons",[])
              and "length" not in observed.get("finish_reasons",[]))
   verdict[name+"_accepted"]=accepted
   verdict[name+"_status"]=arm.get("status")
  verdict["integrity_errors"]=faults
  rows.append(verdict)
 if any(row["integrity_errors"] for row in rows):errors.append("case observation/authority/effect integrity")
 return {"evidence_complete":not errors,"integrity_errors":errors,"rows":rows,
         "strict_accepted":sum(x.get("strict_accepted",False) for x in rows),
         "normalized_accepted":sum(x.get("normalized_accepted",False) for x in rows),
         "calls":len(wire),"model_cost_seconds_sum":sum(x.get("wall_seconds",0) for x in wire),
         "pi_cost_seconds_sum":sum(x.get("wall_seconds",0) for x in cells),
         "model_output_tokens":"UNKNOWN","scope":"heldout prospective actual native Pi+Qwen3 1.7B, original code verifier, two parser treatments; public synthetic only"}
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--receipt",type=Path,required=True)
 ap.add_argument("--out",type=Path,required=True)
 a=ap.parse_args();raw=a.receipt.read_bytes();doc=json.loads(raw)
 result=analyze(doc)
 mutants=[]
 if result["evidence_complete"]:
  for label in ("wrong_model","wrong_source","false_strict","wrong_normalized_effect",
                "duplicate_model_call","missing_case","extra_workspace_effect",
                "unbound_git","fake_prompt","false_cost","missing_finish"):
   corrupted=copy.deepcopy(doc)
   row=corrupted["cells"][0]
   if label=="wrong_model":corrupted["model"]["digest"]="0"*64
   elif label=="wrong_source":row["source_sha256"]="0"*64
   elif label=="false_strict":row["treatments"][0]["status"]="CANDIDATE"
   elif label=="wrong_normalized_effect":row["treatments"][1]["final_source"]="def unrelated(): pass\n"
   elif label=="duplicate_model_call":corrupted["wire"].append(copy.deepcopy(corrupted["wire"][0]))
   elif label=="missing_case":corrupted["cells"].pop()
   elif label=="extra_workspace_effect":row["treatments"][1]["workspace_status"]="M docs/UNRELATED.md"
   elif label=="unbound_git":row["treatments"][0]["tree"]="UNKNOWN"
   elif label=="fake_prompt":row["prompt_sha256"]="0"*64
   elif label=="false_cost":corrupted["wire"][0]["wall_seconds"]=-1
   else:corrupted["wire"][0]["case_id"]="different-case"
   mutants.append({"mutation":label,"rejected":not analyze(corrupted)["evidence_complete"]})
  if not all(x["rejected"] for x in mutants):
   result["evidence_complete"]=False;result["integrity_errors"].append("corrupted witness escaped independent judge")
 result["mutants"]=mutants
 result["receipt_sha256"]=sha(raw)
 result["reviewer_sha256"]=sha(Path(__file__).read_bytes())
 a.out.write_text(json.dumps(result,indent=2)+"\n")
 print("R7_INDEPENDENT_VERDICT="+json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True),flush=True)
 raise SystemExit(0 if result["evidence_complete"] else 1)
if __name__=="__main__":main()
