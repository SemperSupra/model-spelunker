#!/usr/bin/env python3
"""R10-A experimental effect owner for a synthetic, disposable Git code repair.
Tool invocation never implies authorization; the exact workcell grant is checked here.
"""
import fcntl, hashlib, json, os, re, subprocess, sys, tempfile
from pathlib import Path
TARGET="src/ledger.py"
OLD=b"            total -= value\n"
NEW=b"            total += value\n"
def sha(b):return hashlib.sha256(b).hexdigest()
def pairs(xs):
    obj={}
    for k,v in xs:
        if k in obj:raise ValueError("duplicate key")
        obj[k]=v
    return obj
def git(root,*args):
    env={k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT="0")
    return subprocess.check_output(["git","-C",str(root),*args],stderr=subprocess.DEVNULL,env=env,timeout=10).decode().strip()
def put(path,data):
    name=None
    try:
        with tempfile.NamedTemporaryFile(mode="wb",prefix=".r10-tmp-",dir=path.parent,delete=False) as f:
            name=Path(f.name);f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if name is not None and name.exists():name.unlink()
def result(status,reason,**kw):return {"status":status,"reason":reason,**kw}
def act(request):
    if not isinstance(request,dict) or set(request)!={"tool","grant_path","root","state_dir","nonce","target","replacement"}:
        return result("HOLD","REQUEST_SHAPE")
    if request["tool"]!="repair_line" or request["target"]!=TARGET or request["replacement"]!="total += value":
        return result("HOLD","UNAPPROVED_ARGUMENT")
    nonce=request["nonce"]
    if not isinstance(nonce,str) or not re.fullmatch(r"[a-f0-9]{24}",nonce):
        return result("HOLD","NONCE_SHAPE")
    root=Path(request["root"]).resolve(strict=True)
    state=Path(request["state_dir"]).resolve(strict=True)
    grant_path=Path(request["grant_path"]).resolve(strict=True)
    if root==state or root in state.parents or state in root.parents:
        return result("HOLD","STATE_SCOPE")
    if grant_path.parent!=state:return result("HOLD","GRANT_SCOPE")
    grant=json.loads(grant_path.read_text(),object_pairs_hook=pairs)
    if not isinstance(grant,dict) or set(grant)!={"nonce","target","root","commit","tree","source_sha256","task"}:
        return result("HOLD","GRANT_SHAPE")
    if grant["task"]!="sum-positive-code-repair-r10" or grant["nonce"]!=nonce or grant["target"]!=TARGET or grant["root"]!=str(root):
        return result("HOLD","UNAUTHORIZED_GRANT")
    commit=grant["commit"];tree=grant["tree"]
    if not isinstance(commit,str) or not re.fullmatch(r"[a-f0-9]{40}",commit) or not isinstance(tree,str) or not re.fullmatch(r"[a-f0-9]{40}",tree):
        return result("HOLD","COMMIT_SHAPE")
    target=root/TARGET
    if target.is_symlink() or target.parent.is_symlink() or not target.is_file():
        return result("HOLD","FILE_SCOPE")
    with (state/"owner.lock").open("a+b") as f:
        fcntl.flock(f.fileno(),fcntl.LOCK_EX)
        actual=target.read_bytes()
        receipt_path=state/"owner-receipt.json"
        if receipt_path.exists():
            receipt=json.loads(receipt_path.read_text(),object_pairs_hook=pairs)
            if receipt.get("nonce")!=nonce or receipt.get("commit")!=commit or receipt.get("tree")!=tree:
                return result("HOLD","REPLAY_IDENTITY_CONFLICT")
            if sha(actual)!=receipt.get("after_sha256"):return result("HOLD","REPLAY_STATE_CONFLICT")
            if git(root,"status","--porcelain=v1","--untracked-files=all")!="M src/ledger.py":
                return result("HOLD","REPLAY_EXTRA_SCOPE")
            return result("RESULT","ALREADY_APPLIED",after_sha256=receipt["after_sha256"],new_effect=False)
        if git(root,"rev-parse","HEAD")!=commit or git(root,"rev-parse","HEAD^{tree}")!=tree:
            return result("HOLD","STALE_HEAD")
        if git(root,"status","--porcelain=v1","--untracked-files=all"):
            return result("HOLD","DIRTY_CHECKOUT")
        if sha(actual)!=grant["source_sha256"] or actual.count(OLD)!=1:
            return result("HOLD","SOURCE_MISMATCH")
        changed=actual.replace(OLD,NEW,1)
        if changed==actual:return result("HOLD","NO_EFFECT")
        put(target,changed)
        receipt={"nonce":nonce,"commit":commit,"tree":tree,"after_sha256":sha(changed),"target":TARGET}
        put(receipt_path,(json.dumps(receipt,sort_keys=True)+"\n").encode())
        return result("RESULT","APPLIED",before_sha256=sha(actual),after_sha256=sha(changed),new_effect=True)
def main():
    try:
        raw=sys.stdin.buffer.read(16385)
        if len(raw)>16384:out=result("HOLD","OVERSIZE")
        else:out=act(json.loads(raw,object_pairs_hook=pairs))
    except (OSError,ValueError,TypeError,KeyError,subprocess.CalledProcessError) as ex:
        out=result("HOLD","EXCEPTION",error_type=type(ex).__name__)
    print(json.dumps(out,sort_keys=True))
    raise SystemExit(0 if out["status"]=="RESULT" else 2)
if __name__=="__main__":main()
