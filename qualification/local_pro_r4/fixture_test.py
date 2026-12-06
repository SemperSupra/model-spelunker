#!/usr/bin/env python3
"""Real public repository fixtures, source-only preparation identity test."""
import hashlib,json
from pathlib import Path
from core import TASK_FILES,prepare_message
ROOT=Path(__file__).resolve().parents[2]
seen={}
for task,paths in TASK_FILES.items():
    directory=ROOT/"qualification/tasks"/task
    declaration=json.loads((directory/"task.json").read_text())
    root=directory/declaration["fixture"]
    original=declaration["instruction"]
    before={str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}
    plain,baseline=prepare_message(original,root,task,"none")
    enriched,meta=prepare_message(original,root,task,"source-index")
    assert plain==original and enriched.startswith(original+"\n\n<readonly-source-index>")
    assert [row["path"] for row in meta["files"]]==list(paths)
    assert "verify.py" not in enriched and "DEVELOPMENT-CHECK" not in enriched
    assert len(enriched.encode())<=len(original.encode())+8192
    assert meta["context_bytes"]>0
    assert before=={str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in root.rglob("*") if p.is_file()}
    seen[task]={"original_sha256":baseline["original_sha256"],"prepared_sha256":meta["output_sha256"],
                "source_files":meta["files"],"context_bytes":meta["context_bytes"]}
print(json.dumps({"scope":"REAL_PUBLIC_FIXTURE_PREP_SOURCE_ONLY","task_results":seen},sort_keys=True))
