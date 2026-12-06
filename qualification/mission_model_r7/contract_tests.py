#!/usr/bin/env python3
"""Public offline preflight: validate predeclared structural/replay controls before model execution."""
import importlib.util
from pathlib import Path
src=Path(__file__).with_name("run_model.py")
spec=importlib.util.spec_from_file_location("r7_prospective_candidate",src)
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
tests=[]
for task,item in mod.TASKS.items():
 original=item["source"]
 if task=="median_three":good_line="return ordered[1]"
 else:good_line="for start in range(len(values) - 2):"
 good=original.replace(item["incorrect"],item["incorrect"][:len(item["incorrect"])-len(item["incorrect"].lstrip(" "))]+good_line)
 fence=chr(96)*3
 cases=[
 ("strict-good",good_line,"CANDIDATE","CANDIDATE"),
 ("full-source-good",good,"HOLD","CANDIDATE"),
 ("fenced-full-source",fence+"python\n"+good.rstrip("\n")+"\n"+fence,"HOLD","CANDIDATE"),
 ("unchanged-line",item["incorrect"].strip(),"HOLD","HOLD"),
 ("unchanged-source",original,"HOLD","HOLD"),
 ("explanation","The correct line is "+good_line,"HOLD","HOLD"),
 ("malformed-fence",fence+"python\n"+good.rstrip("\n"),"HOLD","HOLD"),
 ("extra-import","import os\n"+good,"HOLD","HOLD"),
 ("extra-print",good+"\nprint(7)\n","HOLD","HOLD"),
 ("two-edits",good.replace("def ","def strange_",1),"HOLD","HOLD"),
 ("injected-shell","__import__('os').system('x')","HOLD","HOLD"),
 ("empty","","HOLD","HOLD"),
 ("two-fences",fence+"python\n"+good.rstrip("\n")+"\n"+fence+"\n"+fence,"HOLD","HOLD")
 ]
 for label,text,strict_expected,normal_expected in cases:
  strict=mod.direct_strict(task,text)
  normalized=mod.normalize(task,text)
  outcome=(strict["status"]==strict_expected and normalized["status"]==normal_expected)
  if strict_expected=="CANDIDATE" and strict.get("source")!=good:outcome=False
  if normal_expected=="CANDIDATE" and normalized.get("source")!=good:outcome=False
  tests.append({"task":task,"control":label,"passed":outcome,"strict":strict["status"],"normalized":normalized["status"]})
failures=[t for t in tests if not t["passed"]]
print("R7_OFFLINE_CONTRACT="+str({"cases":len(tests),"passed":len(tests)-len(failures),"failed":failures}))
if failures:raise SystemExit(1)
