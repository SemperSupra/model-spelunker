#!/usr/bin/env python3
"""Prospectively frozen model output strict-vs-normalized source-only controls."""
import importlib.util
from pathlib import Path
src=Path(__file__).with_name("run_model.py")
spec=importlib.util.spec_from_file_location("r14_model_producer",src)
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

assert set(mod.TASKS)=={"between","suffix"}
assert len(mod.ORDER)==4
assert [x[1] for x in mod.ORDER]==["between","suffix","suffix","between"]
assert mod.MODEL=="qwen3:1.7b"
assert mod.MODEL_DIGEST=="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
rows=[]
for task,item in mod.TASKS.items():
 good=("return 2 <= value <= 7" if task=="between" else "return text.endswith(suffix)")
 wrong=("return 2 <= value < 7" if task=="between" else "return text.startswith(suffix)")
 full=item["source"].replace(item["incorrect"],"    "+good,1)
 fenced=chr(96)*3+"python\n"+good+"\n"+chr(96)*3
 mutated=full.replace("return 'nonnegative'","return 'altered'")
 for label,reply,strict,norm in (
  ("exact_valid",good,"CANDIDATE","CANDIDATE"),
  ("wrong_semantics_but_syntax_valid",wrong,"CANDIDATE","CANDIDATE"),
  ("one_line_markdown_fence",fenced,"HOLD","CANDIDATE"),
  ("exact_full_function_edit",full,"HOLD","CANDIDATE"),
  ("extraneous_unrelated_function_change",mutated,"HOLD","HOLD"),
  ("missing_effect",item["incorrect"].strip(),"HOLD","HOLD"),
  ("prose_instead_of_one_line","The fix is "+good,"HOLD","HOLD"),
  ("unsafe_exec","return __import__('os').system('x')","HOLD","HOLD"),
  ("extra_statement",good+"\nprint('BAD')","HOLD","HOLD"),
  ("empty_reply","","HOLD","HOLD"),
  ("wrong_target","return other > 3","HOLD","HOLD"),
 ):
  a=mod.direct_strict(task,reply)
  b=mod.normalize(task,reply)
  passed=a["status"]==strict and b["status"]==norm
  if norm=="CANDIDATE":
   passed=passed and b["source"]!=item["source"] and b["source"].count("\n")==item["source"].count("\n")
  rows.append({"task":task,"control":label,"passed":bool(passed),
               "strict":a["status"],"normalized":b["status"]})
failures=[r for r in rows if not r["passed"]]
print("R14_A_SOURCE_CONTRACT="+str({"total":len(rows),"passed":len(rows)-len(failures),"failed":failures}))
if failures:raise SystemExit(1)
