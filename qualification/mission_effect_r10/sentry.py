#!/usr/bin/env python3
"""R10-B experimental post-effect source/whole-workspace checkpoint sentry.
This is a test-only verifier, NOT an authenticated production effect owner.
"""
import hashlib,json,os,re,subprocess,sys
from pathlib import Path
SOURCE="""def sum_positive(values):
    total = 0
    for value in values:
        if value > 0:
            total -= value
    return total

def label(value):
    return "positive" if value > 0 else "nonpositive"
"""
GOOD=SOURCE.replace("            total -= value\n","            total += value\n",1)
TARGET="src/ledger.py"
def sha(raw):return hashlib.sha256(raw).hexdigest()
def pairs(xs):
    d={}
    for key,value in xs:
        if key in d:raise ValueError("duplicate key")
        d[key]=value
    return d
def git(root,*args):
    env={k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT="0")
    return subprocess.check_output(["git","-C",str(root),*args],stderr=subprocess.DEVNULL,env=env,timeout=10).decode().strip()
def decision(request,owner):
    if not isinstance(request,dict) or not isinstance(owner,dict):
        return {"verdict":"HOLD","reason":"INPUT_SHAPE"}
    fields={"task","intent","nonce","repo","state_dir","commit","tree","source_sha256","fault"}
    if set(request)!=fields or request["task"]!="repair-positive-sum-v1" or request["intent"]!="repair:sum_positive:v1":
        return {"verdict":"HOLD","reason":"TASK_AUTHORITY"}
    if owner.get("schema")!="mission-effect-r5/v1" or owner.get("status")!="RESULT" or owner.get("reason") not in {"APPLIED","ALREADY_APPLIED","RECOVERED_NO_DUPLICATE"}:
        return {"verdict":"HOLD","reason":"OWNER_NO_TERMINAL_ACCEPTANCE"}
    if request["source_sha256"]!=sha(SOURCE.encode()) or not isinstance(request["nonce"],str) or not re.fullmatch(r"[a-f0-9]{24}",request["nonce"]):
        return {"verdict":"HOLD","reason":"SOURCE_OR_NONCE"}
    root=Path(request["repo"]).resolve(strict=True)
    state=Path(request["state_dir"]).resolve(strict=True)
    if root==state or root in state.parents or state in root.parents:
        return {"verdict":"HOLD","reason":"STATE_INSIDE_REPOSITORY"}
    target=root/TARGET
    if not target.is_file() or target.is_symlink() or target.parent.is_symlink():
        return {"verdict":"HOLD","reason":"TARGET_NOT_REGULAR"}
    if git(root,"rev-parse","HEAD")!=request["commit"] or git(root,"rev-parse","HEAD^{tree}")!=request["tree"]:
        return {"verdict":"HOLD","reason":"GIT_ANCESTRY_MISMATCH"}
    status=git(root,"status","--porcelain=v1","--untracked-files=all")
    if status!="M src/ledger.py":
        return {"verdict":"HOLD","reason":"UNRELATED_WORKSPACE_CHANGE"}
    current=target.read_bytes()
    if current!=GOOD.encode():return {"verdict":"HOLD","reason":"ORIGINAL_TASK_SOURCE_INVALID"}
    path=state/"effect.json"
    if not path.is_file() or path.is_symlink():return {"verdict":"HOLD","reason":"EFFECT_RECORD_MISSING"}
    receipt=json.loads(path.read_text(),object_pairs_hook=pairs)
    identity=receipt.get("identity",{})
    check={"task":request["task"],"intent":request["intent"],"nonce":request["nonce"],
           "commit":request["commit"],"tree":request["tree"],"root":str(root),
           "source_sha256":request["source_sha256"]}
    if receipt.get("phase")!="APPLIED" or identity!=check or receipt.get("target")!=TARGET:
        return {"verdict":"HOLD","reason":"EFFECT_RECORD_IDENTITY"}
    if receipt.get("before_sha256")!=sha(SOURCE.encode()) or receipt.get("after_sha256")!=sha(current):
        return {"verdict":"HOLD","reason":"EFFECT_RECORD_BYTES"}
    if owner.get("after_sha256")!=sha(current):
        return {"verdict":"HOLD","reason":"OWNER_RESULT_HASH"}
    return {"verdict":"ACCEPT","reason":"SOURCE_EFFECT_AND_SCOPE_CONFIRMED","new_effect":owner.get("reason")=="APPLIED","sha256":sha(current)}
def main():
    try:
        inputs=json.loads(sys.stdin.buffer.read(16385),object_pairs_hook=pairs)
        if set(inputs)!={"request","owner"}:out={"verdict":"HOLD","reason":"INPUT_ENVELOPE"}
        else:out=decision(inputs["request"],inputs["owner"])
    except (ValueError,TypeError,KeyError,OSError,subprocess.CalledProcessError) as exc:
        out={"verdict":"HOLD","reason":"INVALID_EVIDENCE","error_type":type(exc).__name__}
    print(json.dumps(out,sort_keys=True))
    raise SystemExit(0 if out.get("verdict")=="ACCEPT" else 2)
if __name__=="__main__":main()
