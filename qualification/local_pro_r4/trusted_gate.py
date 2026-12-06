#!/usr/bin/env python3
"""Trusted same-run OpenRouter disposable-key handoff for one R4 interview.

This file is source-only on public PRs. --execute requires the explicitly
admitted Agent Dispatch environment; source publication alone does no mutation.
Management key MUST never be projected into the inference child.
"""
from __future__ import annotations
import argparse,datetime as dt,importlib.util,json,os,re,stat,subprocess,sys
from pathlib import Path
from typing import Any

MGMT="OPENROUTER_MANAGEMENT_KEY"
MODEL="nvidia/nemotron-3-ultra-550b-a55b:free"
TASK="boundary-bugfix-v0"
DONOR_KEY_SHA="7167eaadd2937e3b9b80e03a8c04ffb2da2a09c5"
DONOR_READ_SHA="c7596240def36793e3b574ffdb7a41c5f2bb1b1c"
CANONICAL_SHA="fecb431cd156b7749570f5788ddb4f900137ab42"
CHILD_LIFETIME_MIN=20
CHILD_SPEND_USD=0.01
_ALLOWED_ENV=("PATH","HOME","LANG","LC_ALL","TMPDIR","SSL_CERT_FILE","SSL_CERT_DIR")
class Boundary(RuntimeError):pass

def state_ref(run_id:str)->str:
    if not re.fullmatch(r"[0-9]{5,20}",run_id):raise Boundary("BAD_RUN_ID")
    return "r4-"+run_id

def plan(run_id:str)->dict[str,Any]:
    run=state_ref(run_id)
    return {"schema":"r4-openrouter-one-actor-plan-v1",
            "run_id":run,"key_name":"jules-qual-"+run,
            "model":MODEL,"task":TASK,"preparations":["none","source-index"],
            "lifetime_minutes":CHILD_LIFETIME_MIN,"cap_usd":CHILD_SPEND_USD,
            "max_logical_model_rounds":8,
            "management_key_in_actor":False,
            "source_gate":"TRUSTED_MAIN_ONLY","status":"PLAN_ONLY"}

def _load(path:Path,name:str):
    if not path.is_file() or path.is_symlink():raise Boundary("DONOR_SOURCE_MISSING")
    spec=importlib.util.spec_from_file_location(name,path)
    if spec is None or spec.loader is None:raise Boundary("DONOR_IMPORT_UNAVAILABLE")
    obj=importlib.util.module_from_spec(spec);spec.loader.exec_module(obj)
    return obj

def _admit_sources(subject:Path,canonical:Path,donor:Path,preflight:Path,expected_subject:str):
    refs=((subject,expected_subject),(canonical,CANONICAL_SHA),
          (donor,DONOR_KEY_SHA),(preflight,DONOR_READ_SHA))
    for root,revision in refs:
        sha=subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],
                text=True,stderr=subprocess.DEVNULL).strip()
        if sha!=revision:raise Boundary("SOURCE_IDENTITY_DRIFT")
    paths=((subject,"qualification/local_pro_r4/live_screen.py"),
           (canonical,"qualification/run_task.py"),
           (donor,"prototype/sidecar/ops/openrouter_disposable_key.py"),
           (preflight,"prototype/sidecar/ops/openrouter_management_preflight.py"))
    for root,rel in paths:
        b=(root/rel).read_bytes()
        original=subprocess.check_output(["git","-C",str(root),"cat-file","blob","HEAD:"+rel],
                                         stderr=subprocess.DEVNULL)
        if b!=original:raise Boundary("SOURCE_BYTES_DRIFT")

def _child_env(key:str)->dict[str,str]:
    if not key or not key.startswith("sk-or-"):raise Boundary("INVALID_INFERENCE_KEY")
    result={name:os.environ[name] for name in _ALLOWED_ENV if name in os.environ}
    result["OPENROUTER_API_KEY"]=key
    result["PYTHONDONTWRITEBYTECODE"]="1"
    if MGMT in result or any(name in result for name in
       ("GITHUB_TOKEN","GH_TOKEN","OPENAI_API_KEY","DEEPSEEK_API_KEY")):
        raise Boundary("CHILD_AUTHORITY_LEAK")
    return result

def _check_created(receipt:dict,secret_path:Path)->str:
    value=receipt.get("key_hash")
    if not isinstance(value,str) or not re.fullmatch("[a-f0-9]{64}",value):
        raise Boundary("CREATED_KEY_HASH_INVALID")
    metadata=receipt.get("metadata") or {}
    if metadata.get("disabled") is not False:raise Boundary("CHILD_ALREADY_DISABLED")
    if type(metadata.get("limit")) not in (int,float) or metadata["limit"]!=CHILD_SPEND_USD:
        raise Boundary("CHILD_CAP_NOT_ESTABLISHED")
    expires=metadata.get("expires_at")
    if not isinstance(expires,str):raise Boundary("CHILD_EXPIRATION_UNOBSERVED")
    try:
        until=dt.datetime.fromisoformat(expires.replace("Z","+00:00"))
        delta=(until-dt.datetime.now(dt.timezone.utc)).total_seconds()
    except (ValueError,TypeError):
        raise Boundary("CHILD_EXPIRATION_INVALID") from None
    if not 0<delta<=CHILD_LIFETIME_MIN*60+30:raise Boundary("CHILD_EXPIRATION_OUTSIDE_ENVELOPE")
    if not secret_path.is_file() or secret_path.is_symlink():
        raise Boundary("CHILD_SECRET_NOT_FILE")
    if stat.S_IMODE(secret_path.stat().st_mode)!=0o600:
        raise Boundary("CHILD_SECRET_MODE_UNSAFE")
    return value

def execute(*,run_id:str,subject:Path,canonical:Path,donor:Path,preflight:Path,
            expected_subject:str,native_python:Path,temporary:Path,
            key_module=None,read_module=None,invoke=None)->dict:
    # Live only from an already-authorized same-run private workcell.
    p=plan(run_id)
    if os.getenv("GITHUB_REF")!="refs/heads/main" or os.getenv("GITHUB_RUN_ATTEMPT")!="1":
        raise Boundary("TRUSTED_MAIN_FIRST_ATTEMPT_REQUIRED")
    key=os.environ.get(MGMT,"")
    if not key:raise Boundary("MANAGEMENT_KEY_MISSING")
    _admit_sources(subject,canonical,donor,preflight,expected_subject)
    module=key_module or _load(donor/"prototype/sidecar/ops/openrouter_disposable_key.py","r4_donor_key")
    reader=read_module or _load(preflight/"prototype/sidecar/ops/openrouter_management_preflight.py","r4_donor_read")
    # Each step must be safe if the provider returned a consumed run name
    # or the previous attempt was ambiguous: never create again.
    report=reader.build_report(key,p["key_name"])
    if report.get("status")!="PASS" or report.get("matching_keys")!=[]:
        raise Boundary("PREFLIGHT_HOLD_EXISTING_OR_UNKNOWN")
    temporary.mkdir(parents=True,exist_ok=True)
    private_state=temporary/"r4-child-state-private.json"
    private_child=temporary/"r4-inference-private.key"
    if private_state.exists() or private_child.exists():raise Boundary("CHILD_CLAIM_ALREADY_EXISTS")
    sanitized=temporary/"r4-child-final-allowlisted.json"
    cleanup={"schema":"r4-cleanup-v1","run_id":p["run_id"],
             "cleanup":"NOT_MINTED","no_secret_captured":True}
    outcome={"schema":"r4-hosted-actor-result-v1","run_id":p["run_id"],
             "status":"UNKNOWN","model":MODEL,"task":TASK,
             "candidate_key_cap_usd":CHILD_SPEND_USD,"interview_started":False}
    key_hash=None
    process=None
    try:
        received=module.mint_once(management_key=key,run_id=p["run_id"],
                 receipt_path=private_state,child_key_path=private_child,
                 lifetime_minutes=CHILD_LIFETIME_MIN,limit_usd=CHILD_SPEND_USD)
        key_hash=_check_created(received,private_child)
        child_secret=private_child.read_text(encoding="utf-8").strip()
        env=_child_env(child_secret)
        del child_secret
        cmd=[sys.executable,str(subject/"qualification/local_pro_r4/live_screen.py"),
             "--canonical",str(canonical),"--task",TASK,"--model",MODEL,
             "--native-python",str(native_python),
             "--output",str(temporary/"r4-interview")]
        outcome["interview_started"]=True
        if invoke is None:
            # No shell and no secret-bearing parent environment; no process
            # inherited management authority. Child stdout remains in memory.
            process=subprocess.run(cmd,cwd=subject,env=env,capture_output=True,
                                   timeout=190,check=False)
        else:
            process=invoke(cmd,subject,env)
        del env
        summary=temporary/"r4-interview/summary.json"
        if summary.exists():
            obj=json.loads(summary.read_text(encoding="utf-8"))
            outcome["status"]=obj.get("status","UNKNOWN")
            outcome["observed_model_calls"]=obj.get("observed_model_call_starts","UNOBSERVED")
            outcome["cases"]=len(obj.get("case_results") or [])
        else:
            outcome["status"]="NO_TASK_SUMMARY_CENSORED"
        outcome["actor_exit_code"]=process.returncode
    except Exception as exc:
        # Never persist raw exceptions: transport bodies can contain secrets.
        outcome["status"]="BOUNDARY_OR_EXECUTION_HOLD"
        outcome["failure_type"]=type(exc).__name__
    finally:
        if key_hash is None and private_state.exists():
            try:
                old=json.loads(private_state.read_text(encoding="utf-8"))
                val=old.get("key_hash")
                if isinstance(val,str) and re.fullmatch("[a-f0-9]{64}",val):key_hash=val
            except (OSError,ValueError,TypeError):pass
        if key_hash is not None:
            try:
                module.disable_key(management_key=key,receipt_path=private_state)
                observed=module.inspect_key(management_key=key,receipt_path=private_state)
                if observed.get("hash")==key_hash and observed.get("disabled") is True:
                    cleanup["cleanup"]="DISABLED_VERIFIED"
                    cleanup["key_hash"]=key_hash
                else:cleanup["cleanup"]="DISABLE_UNVERIFIED"
            except Exception:
                cleanup["cleanup"]="DISABLE_OR_INSPECTION_ERROR"
        elif private_state.exists():
            cleanup["cleanup"]="UNKNOWN_CREATE_NO_HASH"
        private_child.unlink(missing_ok=True)
        private_state.unlink(missing_ok=True)
        sanitized.write_text(json.dumps(cleanup,sort_keys=True,indent=2)+"\n",encoding="utf-8")
        outcome["cleanup"]=cleanup["cleanup"]
        (temporary/"r4-trusted-summary.json").write_text(json.dumps(outcome,sort_keys=True,indent=2)+"\n")
    return outcome

def main()->int:
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--execute",action="store_true")
    a.add_argument("--run-id",required=True)
    a.add_argument("--subject",required=True,type=Path)
    a.add_argument("--canonical",required=True,type=Path)
    a.add_argument("--donor",required=True,type=Path)
    a.add_argument("--preflight",required=True,type=Path)
    a.add_argument("--expected-subject-sha",required=True)
    a.add_argument("--native-python",required=True,type=Path)
    a.add_argument("--temporary",required=True,type=Path)
    args=a.parse_args()
    if not args.execute:
        print(json.dumps(plan(args.run_id),sort_keys=True))
        return 0
    try:
        outcome=execute(run_id=args.run_id,subject=args.subject.resolve(),
          canonical=args.canonical.resolve(),donor=args.donor.resolve(),
          preflight=args.preflight.resolve(),expected_subject=args.expected_subject_sha,
          native_python=args.native_python.resolve(),temporary=args.temporary.resolve())
        print(json.dumps({"status":outcome["status"],"cleanup":outcome["cleanup"],
           "interview_started":outcome["interview_started"],
           "model":MODEL,"task":TASK},sort_keys=True))
        return 0 if outcome["status"]=="SCREEN_COMPLETE" and outcome["cleanup"]=="DISABLED_VERIFIED" else 2
    except Exception as exc:
        print(json.dumps({"status":"HOLD","reason_type":type(exc).__name__},sort_keys=True))
        return 2
if __name__=="__main__":raise SystemExit(main())
