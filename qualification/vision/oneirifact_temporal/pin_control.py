#!/usr/bin/env python3
"""Task-pin preflight witness using the existing native qualification runner.

No model calls, credentials, scheduler, or alternative receipt schema.
The fake positive/negative actors are only mechanical test controls.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/"qualification"))
from run_task import tree_digest, validate_task_workspace_layout

def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT)

def pinned_files(commit,rel):
    if not re.fullmatch(r"[a-f0-9]{40}",commit):
        raise ValueError("immutable full commit required")
    if git("rev-parse","--verify",commit+"^{commit}").decode().strip()!=commit:
        raise ValueError("commit not resolved exactly")
    if not re.fullmatch(r"qualification/tasks/[a-z0-9-]+",rel):
        raise ValueError("unexpected task path")
    prefix=rel+"/"
    out={}
    for item in git("ls-tree","-r","-z",commit,"--",rel).split(b"\0"):
        if not item:continue
        head,path=item.split(b"\t",1)
        mode,kind,oid=head.decode().split()
        path=path.decode()
        if mode not in ("100644","100755") or kind!="blob" or not path.startswith(prefix):
            raise ValueError("unexpected git object")
        name=path[len(prefix):]
        if not name or any(x in (".","..","") for x in name.split("/")) or name in out:
            raise ValueError("invalid package path")
        out[name]=git("cat-file","blob",oid)
    if not out or "task.json" not in out:
        raise ValueError("task missing at pin")
    return out

def digest(files):
    h=hashlib.sha256()
    for name in sorted(files,key=Path):
        h.update(name.encode("utf-8"));h.update(b"\0")
        h.update(files[name]);h.update(b"\0")
    return "sha256:"+h.hexdigest()

def local_files(task):
    if task.is_symlink() or not task.is_dir():raise ValueError("task not regular directory")
    result={}
    for p in task.rglob("*"):
        if p.is_symlink():raise ValueError("symlink in package")
        if p.is_dir():continue
        if not p.is_file():raise ValueError("nonregular package member")
        result[p.relative_to(task).as_posix()]=p.read_bytes()
    return result

def preflight(commit,rel,task,expected):
    files=pinned_files(commit,rel)
    if digest(files)!=expected:
        raise ValueError("expected digest disagrees with immutable Git task")
    if local_files(task)!=files or tree_digest(task)!=expected:
        raise ValueError("local task differs from exact pinned package")
    doc=json.loads(files["task.json"])
    if doc["id"]!=Path(rel).name:
        raise ValueError("task identity mismatch")
    validate_task_workspace_layout(task,doc)
    return doc

def negative_controls(commit,rel,task,expected):
    for kind in ("digest","changed","missing","extra","symlink"):
        with tempfile.TemporaryDirectory() as d:
            copy=Path(d)/"task";shutil.copytree(task,copy)
            e=expected
            if kind=="digest":e="sha256:"+"0"*64
            if kind=="changed":(copy/"fixture/cases.json").write_text("{}")
            if kind=="missing":(copy/"verify.py").unlink()
            if kind=="extra":(copy/"untracked.txt").touch()
            if kind=="symlink":(copy/"alias").symlink_to(copy/"task.json")
            try:preflight(commit,rel,copy,e)
            except ValueError:pass
            else:raise AssertionError("admitted "+kind)

def write(path,value):
    with path.open("x",encoding="utf-8") as f:json.dump(value,f,sort_keys=True,indent=2)

def run(args):
    task=ROOT/args.task
    # In production the expected digest must come from the trusted launch
    # packet. This control derives it independently from the preselected Git pin.
    expected=digest(pinned_files(args.commit,args.task))
    doc=preflight(args.commit,args.task,task,expected)
    negative_controls(args.commit,args.task,task,expected)
    subprocess.run([sys.executable,str(task/doc["verifier"]),"--self-test"],check=True)
    args.out.mkdir(parents=True,exist_ok=False)
    write(args.out/"task-pin.json",{"task_id":doc["id"],"source_commit":args.commit,
        "package_digest":expected,"task_path":args.task,"controls_only":True})
    meta=args.out/"candidate.json"
    write(meta,{"harness":{"name":"synthetic-test-control","version":"1"},
        "model":{"name":"none-test-control"},"toolset":doc["projected_tools"]})
    for name,want in (("good",True),("bad",False)):
        # Preflight immediately before native runner; no live actor spawned.
        preflight(args.commit,args.task,task,expected)
        dest=args.out/(name+"-receipt.json")
        cmd=[sys.executable,str(ROOT/"qualification/run_task.py"),
            "--task-commit",args.commit,
            "--substrate-profile-id","public-gha-mechanical-control",
            "--substrate-profile-commit",git("rev-parse","HEAD").decode().strip(),
            str(task),str(meta),str(dest),"--",
            sys.executable,str(task/doc["verifier"]),"--control-"+name,"."]
        result=subprocess.run(cmd,cwd=ROOT)
        receipt=json.loads(dest.read_text())
        if result.returncode!=(0 if want else 1):
            raise RuntimeError("native exit mismatch")
        if receipt["task"]!={"id":doc["id"],"task_class":doc["task_class"],
            "source_commit":args.commit,"package_digest":expected}:
            raise RuntimeError("native receipt task binding mismatch")
        if receipt["observation"]["success"] is not want:
            raise RuntimeError("native receipt verdict mismatch")
    print(json.dumps({"task_id":doc["id"],"task_commit":args.commit,
        "package_digest":expected,"negative_pin_controls":5,
        "native_control_receipts":2,"hosted_inferences":0,
        "scope":"mechanical task preflight and native runner binding"},sort_keys=True))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--task",required=True);p.add_argument("--commit",required=True)
    p.add_argument("--out",type=Path,required=True)
    run(p.parse_args())
