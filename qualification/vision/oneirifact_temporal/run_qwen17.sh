#!/usr/bin/env bash
# Original public synthetic interview, one loopback inference.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
root="$RUNNER_TEMP/temporal-qwen17"
evidence="$RUNNER_TEMP/temporal-interview-evidence"
mkdir -p "$root/ollama" "$root/models" "$evidence"
export OLLAMA_HOST=127.0.0.1:11434
export OLLAMA_MODELS="$root/models"
export OLLAMA_NO_CLOUD=1
export OLLAMA_NUM_PARALLEL=1
export OLLAMA_MAX_LOADED_MODELS=1
export OLLAMA_CONTEXT_LENGTH=4096
export CUDA_VISIBLE_DEVICES=""
t=qualification/vision/oneirifact_temporal/treatment-qwen17-r1.json
git show "44f45a95c13b844505bcadd4e13945b743c74da0:$t" | cmp - "$t"
cp "$t" "$evidence/treatment.json"
git rev-parse HEAD > "$evidence/source.txt"
python3 - "$t" "$evidence" <<'PY'
import json,sys
from pathlib import Path
sys.path.insert(0,"qualification/vision/oneirifact_temporal")
from pin_control import ROOT,preflight
t=json.loads(Path(sys.argv[1]).read_text())
task=t["task"]
doc=preflight(task["commit"],task["path"],ROOT/task["path"],task["package_digest"])
assert doc["id"]==task["id"]
Path(sys.argv[2],"candidate.json").write_text(json.dumps(t["candidate"],sort_keys=True,indent=2))
PY
python3 qualification/tasks/oneirifact-temporal-contact-v0/verify.py --self-test
curl -fL --silent --show-error --max-time 240 \
  https://github.com/ollama/ollama/releases/download/v0.34.1/ollama-linux-amd64.tar.zst \
  -o "$root/ollama.tar.zst"
echo "f361dc3992ec07e4ad429f4bb2d10d4663ba2c295f9a9a688c7d52f4ba650034  $root/ollama.tar.zst" | sha256sum -c -
zstd -dc "$root/ollama.tar.zst" | tar -xf - -C "$root/ollama"
export PATH="$root/ollama/bin:$PATH"
ollama serve >"$root/server.log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for i in $(seq 1 60); do
  if curl -fsS --max-time 2 http://127.0.0.1:11434/api/tags >/dev/null 2>&1;then break;fi
  sleep 1
done
curl -fsS --max-time 5 http://127.0.0.1:11434/api/tags >/dev/null
timeout 240 ollama pull qwen3:1.7b
python3 - "$t" "$evidence" <<'PY'
import hashlib,json,os,re,sys,urllib.request
from pathlib import Path
t=json.loads(Path(sys.argv[1]).read_text())
c=t["candidate"]
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return "sha256:"+h.hexdigest()
with urllib.request.urlopen("http://127.0.0.1:11434/api/tags",timeout=10) as f:
    models=json.load(f)["models"]
m=next(x for x in models if x["name"]==c["model"]["name"])
assert "sha256:"+m["digest"].removeprefix("sha256:")==c["model"]["digest"],"exact model pin mismatch"
root=Path(os.environ["OLLAMA_MODELS"])
manifest=root/"manifests/registry.ollama.ai/library/qwen3/1.7b"
assert sha(manifest)==c["model"]["digest"],"manifest hash"
doc=json.loads(manifest.read_text())
entries=[]
for d in [doc["config"],*doc["layers"]]:
    digest=d["digest"]
    assert re.fullmatch(r"sha256:[0-9a-f]{64}",digest)
    p=root/"blobs"/digest.replace(":","-")
    assert p.stat().st_size==d["size"] and sha(p)==digest,"blob integrity"
    entries.append({"digest":digest,"bytes":d["size"]})
Path(sys.argv[2],"model-identity.json").write_text(json.dumps({"manifest":c["model"]["digest"],"blobs":entries},indent=2))
PY
set +e
python3 qualification/run_task.py \
  --task-commit ce12df7f699c2c6431e46febf6dc212a4a70ca4b \
  --substrate-profile-id public-gha-ubuntu24-cpu-temporal-r1 \
  --substrate-profile-commit "$(git rev-parse HEAD)" \
  --diagnostics "$evidence/diagnostics.json" \
  --snapshot-dir "$evidence/outputs" \
  qualification/tasks/oneirifact-temporal-contact-v0 "$evidence/candidate.json" "$evidence/receipt.json" \
  -- python3 "$PWD/qualification/vision/oneirifact_temporal/ollama_control.py"
rc=$?
set -e
python3 - "$evidence" "$rc" <<'PY'
import json,sys
from pathlib import Path
e=Path(sys.argv[1]);rc=int(sys.argv[2])
t=json.loads((e/"treatment.json").read_text())
r=json.loads((e/"receipt.json").read_text())
o=r["observation"];task=t["task"]
assert r["task"]["source_commit"]==task["commit"] and r["task"]["package_digest"]==task["package_digest"] and r["task"]["id"]==task["id"]
assert rc==(0 if o["success"] else 1)
print(json.dumps({"native_runner_exit":rc,"run_id":r["run_id"],"task":r["task"],"observation":o,"scope":"single candidate treatment; no routing or product promotion"},sort_keys=True))
PY
