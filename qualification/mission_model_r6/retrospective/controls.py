#!/usr/bin/env python3
"""Authored positive/negative R6B syntax and scope controls, offline."""
import importlib.util
from pathlib import Path
src=Path(__file__).with_name("normalize.py")
spec=importlib.util.spec_from_file_location("r6_normalizer",src)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
source="def sum_positive(values):\n    total = 0\n    for value in values:\n        if value > 0:\n            total -= value\n    return total\n"
old="            total -= value"
good=source.replace("total -= value","total += value")
fence=chr(96)*3
tests=[
("one_line_good","total += value","CANDIDATE"),
("full_exact_good",good,"CANDIDATE"),
("fenced_full_good",fence+"python\n"+good.rstrip("\n")+"\n"+fence,"CANDIDATE"),
("single_old_unchanged","total -= value","HOLD"),
("full_original_unchanged",source,"HOLD"),
("two_modified_lines",good.replace("total = 0","total = 1"),"HOLD"),
("extra_source_comment",good+"# unrelated\n","HOLD"),
("extra_prose",good+"This fixes the bug","HOLD"),
("missing_fence_close",fence+"python\n"+good,"HOLD"),
("bad_indentation",good.replace("            total += value","        total += value"),"HOLD"),
("dangerous_line","__import__('os').system('echo hello')","HOLD"),
("two_fences",fence+"python\n"+good.rstrip("\n")+"\n"+fence+"\n"+fence,"HOLD"),
("empty","","HOLD"),
("unbounded_quotes","'total += value'","HOLD"),
("new_python_statement","return 999","HOLD"),
("unrelated_model_context","The answer is: total += value","HOLD")]
failed=[]
for name,answer,expect in tests:
 result=module.normalize("positive_sum",source,old,answer)
 if result["status"]!=expect:failed.append((name,result["status"],expect))
 if expect=="CANDIDATE" and result["changed_source"]!=good:
  failed.append((name,"not exact expected source",""))
print("R6B_NORMALIZER_CONTROLS="+str({"cases":len(tests),"failed":failed}))
if failed:raise SystemExit(1)
