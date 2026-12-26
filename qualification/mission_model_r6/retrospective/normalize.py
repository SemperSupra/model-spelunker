#!/usr/bin/env python3
"""R6B strict additive normalization of native model text; no model calls."""
import ast, hashlib, re
GRAMMAR={
 "positive_sum":re.compile(r"total\s*[+\-]=\s*value\Z"),
 "even_count":re.compile(r"if\s+value\s*%\s*2\s*==\s*[01]:\Z")}
def sha(raw):return hashlib.sha256(raw.encode()).hexdigest()
def fail(reason):
 return {"status":"HOLD","reason":reason,"candidate_line":None,"changed_source":None,"mode":None}
def normalize(task,original,old,raw):
 if task not in GRAMMAR or not all(isinstance(x,str) for x in (original,old,raw)):
  return fail("INVALID_INPUT")
 source_lines=original.splitlines()
 if source_lines.count(old)!=1 or len(source_lines)>30 or len(original)>2000:
  return fail("SOURCE_SCOPE")
 if not raw or len(raw)>6000 or "\0" in raw:
  return fail("OUTPUT_BOUNDS")
 text=raw.strip()
 if not text:
  return fail("OUTPUT_EMPTY")
 fenced=False
 fence=chr(96)*3
 if text.startswith(fence):
  m=re.fullmatch(r"\x60{3}(?:python|py)?\s*\n(.*?)\n\x60{3}",text,flags=re.DOTALL)
  if not m:
   return fail("MALFORMED_OR_EXTRA_FENCE")
  text=m.group(1)
  fenced=True
 elif fence in text:
  return fail("STRAY_CODE_FENCE")
 if not text or "\r" in text:
  return fail("INVALID_LINE_ENDINGS")
 lines=text.splitlines()
 old_index=source_lines.index(old)
 if len(lines)==1:
  line=lines[0].strip()
  mode="single_line"
  if not GRAMMAR[task].fullmatch(line):
   return fail("UNBOUNDED_REPLACEMENT_LINE")
 else:
  if len(lines)!=len(source_lines):
   return fail("FULL_FUNCTION_SHAPE")
  differences=[i for i,(before,after) in enumerate(zip(source_lines,lines)) if before!=after]
  if differences!=[old_index]:
   return fail("MULTI_EDIT_OR_UNCHANGED")
  # The original statement indentation is required byte-for-byte, and
  # all remaining source lines must already be identical.
  new_original_line=lines[old_index]
  whitespace=old[:len(old)-len(old.lstrip(" "))]
  if not new_original_line.startswith(whitespace):
   return fail("INDENTATION_DRIFT")
  line=new_original_line[len(whitespace):]
  if line!=line.strip() or not GRAMMAR[task].fullmatch(line):
   return fail("UNBOUNDED_FULL_FUNCTION_EDIT")
  mode="fenced_exact_function" if fenced else "exact_function"
 new=source_lines.copy()
 indent=old[:len(old)-len(old.lstrip(" "))]
 new[old_index]=indent+line
 changed="\n".join(new)+("\n" if original.endswith("\n") else "")
 if changed==original:
  return fail("NO_CHANGE")
 try:
  before=ast.parse(original)
  after=ast.parse(changed)
 except (SyntaxError,ValueError):
  return fail("INVALID_PYTHON")
 if len(before.body)!=1 or len(after.body)!=1 or not isinstance(after.body[0],ast.FunctionDef):
  return fail("FUNCTION_SCOPE")
 return {"status":"CANDIDATE","reason":"EXACT_ONE_LINE","candidate_line":line,
         "changed_source":changed,"changed_sha256":sha(changed),"mode":mode}
