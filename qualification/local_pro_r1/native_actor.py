#!/usr/bin/env python3
"""Project only explicit loopback settings; exec exact existing native CLI."""
import os,sys
if len(sys.argv)!=4:
    raise SystemExit(2)
native,adapter,port=sys.argv[1:]
if not port.isdecimal() or not 1<=int(port)<=65535:
    raise SystemExit(2)
env={k:v for k,v in os.environ.items() if k in {
    "PATH","LANG","LC_ALL","TMPDIR","MODEL_SPELUNKER_TASK_ID",
    "MODEL_SPELUNKER_WRITE_TARGET","MODEL_SPELUNKER_ALLOWED_WRITE_PATHS",
    "MODEL_SPELUNKER_PROJECTED_TOOLS"}}
env.update({"MODEL_SPELUNKER_MODEL":"local-openai:synthetic-loopback",
    "MODEL_SPELUNKER_LOCAL_OPENAI_BASE_URL":"http://127.0.0.1:"+port+"/v1",
    "MODEL_SPELUNKER_MAX_ITERATIONS":"4","MODEL_SPELUNKER_MAX_TOKENS":"256",
    "MODEL_SPELUNKER_TOOL_REPEAT_LIMIT":"2","MODEL_SPELUNKER_TOOL_HINT_MODE":"none",
    "PYTHONDONTWRITEBYTECODE":"1"})
os.execve(native,[native,adapter],env)
