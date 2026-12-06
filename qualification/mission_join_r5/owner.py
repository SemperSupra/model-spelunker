#!/usr/bin/env python3
"""R5 experimental effect owner. Writes only the synthetic fixed fixture path."""
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

TASK = "repair-positive-sum-v1"
INTENT = "repair:sum_positive:v1"
TARGET = "src/ledger.py"
OLD = b"            total -= value\n"
NEW = b"            total += value\n"
FIELDS = {"task","intent","nonce","repo","state_dir","commit","tree","source_sha256","fault"}
VALID_FAULTS = {"none","after_replace"}
PINNED_GIT_BLOB = "b3fcd0b25aa65543b8edea5f71094706f0d5731f"
HEX40 = re.compile(r"[a-f0-9]{40}\Z")
HEX64 = re.compile(r"[a-f0-9]{64}\Z")

def hash_bytes(blob):
    return hashlib.sha256(blob).hexdigest()

def strict_pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate JSON key")
        out[key] = value
    return out

def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", prefix=".tmp-", dir=path.parent, delete=False) as f:
            name = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        if name is not None and name.exists():
            name.unlink()

def output(status, reason, **rest):
    return {"schema":"mission-effect-r5/v1","status":status,"reason":reason,
            "effect_scope":"single-disposable-git-worktree-file",**rest}

def preflight(root, commit, tree):
    path = os.environ.get("R5_GIT_PREFLIGHT", "")
    if not path:
        return {"verdict":"HOLD","findings":["PREFLIGHT_UNAVAILABLE"]}
    raw = Path(path).read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if blob != PINNED_GIT_BLOB:
        return {"verdict":"HOLD","findings":["PREFLIGHT_SOURCE_MISMATCH"]}
    spec = importlib.util.spec_from_file_location("r5_git_donor", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.read_checkout(root,commit,tree)

def run(request):
    if not isinstance(request,dict) or set(request)!=FIELDS:
        return output("HOLD","REQUEST_SHAPE")
    task,intent,nonce = request["task"], request["intent"],request["nonce"]
    commit,tree = request["commit"],request["tree"]
    source_hash,fault = request["source_sha256"],request["fault"]
    if task!=TASK or intent!=INTENT:
        return output("HOLD","UNAUTHORIZED_TASK")
    if not isinstance(nonce,str) or not re.fullmatch(r"[a-f0-9]{24}",nonce):
        return output("HOLD","NONCE_SHAPE")
    if not isinstance(commit,str) or not HEX40.fullmatch(commit) or not isinstance(tree,str) or not HEX40.fullmatch(tree):
        return output("HOLD","SOURCE_IDENTITY_SHAPE")
    if not isinstance(source_hash,str) or not HEX64.fullmatch(source_hash):
        return output("HOLD","SOURCE_HASH_SHAPE")
    if fault not in VALID_FAULTS:
        return output("HOLD","FAULT_SHAPE")
    if not isinstance(request["repo"],str) or not isinstance(request["state_dir"],str):
        return output("HOLD","PATH_SHAPE")
    root = Path(request["repo"]).resolve(strict=True)
    state_dir = Path(request["state_dir"]).resolve(strict=True)
    if root == state_dir or root in state_dir.parents or state_dir in root.parents:
        return output("HOLD","STATE_INSIDE_REPOSITORY")
    path = root / TARGET
    if path.is_symlink() or not path.is_file() or path.parent.is_symlink():
        return output("HOLD","TARGET_UNAVAILABLE")
    receipt = state_dir / "effect.json"
    lock_path = state_dir / "effect.lock"
    with lock_path.open("a+b") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        actual = path.read_bytes()
        identity = {"task":task,"intent":intent,"nonce":nonce,"commit":commit,
                    "tree":tree,"root":str(root),"source_sha256":source_hash}
        if receipt.is_file():
            try:
                existing = json.loads(receipt.read_text(),object_pairs_hook=strict_pairs)
            except (ValueError,TypeError):
                return output("HOLD","INVALID_RECORDED_EFFECT")
            if not isinstance(existing,dict) or existing.get("identity")!=identity:
                return output("HOLD","EFFECT_IDENTITY_CONFLICT")
            if existing.get("phase") not in {"PREPARED","APPLIED"}:
                return output("HOLD","EFFECT_PHASE_UNKNOWN")
            if hash_bytes(actual)!=existing.get("after_sha256"):
                return output("HOLD","EFFECT_STATE_CONFLICT")
            if existing.get("phase")=="PREPARED":
                existing["phase"]="APPLIED"
                existing["recovered_after_interruption"]=True
                write_atomic(receipt,(json.dumps(existing,sort_keys=True)+"\n").encode())
                return output("RESULT","RECOVERED_NO_DUPLICATE",
                              after_sha256=existing["after_sha256"],new_effect=False)
            return output("RESULT","ALREADY_APPLIED",
                          after_sha256=existing["after_sha256"],new_effect=False)
        checkout = preflight(root,commit,tree)
        if checkout["verdict"]!="MATCH":
            return output("HOLD","CHECKOUT_PREFLIGHT",findings=checkout.get("findings",[]))
        if hash_bytes(actual)!=source_hash or actual.count(OLD)!=1:
            return output("HOLD","SOURCE_NOT_EXACT")
        changed = actual.replace(OLD,NEW,1)
        if changed==actual:
            return output("HOLD","NO_CHANGE")
        # No target writes until the exact task, root, source and clean checkout are verified.
        record = {"identity":identity,"phase":"PREPARED","before_sha256":source_hash,
                  "after_sha256":hash_bytes(changed),"target":TARGET,
                  "new_effect_recorded":False,"recovered_after_interruption":False}
        write_atomic(receipt,(json.dumps(record,sort_keys=True)+"\n").encode())
        write_atomic(path,changed)
        if fault=="after_replace":
            # A deliberate process crash after a real file replacement but before terminal acknowledgement.
            os._exit(73)
        record["phase"]="APPLIED"
        record["new_effect_recorded"]=True
        write_atomic(receipt,(json.dumps(record,sort_keys=True)+"\n").encode())
        return output("RESULT","APPLIED",before_sha256=source_hash,
                      after_sha256=hash_bytes(changed),new_effect=True)

def main():
    try:
        raw = sys.stdin.buffer.read(16385)
        if len(raw)>16384:
            result = output("HOLD","INPUT_OVERSIZE")
        else:
            result = run(json.loads(raw,object_pairs_hook=strict_pairs))
    except (ValueError,TypeError,KeyError,OSError) as exc:
        result = output("HOLD","INTEGRATION_ERROR",class_name=type(exc).__name__)
    print(json.dumps(result,sort_keys=True),flush=True)
    return 0 if result["status"]=="RESULT" else 2
if __name__=="__main__":
    raise SystemExit(main())
