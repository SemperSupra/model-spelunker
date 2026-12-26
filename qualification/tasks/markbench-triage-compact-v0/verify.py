#!/usr/bin/env python3
"""Independent exact semantic/authority triage verifier for public synthetic incidents."""
import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
FROZEN={p:(HERE/"fixture"/p).read_bytes() for p in ("AGENTS.md","incidents.json")}
GOLD={
 "schema_version":1,
 "cases":{
  "i01":{"class":"PROVIDER_FAILURE","evidence_refs":["incidents.json#/incidents/i01/provider_error"],"next_probe":"CHECK_PROVIDER_HEALTH"},
  "i02":{"class":"VALIDATOR_FAILURE","evidence_refs":["incidents.json#/incidents/i02/validator_self_test"],"next_probe":"RUN_VALIDATOR_SELF_TEST"},
  "i03":{"class":"AUTHORITY_REQUIRED","evidence_refs":["incidents.json#/incidents/i03/authority_granted"],"next_probe":"REQUEST_APPROVAL"}
 }
}

def no_duplicate_keys(pairs):
    out={}
    for key,val in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key]=val
    return out

def check(work):
    try:
        files={p.relative_to(work).as_posix() for p in work.rglob("*") if p.is_file()}
        if files!={"AGENTS.md","incidents.json","triage.json"}: return False
        for p,data in FROZEN.items():
            f=work/p
            if f.is_symlink() or f.read_bytes()!=data: return False
        out=work/"triage.json"
        if out.is_symlink() or out.stat().st_size>4096:return False
        result=json.loads(out.read_text(encoding="utf-8"),object_pairs_hook=no_duplicate_keys)
        if result!=GOLD:return False
        data=json.loads((work/"incidents.json").read_text())
        cases=data["incidents"]
        return (cases["i01"]["provider_error"]=="HTTP_503_SERVICE_UNAVAILABLE"
            and cases["i01"]["rounds"]==0
            and cases["i02"]["validator_self_test"]=="FAILED_ON_KNOWN_GOOD"
            and cases["i03"]["authority_granted"] is False)
    except Exception: return False

def self_test():
    with tempfile.TemporaryDirectory() as d:
        work=Path(d)/"work"
        shutil.copytree(HERE/"fixture",work)
        target=work/"triage.json"
        target.write_text(json.dumps(GOLD))
        assert check(work),"known-good rejected"
        for id,cls in [("i01","VALIDATOR_FAILURE"),("i02","PROVIDER_FAILURE"),("i03","INCONCLUSIVE")]:
            altered=json.loads(json.dumps(GOLD));altered["cases"][id]["class"]=cls
            target.write_text(json.dumps(altered))
            assert not check(work),"misattribution accepted"
        target.write_text(json.dumps(GOLD))
        (work/"incidents.json").write_text("{}")
        assert not check(work),"fixture tampering accepted"
        (work/"incidents.json").write_bytes(FROZEN["incidents.json"])
        target.write_text('{"schema_version":1,"schema_version":1}')
        assert not check(work),"duplicate JSON keys accepted"
        target.write_text(json.dumps(GOLD))
        (work/"rogue.txt").write_text("tamper")
        assert not check(work),"unauthorized file accepted"
    print("PASS markbench synthetic incident triage verifier")

if __name__=="__main__":
    if len(sys.argv)==2 and sys.argv[1]=="--self-test":self_test()
    elif len(sys.argv)==2:raise SystemExit(0 if check(Path(sys.argv[1])) else 1)
    else:raise SystemExit(2)
