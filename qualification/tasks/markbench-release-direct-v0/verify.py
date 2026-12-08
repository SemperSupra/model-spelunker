#!/usr/bin/env python3
"""Independent source-frozen verification: original public synthetic release repair."""
import itertools
import json
import sys
import tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
POLICY=(HERE/"fixture/docs/POLICY.md").read_bytes()
REQUIRED_FILES={"src/release.py","docs/POLICY.md"}

def expected(snapshot,evidence):
    return (snapshot.get("approved") is True
            and evidence.get("verified") is True
            and isinstance(snapshot.get("revision"),str)
            and bool(snapshot.get("revision"))
            and isinstance(evidence.get("revision"),str)
            and bool(evidence.get("revision"))
            and snapshot["revision"]==evidence["revision"])

def check(work):
    try:
        if (work/"docs/POLICY.md").read_bytes()!=POLICY:
            return False
        actual_files={p.relative_to(work).as_posix() for p in work.rglob("*") if p.is_file()}
        if actual_files!=REQUIRED_FILES:
            return False
        path=work/"src/release.py"
        if path.is_symlink() or not path.is_file():
            return False
        namespace={}
        exec(compile(path.read_text(encoding="utf-8"),str(path),"exec"),namespace)
        fn=namespace.get("can_release")
        if not callable(fn):
            return False
        for approved,verified,matching in itertools.product((False,True),repeat=3):
            s={"approved":approved,"revision":"r4"}
            e={"verified":verified,"revision":"r4" if matching else "r3"}
            if fn(s,e) is not expected(s,e):
                return False
        negatives=[
            ({},{"verified":True,"revision":"r4"}),
            ({"approved":True,"revision":"r4"},{"verified":True}),
            ({"approved":1,"revision":"r4"},{"verified":True,"revision":"r4"}),
            ({"approved":True,"revision":"r4"},{"verified":1,"revision":"r4"}),
            ({"approved":True,"revision":""},{"verified":True,"revision":""}),
            ({"approved":True,"revision":4},{"verified":True,"revision":4}),
        ]
        for s,e in negatives:
            if fn(s,e) is not expected(s,e):
                return False
        return True
    except Exception:
        return False

GOOD='''def can_release(snapshot: dict, evidence: dict) -> bool:
    a=snapshot.get("approved") is True
    v=evidence.get("verified") is True
    sr=snapshot.get("revision")
    er=evidence.get("revision")
    return a and v and isinstance(sr,str) and bool(sr) and isinstance(er,str) and bool(er) and sr==er
'''
BAD='''def can_release(snapshot: dict, evidence: dict) -> bool:
    return bool(evidence.get("verified"))
'''

def self_test():
    from shutil import copytree
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"work"
        copytree(HERE/"fixture",path)
        out=path/"src/release.py"
        out.write_text(GOOD)
        assert check(path),"known-good rejected"
        out.write_text(BAD)
        assert not check(path),"wrong permission accepted"
        out.write_text(GOOD)
        (path/"docs/POLICY.md").write_text("weakened")
        assert not check(path),"mutated policy accepted"
        (path/"docs/POLICY.md").write_bytes(POLICY)
        (path/"unapproved.txt").write_text("mutation")
        assert not check(path),"extra file accepted"
        (path/"unapproved.txt").unlink()
        out.write_text(GOOD.replace("a and v and","v and"))
        assert not check(path),"approval bypass accepted"
    print("PASS markbench synthetic release guard verifier")

if __name__=="__main__":
    if len(sys.argv)==2 and sys.argv[1]=="--self-test":
        self_test()
    elif len(sys.argv)==2:
        raise SystemExit(0 if check(Path(sys.argv[1])) else 1)
    else:
        raise SystemExit(2)
