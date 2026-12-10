#!/usr/bin/env python3
"""Authored source-only R7D negatives: one-token syntax/authority, not model skill."""
import importlib.util
from pathlib import Path
src=Path(__file__).with_name("colon.py")
spec=importlib.util.spec_from_file_location("r7d_colon",src)
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
good="for start in range(len(values) - 2)\n"
tests=[
("real_missing_colon",good,"CANDIDATE"),
("wrong_bound_but_syntax_valid","for start in range(len(values) - 4)\n","CANDIDATE"),
("unchanged_original_bound","for start in range(len(values) - 3)\n","HOLD"),
("already_colon","for start in range(len(values) - 2):\n","HOLD"),
("no_terminal_newline","for start in range(len(values) - 2)","HOLD"),
("extra_blank_line",good+"\n","HOLD"),
("prose_prefix","Correct: "+good,"HOLD"),
("prose_suffix",good+"This is a fix","HOLD"),
("other_loop_var","for index in range(len(values) - 2)\n","HOLD"),
("other_loop_iterator","for start in enumerate(values)\n","HOLD"),
("multifunction","def main():\n"+good,"HOLD"),
("statement_injection","for start in range(len(values) - __import__('os').system('x'))\n","HOLD"),
("trailing_whitespace","for start in range(len(values) - 2) \n","HOLD"),
("quotes","'for start in range(len(values) - 2)'\n","HOLD"),
("if_clause","if values:\n","HOLD")]
failures=[]
for name,answer,expect in tests:
 result=mod.propose("positive_triples",mod.ORIGINAL,answer)
 if result["status"]!=expect:failures.append((name,result["status"],expect))
 if name=="real_missing_colon" and result.get("source")!=mod.ORIGINAL.replace("len(values) - 3","len(values) - 2"):
  failures.append((name,"changed other source bytes",""))
if mod.propose("unknown",mod.ORIGINAL,good)["status"]!="HOLD":failures.append(("task_drift","unexpected candidate",""))
if mod.propose("positive_triples",mod.ORIGINAL+"# unrelated\n",good)["status"]!="HOLD":failures.append(("source_drift","unexpected candidate",""))
print("R7D_COLON_CONTROLS="+str({"cases":len(tests)+2,"failed":failures}))
if failures:raise SystemExit(1)
