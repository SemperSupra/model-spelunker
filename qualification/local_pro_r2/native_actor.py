#!/usr/bin/env python3
"""Fix the same model/harness policy across native and controller arms."""
import os,sys
if len(sys.argv)!=3: raise SystemExit(2)
native,adapter=sys.argv[1:]
keep={"PATH","HOME","LANG","LC_ALL","TMPDIR","SSL_CERT_FILE","SSL_CERT_DIR",
      "OLLAMA_HOST","MODEL_SPELUNKER_TASK_ID","MODEL_SPELUNKER_WRITE_TARGET",
      "MODEL_SPELUNKER_ALLOWED_WRITE_PATHS","MODEL_SPELUNKER_PROJECTED_TOOLS"}
env={k:v for k,v in os.environ.items() if k in keep}
env.update({"MODEL_SPELUNKER_MODEL":"ollama:qwen3:1.7b",
    "MODEL_SPELUNKER_MAX_ITERATIONS":"4","MODEL_SPELUNKER_MAX_TOKENS":"2048",
    "MODEL_SPELUNKER_REASONING_EFFORT":"none",
    "MODEL_SPELUNKER_TOOL_HINT_MODE":"none",
    "MODEL_SPELUNKER_TOOL_REPEAT_LIMIT":"2",
    "PYTHONDONTWRITEBYTECODE":"1"})
os.execve(native,[native,adapter],env)
