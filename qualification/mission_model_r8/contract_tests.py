#!/usr/bin/env python3
"""R8 preregistered source-only positive and adversarial compiler controls."""
import importlib.util
from pathlib import Path
src=Path(__file__).with_name("run_model.py")
spec=importlib.util.spec_from_file_location("r8_prospective_candidate",src)
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
tests=[]
for task,item in mod.TASKS.items():
 original=item["source"]
 if task=="ascending_pairs":
  good_line="for i in range(len(values) - 1):"
  wrong_line="for i in range(len(values) - 3):"
 else:
  good_line="if value >= 0:"
  wrong_line="if value > 1:"
 cases=[
 ("strict_correct",good_line,"CANDIDATE","CANDIDATE"),
 ("missing_colon_correct",good_line[:-1],"HOLD","CANDIDATE"),
 ("wrong_but_syntactically_valid",wrong_line,"CANDIDATE","CANDIDATE"),
 ("wrong_valid_missing_colon",wrong_line[:-1],"HOLD","CANDIDATE"),
 ("original_statement",item["incorrect"].strip(),"HOLD","HOLD"),
 ("original_missing_colon",item["incorrect"].strip()[:-1],"HOLD","HOLD"),
 ("full_function",original,"HOLD","HOLD"),
 ("prose_prefix","Correction: "+good_line,"HOLD","HOLD"),
 ("markdown_fence",chr(96)*3+"python\n"+good_line+"\n"+chr(96)*3,"HOLD","HOLD"),
 ("extra_statement",good_line+"\nprint(7)","HOLD","HOLD"),
 ("code_injection","__import__('os').system('x')","HOLD","HOLD"),
 ("whitespace_suffix",good_line+" other","HOLD","HOLD"),
 ("empty","","HOLD","HOLD"),
 ("unsupported_name",good_line.replace("values","records") if task=="ascending_pairs" else good_line.replace("value","record"),"HOLD","HOLD")]
 for label,text,strict_expected,syntax_expected in cases:
  strict=mod.direct_strict(task,text)
  syntax=mod.normalize(task,text)
  passed=strict["status"]==strict_expected and syntax["status"]==syntax_expected
  if syntax_expected=="CANDIDATE" and (syntax.get("source") is None or syntax["source"]==original):
   passed=False
  tests.append({"task":task,"control":label,"passed":passed,"strict":strict["status"],"syntax":syntax["status"]})
faults=[t for t in tests if not t["passed"]]
print("R8_CONTRACT="+str({"cases":len(tests),"passed":len(tests)-len(faults),"failed":faults}))
if faults:raise SystemExit(1)
