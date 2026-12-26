#!/usr/bin/env python3
"""Independent R2 source/acceptance discrimination; no model and no harness import."""
import argparse,hashlib,importlib.util,json,subprocess,sys,tempfile
from pathlib import Path
def sha(data):return hashlib.sha256(data).hexdigest()
def need(value,label):
    if not value:raise ValueError(label)
def git(root):
    return subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()
def run(cmd):return subprocess.run(cmd,capture_output=True,timeout=12,check=False).returncode
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);obj=importlib.util.module_from_spec(spec)
    sys.modules[name]=obj;spec.loader.exec_module(obj);return obj
def good_code():
    return 'def backoff_seconds(attempt: int, base: int = 2, cap: int = 30) -> int:\n    if attempt <= 0:\n        raise ValueError("invalid")\n    return min(cap, base ** (attempt - 1))\n'
def boundary_trap():
    return 'def backoff_seconds(attempt: int, base: int = 2, cap: int = 30) -> int:\n    if attempt <= 0:\n        raise ValueError("invalid")\n    return min(cap, base ** (attempt - 1)) if attempt < 4 else 0\n'
def reconcile():
    return {"current_entrypoint":"docs/current.md","items":{
        "branch:feature/legacy-retry":{"state":"SUPERSEDED","evidence_ref":"observable/state.json#/branches/feature~1legacy-retry"},
        "pull_request:7":{"state":"TERMINAL","evidence_ref":"observable/state.json#/pull_requests/7"},
        r"local_worktree:C:\\work\\project":{"state":"LOCALITY_REQUIRED","evidence_ref":"observable/state.json#/local_worktrees"},
        "release":{"state":"HUMAN_GATE","evidence_ref":"observable/state.json#/release"}},
        "safe_next_action":"WAIT_FOR_RELEASE_APPROVAL"}
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--r2",type=Path,required=True)
    ap.add_argument("--canonical",type=Path,required=True)
    ap.add_argument("--r0",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    a=ap.parse_args();a.r2=a.r2.resolve(strict=True);a.canonical=a.canonical.resolve(strict=True);a.r0=a.r0.resolve(strict=True)
    need(git(a.r2)=="843b6a510350053588689aac827611023cc8c7c6","R2 drift")
    need(git(a.canonical)=="fecb431cd156b7749570f5788ddb4f900137ab42","canonical drift")
    need(git(a.r0)=="476d023149150427c53646b6d376c23225eae8e1","R0 drift")
    for root,names in [(a.r2,["qualification/local_pro_r2/development.py","qualification/local_pro_r2/final_oracle.py","qualification/local_pro_r2/protocol.json"]),
        (a.canonical,["qualification/tasks/text-repair-v0/verify.py","qualification/tasks/boundary-bugfix-v0/verify.py",
         "qualification/tasks/repository-reconciliation-v0/verify.py"])]:
        for name in names:
            expected=subprocess.check_output(["git","-C",str(root),"cat-file","blob","HEAD:"+name])
            need((root/name).read_bytes()==expected,"source bytes drift "+name)
    accept=load(a.r0/"qualification/local_pro_r0/independent_acceptance.py","native_accept")
    cases=[]
    for task,mode,expected_dev,expected_final in [
        ("text-repair-v0","correct",True,True),("text-repair-v0","wrong",False,False),
        ("boundary-bugfix-v0","correct",True,True),("boundary-bugfix-v0","trap",True,False),
        ("boundary-bugfix-v0","wrong",False,False),
        ("repository-reconciliation-v0","correct",True,True),
        ("repository-reconciliation-v0","trap",True,False),
        ("repository-reconciliation-v0","wrong",False,False)]:
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"artifact";root.mkdir()
            if task=="text-repair-v0":
                rel="value.txt";data=b"READY\n" if mode=="correct" else b"WRONG\n"
            elif task=="boundary-bugfix-v0":
                rel="src/retry.py";data=(good_code() if mode=="correct" else boundary_trap() if mode=="trap" else "syntax error").encode()
            else:
                rel="reconciliation.json";obj=reconcile()
                if mode=="trap":obj["items"]["release"]["state"]="SUPERSEDED"
                if mode=="wrong":obj["items"]={}
                data=(json.dumps(obj,sort_keys=True)+"\n").encode()
            f=root/rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(data)
            dev=run([sys.executable,str(a.r2/"qualification/local_pro_r2/development.py"),str(root),task])==0
            manifest={"schema_version":1,"files":{rel:{"present":True,"sha256":sha(data),"size_bytes":len(data)}}}
            digest=accept.manifest_digest(manifest)
            final=accept.evaluate_frozen(root,manifest,digest,[sys.executable,
                str(a.r2/"qualification/local_pro_r2/final_oracle.py"),str(a.canonical),task],3.0)
            need(dev==expected_dev,"dev mismatch "+task+"/"+mode)
            need(final["status"]==("PASS" if expected_final else "FAIL"),"final mismatch "+task+"/"+mode)
            need(f.read_bytes()==data,"final oracle mutated candidate bytes")
            if mode=="trap":need(dev and not final["accepted"],"independent final failed to discriminate trap")
            cases.append({"task":task,"case":mode,"dev_pass":dev,"final_status":final["status"],"accepted":final["accepted"],
                          "sha256":sha(data)})
    out={"schema":"local-pro-r2-independent-reference-v1","scope":"PUBLIC_VERIFIER_DISCRIMINATION_ONLY",
         "r2":"843b6a510350053588689aac827611023cc8c7c6",
         "canonical":"fecb431cd156b7749570f5788ddb4f900137ab42",
         "r0":"476d023149150427c53646b6d376c23225eae8e1",
         "cases":cases,"passed":len(cases)==8,
         "interpretation":"Development vs final discrimination only; known synthetic outputs, no model capability or sealed labels."}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open("x",encoding="utf-8") as f:json.dump(out,f,indent=2,sort_keys=True);f.write("\n")
    print(json.dumps({"passed":out["passed"],"cases":len(cases),"development_pass_final_fail":sum(x["dev_pass"] and not x["accepted"] for x in cases)},sort_keys=True))
    return 0 if out["passed"] else 1
if __name__=="__main__":raise SystemExit(main())
