#!/usr/bin/env python3
"""R4 prepared/no-prep transport into the existing native OpenWorker adapter.

This is an experimental prompt adapter, not an authority or network sandbox.
"""
from __future__ import annotations
import json,os,subprocess,sys
from pathlib import Path
from core import COHORT,Hold,prepare_message
ALLOW={"PATH","HOME","LANG","LC_ALL","TMPDIR","SSL_CERT_FILE","SSL_CERT_DIR",
       "OPENROUTER_API_KEY","MODEL_SPELUNKER_MODEL",
       "MODEL_SPELUNKER_TASK_ID","MODEL_SPELUNKER_WRITE_TARGET",
       "MODEL_SPELUNKER_ALLOWED_WRITE_PATHS","MODEL_SPELUNKER_PROJECTED_TOOLS",
       "MODEL_SPELUNKER_REASONING_EFFORT","MODEL_SPELUNKER_MAX_ITERATIONS",
       "MODEL_SPELUNKER_MAX_TOKENS","MODEL_SPELUNKER_TOOL_HINT_MODE",
       "MODEL_SPELUNKER_TOOL_REPEAT_LIMIT"}
def main():
    if len(sys.argv)!=3:raise Hold("EXPECTED_NATIVE_PYTHON_AND_ADAPTER")
    model=os.environ.get("MODEL_SPELUNKER_MODEL","")
    if not model.startswith("openrouter:") or model[len("openrouter:"):] not in COHORT:
        raise Hold("UNAPPROVED_MODEL_ROUTE")
    if not os.environ.get("OPENROUTER_API_KEY"):
        raise Hold("NO_TRUSTED_OPENROUTER_KEY")
    task=os.environ.get("MODEL_SPELUNKER_TASK_ID")
    if task not in ("boundary-bugfix-v0","repository-reconciliation-v0"):
        raise Hold("UNAPPROVED_TASK")
    mode=os.environ.get("MODEL_SPELUNKER_PREP_MODE")
    original=sys.stdin.read()
    # Canonical runner writes instruction + newline; the unprepared case
    # sends exactly that text, the source-index treatment appends only data.
    instr=original.rstrip("\n")
    prepared,receipt=prepare_message(instr,Path.cwd(),task,mode)
    prepared+="\n"
    sys.stdout.write("R4_PREP="+json.dumps(receipt,sort_keys=True)+"\n")
    sys.stdout.flush()
    env={k:v for k,v in os.environ.items() if k in ALLOW}
    env["PYTHONDONTWRITEBYTECODE"]="1"
    result=subprocess.run([sys.argv[1],sys.argv[2]],input=prepared,
                          env=env,text=True,check=False)
    return result.returncode
if __name__=="__main__":
    try:raise SystemExit(main())
    except Hold as exc:
        print("R4_BOUNDARY="+str(exc),file=sys.stderr)
        raise SystemExit(2)
