#!/usr/bin/env python3
"""Post-freeze original task verifier; only final exit is returned."""
import json,shutil,subprocess,sys,tempfile
from pathlib import Path
if len(sys.argv)!=4: raise SystemExit(2)
root=Path(sys.argv[1]).resolve(strict=True)
task=sys.argv[2]
frozen=Path(sys.argv[3]).resolve(strict=True)
if task not in {"text-repair-v0","boundary-bugfix-v0","repository-reconciliation-v0"}: raise SystemExit(2)
source=root/"qualification/tasks"/task
doc=json.loads((source/"task.json").read_text())
with tempfile.TemporaryDirectory(prefix="local-pro-final-") as tmp:
    work=Path(tmp)/"work"
    shutil.copytree(source/doc["fixture"],work)
    for name in doc["allowed_write_paths"]:
        source_file=frozen/name
        if not source_file.is_file() or source_file.is_symlink(): raise SystemExit(2)
        dest=work/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(source_file.read_bytes())
    finished=subprocess.run([sys.executable,str(source/doc["verifier"]),str(work)],
            capture_output=True,timeout=12,check=False)
    raise SystemExit(finished.returncode if finished.returncode in (0,1) else 2)
