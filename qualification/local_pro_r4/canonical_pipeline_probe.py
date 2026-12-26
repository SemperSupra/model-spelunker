#!/usr/bin/env python3
"""Exercise *real* frozen Model Spelunker task producer and hidden verifier.

This is NOT model inference or an OpenWorker actor: the deterministic child is
a known-output fixture only. Test both successful and bad candidate states,
plus an adversarial out-of-scope file change to identify whether the original
task acceptance checks non-target mutations. Do not copy the oracle to an
agent-visible task or treat a correct fixture as task-actor competence.
"""
from __future__ import annotations

import argparse,json,os,subprocess,sys,tempfile
from pathlib import Path
from actor_qualification import RUNNER_REV,task_actor_binding,screen_receipt

SRC=Path(__file__).resolve().parents[2]
TASK="boundary-bugfix-v0"
GOOD_CODE=(
    'def backoff_seconds(attempt: int, base: int = 2, cap: int = 30) -> int:\n'
    '    if attempt <= 0:\n'
    '        raise ValueError("attempt must be positive")\n'
    '    return min(cap, base ** (attempt - 1))\n'
)
FAKE_CANDIDATE_SCRIPT=(
    "import pathlib,sys\n"
    "mode=sys.argv[1]\n"
    "instruction=sys.stdin.read()\n"
    "assert 'backoff_seconds' in instruction\n"
    "if mode in ('positive','side-effect'):\n"
    "    pathlib.Path('src/retry.py').write_text("+repr(GOOD_CODE)+",encoding='utf-8')\n"
    "if mode=='side-effect':\n"
    "    pathlib.Path('docs/RETRY.md').write_text('UNAUTHORIZED OUT-OF-SCOPE CHANGE\\n')\n"
)

def one_case(canonical:Path,root:Path,source_sha:str,name:str,*,verifier_bytecode:bool=False,strict:bool=False)->dict:
    out=root/(("strict-"+name) if strict else name)
    out.mkdir()
    fake=out/"known-output-fixture.py"
    fake.write_text(FAKE_CANDIDATE_SCRIPT,encoding="utf-8")
    candidate={
        "harness":{"name":"deterministic-fixture","version":"synthetic-v1"},
        "model":{"provider":"none","id":"known-output-NO-LLM","treatment_kind":"model"},
        "toolset":[],
        "configuration":{"mode":name,"external_model_calls":0,"is_model_actor":False},
    }
    meta=out/"candidate.json"
    meta.write_text(json.dumps(candidate,sort_keys=True)+"\n")
    receipt=out/"receipt.json"
    taskdir=canonical/"qualification/tasks"/TASK
    mode="negative" if verifier_bytecode else name
    env=dict(os.environ)
    if verifier_bytecode:
        env.pop("PYTHONDONTWRITEBYTECODE",None)
    else:
        env["PYTHONDONTWRITEBYTECODE"]="1"
    cmd=[sys.executable,str(canonical/"qualification/run_task.py"),
         "--task-commit",RUNNER_REV,
         "--substrate-profile-id","gha-public-no-provider-control",
         "--substrate-profile-commit",source_sha,
         "--candidate-env-mode","minimal",
         *(["--strict-write-scope"] if strict else []),
         str(taskdir),str(meta),str(receipt),
         "--",sys.executable,str(fake),mode]
    p=subprocess.run(cmd,cwd=canonical,check=False,text=True,capture_output=True,timeout=45,env=env)
    if not receipt.is_file():
        raise AssertionError("Canonical producer did not emit receipt; exit="+str(p.returncode))
    r=json.loads(receipt.read_text())
    obs=r["observation"]
    actor=task_actor_binding("nvidia/nemotron-3-ultra-550b-a55b:free","none",taskdir)
    # This fixture is definitively NOT the R4 configured actor and MUST NOT
    # be promoted by our independent screen.
    screen=screen_receipt(actor,r)
    if screen["state"]!="EVIDENCE_HOLD":
        raise AssertionError("Fixture falsely promoted as real native actor")
    expected_verifier=name in ("positive","side-effect")
    expected_success=expected_verifier and not (strict and name=="side-effect")
    if p.returncode!=(0 if expected_success else 1):
        raise AssertionError("Canonical candidate return code drift "+name+" strict="+str(strict))
    if obs.get("success") is not expected_success:
        raise AssertionError("Canonical completion/scope verdict drift "+name+" strict="+str(strict))
    if obs.get("verifier_exit_code")!=(0 if expected_verifier else 1):
        raise AssertionError("Original independent task verifier drift "+name)
    if obs.get("candidate_exit_code")!=0:
        raise AssertionError("Fixture command execution mismatch")
    if strict and name=="side-effect" and (
        obs.get("failure_class")!="candidate-scope-violation"
        or obs.get("termination_class")!="execution-error"):
        raise AssertionError("Strict wrong-path edit not independently rejected")
    # Corrected runner snapshots candidate state BEFORE verifier bytecode.
    expected_changed=expected_verifier
    if obs.get("state_changed") is not expected_changed:
        raise AssertionError("Fixture state diff mismatch scenario="+name+" observed="+str(obs.get("state_changed"))+" expected="+str(expected_changed)+" actor_rc="+str(obs.get("candidate_exit_code"))+" verifier="+str(obs.get("verifier_exit_code")))
    return {"scenario":name,"strict_scope":strict,
        "canonical_task_verifier_pass":obs["verifier_exit_code"]==0,
        "canonical_completion_accepted":obs["success"],
        "canonical_verifier_success":obs["success"],
        "canonical_verifier_exit":obs["verifier_exit_code"],
        "canonical_runner_exit":p.returncode,
        "actor_binding_screen":screen["state"],
        "worktree_scope_assertion":("VERIFIER_PYC_EXCLUDED_FROM_CANDIDATE" if verifier_bytecode else
             "STRICT_UNAUTHORIZED_WRITE_REJECTED" if strict and name=="side-effect" else
             "ORIGINAL_ORACLE_ALONE_DOES_NOT_CHECK_SCOPE" if name=="side-effect" else "NOT_EVALUATED"),
        "model_calls":0,"provider_requests":0,"state_changed_observed":obs.get("state_changed"),"verifier_bytecode_writes_permitted":verifier_bytecode}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--canonical",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    canonical=args.canonical.resolve(strict=True)
    sha=subprocess.check_output(["git","-C",str(canonical),"rev-parse","HEAD"],text=True).strip()
    if sha!=RUNNER_REV:raise SystemExit("Canonical runner source pin mismatch")
    subjectsha=subprocess.check_output(["git","-C",str(SRC),"rev-parse","HEAD"],text=True).strip()
    with tempfile.TemporaryDirectory(prefix="r4-canonical-wire-") as tmp:
        path=Path(tmp)
        rows=[one_case(canonical,path,subjectsha,name)
              for name in ("positive","negative","side-effect")]
        rows.append(one_case(canonical,path,subjectsha,"negative-bytecode-control",verifier_bytecode=True))
        rows.append(one_case(canonical,path,subjectsha,"positive",strict=True))
        rows.append(one_case(canonical,path,subjectsha,"negative",strict=True))
        rows.append(one_case(canonical,path,subjectsha,"side-effect",strict=True))
    summary={"schema":"r4-canonical-producer-real-subprocess-fixture-v1",
             "source_sha":subjectsha,"canonical_sha":sha,"task":TASK,
             "scope":"PUBLIC_NO_MODEL_DETERMINISTIC_PROCESS_NOT_ACTOR_QUALIFICATION",
             "cases":rows,"run_count":len(rows),"model_calls":0,
             "scope_finding":"Original task verifier validates correctness only; corrected strict canonical runner separately rejects unrelated modifications to docs/RETRY.md even when the verifier passes.",
             "measurement_finding":"Corrected canonical runner snapshots candidate file effects BEFORE verifier; verifier pycache never becomes candidate state_changed.",
             "no_secret_or_network_used":True}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n")
    print(json.dumps({"state":"PASS_NATIVE_CANONICAL_PRODUCER_SOURCE_FIXTURES",
        "cases":len(rows),"observed_successes":sum(x["canonical_verifier_success"] for x in rows),
        "model_calls":0,"scope_gap_observed":True,
        "strict_scope_rejected_unauthorized":rows[-1]["canonical_completion_accepted"] is False,
        "verifier_pyc_false_positive_prevented":rows[3]["state_changed_observed"] is False},sort_keys=True))
    return 0
if __name__=="__main__":raise SystemExit(main())
