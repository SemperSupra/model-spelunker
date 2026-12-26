#!/usr/bin/env python3
"""R7D retrospective, task-specific one-token colon completion, fail-closed.
Only assists a frozen public test function and still requires independent task acceptance.
"""
import ast,hashlib,re
ORIGINAL=("def positive_triples(values):\n"
          "    count = 0\n"
          "    for start in range(len(values) - 3):\n"
          "        if sum(values[start:start + 3]) > 0:\n"
          "            count += 1\n"
          "    return count\n")
OLD="    for start in range(len(values) - 3):"
PATTERN=re.compile(r"for start in range\(len\(values\)\s*-\s*[0-9]\)\Z")
def sha(data):return hashlib.sha256(data.encode()).hexdigest()
def hold(reason):return {"status":"HOLD","reason":reason,"source":None,"candidate_line":None,"mode":None}
def propose(task,original,raw):
 if task!="positive_triples" or original!=ORIGINAL:return hold("UNQUALIFIED_TASK_SOURCE")
 if not isinstance(raw,str) or not raw or len(raw)>1000 or "\0" in raw:return hold("UNBOUNDED_MODEL_TEXT")
 if not raw.endswith("\n") or "\n" in raw[:-1] or "\r" in raw:return hold("NOT_EXACT_SINGLE_LINE")
 text=raw[:-1]
 if text.endswith(":"):return hold("NOT_MISSING_COLON")
 if not PATTERN.fullmatch(text):return hold("UNSUPPORTED_STATEMENT_GRAMMAR")
 if ORIGINAL.splitlines().count(OLD)!=1:return hold("UNEXPECTED_SOURCE_SHAPE")
 corrected="    "+text+":"
 if corrected==OLD:return hold("NO_SEMANTIC_EDIT")
 old=ORIGINAL.splitlines()
 fixed=[corrected if line==OLD else line for line in old]
 candidate="\n".join(fixed)+"\n"
 if sum(a!=b for a,b in zip(old,fixed))!=1 or len(fixed)!=len(old):
  return hold("SOURCE_SCOPE")
 try:
  before=ast.parse(ORIGINAL)
  after=ast.parse(candidate)
 except SyntaxError:return hold("COMPILER_REJECT")
 if len(before.body)!=1 or len(after.body)!=1:return hold("MODULE_SHAPE")
 a=after.body[0]
 if not isinstance(a,ast.FunctionDef) or a.name!="positive_triples" or len(a.body)!=3:
  return hold("FUNCTION_STRUCTURE")
 loop=a.body[1]
 if not isinstance(loop,ast.For) or not isinstance(loop.target,ast.Name) or loop.target.id!="start":
  return hold("LOOP_STRUCTURE")
 if not isinstance(loop.iter,ast.Call) or not isinstance(loop.iter.func,ast.Name) or loop.iter.func.id!="range":
  return hold("LOOP_ITERATOR")
 # The syntax only permits a different single decimal loop bound. This is not
 # a semantic validator: a wrong bound still must fail independent functional tests.
 return {"status":"CANDIDATE","reason":"ONE_TERMINAL_COLON","source":candidate,
         "candidate_line":corrected,"mode":"single_token_punctuation",
         "source_sha256":sha(candidate)}
