#!/usr/bin/env bash
set -Eeuo pipefail
: "$SOURCE_REVISION" "$RUNNER_TEMP"
mkdir -p evidence
root="$RUNNER_TEMP/triz-doe-feedback-v3"
mkdir -p "$root/ollama" "$root/models"
export OLLAMA_HOST=127.0.0.1:11434 OLLAMA_MODELS="$root/models"
export OLLAMA_CONTEXT_LENGTH=2048 OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1
# Exact runtime archive and previously qualified digest-prefix witness reused from public R7.
curl -fL --silent --show-error --retry 2 --retry-delay 2 --max-time 300 \
 https://github.com/ollama/ollama/releases/download/v0.34.1/ollama-linux-amd64.tar.zst -o "$root/ollama.tar.zst"
echo "f361dc3992ec07e4ad429f4bb2d10d4663ba2c295f9a9a688c7d52f4ba650034  $root/ollama.tar.zst" | sha256sum -c -
zstd -dc "$root/ollama.tar.zst" | tar -xf - -C "$root/ollama"
export PATH="$root/ollama/bin:$PATH"
ollama serve >"$root/ollama.log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true' EXIT
for i in $(seq 1 60); do
 if curl -fsS http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then break; fi
 sleep 1
done
curl -fsS http://127.0.0.1:11434/api/tags >/dev/null
timeout 300 ollama pull qwen3:1.7b
python3 - <<'PY'
import os,json,re,urllib.request
from pathlib import Path
v=json.load(urllib.request.urlopen("http://127.0.0.1:11434/api/tags",timeout=10))
m=next(x for x in v["models"] if x.get("name")=="qwen3:1.7b")
digest=m["digest"].removeprefix("sha256:")
assert re.fullmatch("[0-9a-f]{64}",digest) and digest=="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
Path("evidence/runtime-identity.json").write_text(json.dumps(dict(source_sha=os.environ["SOURCE_REVISION"],runtime="ollama-v0.34.1",archive_sha256="f361dc3992ec07e4ad429f4bb2d10d4663ba2c295f9a9a688c7d52f4ba650034",model="qwen3:1.7b",model_digest=digest,prior_pin_kind="exact full manifest digest from prior R1 observed identity; verified before calls",runtime_route="loopback CPU, no credentials"),sort_keys=True))
PY
python3 experiment.py
python3 verify.py
sha256sum evidence/* > evidence-sha256.txt
