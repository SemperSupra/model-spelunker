#!/usr/bin/env python3
"""R4 one-task OpenRouter credential/actor phases in separate OS processes.

Only the *mint* and *cleanup* processes receive the management key. The actor
process is invoked in a different GitHub Actions step, after mint has exited.
This narrows process-lifetime exposure; it does NOT prove same-UID kernel isolation.
"""
from __future__ import annotations
import argparse,importlib.util,json,os,re,subprocess,sys
from pathlib import Path
from trusted_gate import (MGMT,MODEL,TASK,Boundary,_admit_sources,
                          _check_created,_child_env,plan)

def load(path:Path,name:str):
    if not path.is_file() or path.is_symlink():raise Boundary("DONOR_MISSING")
    spec=importlib.util.spec_from_file_location(name,path)
    if spec is None or spec.loader is None:raise Boundary("DONOR_UNREADABLE")
    obj=importlib.util.module_from_spec(spec);spec.loader.exec_module(obj)
    return obj

def admitted():
    if os.getenv("GITHUB_REF")!="refs/heads/main" or os.getenv("GITHUB_RUN_ATTEMPT")!="1":
        raise Boundary("TRUSTED_MAIN_FIRST_ATTEMPT_REQUIRED")

def state_paths(temp:Path):
    return {"receipt":temp/"r4-child-state-private.json",
            "child":temp/"r4-inference-private.key",
            "allowlist":temp/"r4-child-final-allowlisted.json",
            "actor":temp/"r4-actor-phase-allowlisted.json"}

def sanitized_write(path:Path,data:dict):
    with path.open("x",encoding="utf-8") as file:
        json.dump(data,file,sort_keys=True,indent=2,ensure_ascii=False)
        file.write("\n")

def preflight(args,read_module=None)->dict:
    """Read-only trusted management credential check, NO child key or inference.

    A management key can read the key inventory, but does not confer an
    inference API key or prove the account's free daily quota, shared lease,
    reset window, or per-request wire headroom.
    """
    admitted()
    manager=os.environ.get(MGMT,"")
    if not manager:
        raise Boundary("MANAGEMENT_KEY_MISSING")
    _admit_sources(args.subject,args.canonical,args.donor,args.preflight,args.expected_subject_sha)
    p=plan(args.run_id)
    if args.temporary.is_symlink():
        raise Boundary("TEMP_ROOT_SYMLINK")
    args.temporary.mkdir(parents=True,exist_ok=True)
    file=args.temporary/"r4-management-preflight-allowlisted.json"
    if file.exists() or file.is_symlink():
        raise Boundary("PREFLIGHT_ALREADY_RECORDED")
    reader=read_module or load(args.preflight/"prototype/sidecar/ops/openrouter_management_preflight.py","r4_readonly_preflight")
    result=reader.build_report(manager,p["key_name"])
    if not isinstance(result,dict) or result.get("status")!="PASS" or result.get("management_credential_present") is not True:
        raise Boundary("MANAGEMENT_READ_ONLY_RESULT_UNVERIFIED")
    matches=result.get("matching_keys")
    if not isinstance(matches,list):
        raise Boundary("MANAGEMENT_MATCHING_KEYS_UNOBSERVED")
    # Only an allowlisted, count-based record may leave the protected step.
    # Do NOT persist any key hash, name, label, account id, or raw provider reply.
    output={
        "schema":"r4-management-readonly-preflight-v1",
        "run_id":p["run_id"],
        "state":"READ_ONLY_PREFLIGHT_PASS" if not matches else "EXISTING_KEY_RECONCILE",
        "matching_key_count":len(matches),
        "management_authenticated_read_only":True,
        "management_write_scope":"UNOBSERVED",
        "account_free_daily_usage":"UNOBSERVED",
        "accessible_inference_key":"UNOBSERVED",
        "shared_quota_lease":"NOT_RESERVED",
        "mutation_performed":False,
        "secret_emitted":False,
    }
    sanitized_write(file,output)
    return output

def mint(args,key_module=None,read_module=None,quota_release=None)->dict:
    """Management-key process: no create before independent quota admission."""
    admitted()
    # There is no live AD #20 shared-lease / wire-permit issuer on this tool
    # surface. A synthetic callback exists ONLY for offline fault-injection
    # tests; production main() cannot supply one. Until an actual authenticated
    # owner adapter is qualified, every live mint attempt must HOLD here.
    if quota_release is None or quota_release(args.run_id) is not True:
        raise Boundary("AD20_SHARED_QUOTA_LEASE_REQUIRED_BEFORE_KEY_MINT")
    manager=os.environ.get(MGMT,"")
    if not manager:raise Boundary("MANAGEMENT_KEY_MISSING")
    _admit_sources(args.subject,args.canonical,args.donor,args.preflight,args.expected_subject_sha)
    p=plan(args.run_id)
    module=key_module or load(args.donor/"prototype/sidecar/ops/openrouter_disposable_key.py","r4_mint_key")
    reader=read_module or load(args.preflight/"prototype/sidecar/ops/openrouter_management_preflight.py","r4_preflight")
    if args.temporary.is_symlink():raise Boundary("TEMP_ROOT_SYMLINK")
    args.temporary.mkdir(parents=True,exist_ok=True)
    files=state_paths(args.temporary)
    if any(f.exists() or f.is_symlink() for f in files.values()):
        raise Boundary("EXISTING_CAMPAIGN_STATE")
    # Read-only management API donor lists all keys before declaring absence.
    report=reader.build_report(manager,p["key_name"])
    if report.get("status")!="PASS" or report.get("matching_keys")!=[]:
        raise Boundary("MANAGEMENT_PREFLIGHT_CONFLICT_OR_UNKNOWN")
    receipt=module.mint_once(management_key=manager,run_id=p["run_id"],
        receipt_path=files["receipt"],child_key_path=files["child"],
        lifetime_minutes=p["lifetime_minutes"],limit_usd=p["cap_usd"])
    _check_created(receipt,files["child"])
    # Files remain strictly local to the same selfhosted job, never uploaded.
    return {"state":"CHILD_MINTED_VERIFIED","run_id":p["run_id"],
            "model":MODEL,"task":TASK,"limit_usd":p["cap_usd"],
            "secret_emitted":False}

def actor(args,invoke=None)->dict:
    """Child-only process: NO management key, no key creation or admin API."""
    admitted()
    workcell_commit=os.environ.get("GITHUB_SHA","")
    if not re.fullmatch(r"[a-f0-9]{40}",workcell_commit):
        raise Boundary("PROTECTED_GITHUB_WORKCELL_COMMIT_UNOBSERVED")
    if os.environ.get(MGMT):
        raise Boundary("MANAGEMENT_KEY_PRESENT_IN_ACTOR_STEP")
    _admit_sources(args.subject,args.canonical,args.donor,args.preflight,args.expected_subject_sha)
    files=state_paths(args.temporary)
    if not files["receipt"].is_file() or not files["child"].is_file():
        raise Boundary("CHILD_HANDOFF_ABSENT")
    source=json.loads(files["receipt"].read_text(encoding="utf-8"))
    _check_created(source,files["child"])
    child_secret=files["child"].read_text(encoding="utf-8").strip()
    env=_child_env(child_secret)
    del child_secret
    cmd=[sys.executable,str(args.subject/"qualification/local_pro_r4/live_screen.py"),
        "--canonical",str(args.canonical),"--task",TASK,"--model",MODEL,
        "--native-python",str(args.native_python),
        "--workcell-commit",workcell_commit,
        "--output",str(args.temporary/"r4-interview")]
    try:
        if invoke is None:
            # stderr/stdout may contain native provider diagnostics: never emit
            # raw bytes, stdout, stderr or private env in GitHub logs/artifacts.
            p=subprocess.run(cmd,cwd=args.subject,env=env,capture_output=True,
                             timeout=190,check=False)
        else:
            p=invoke(cmd,args.subject,env)
        process_status=getattr(p,"returncode",None)
        path=args.temporary/"r4-interview/summary.json"
        if path.is_file():
            observed=json.loads(path.read_text(encoding="utf-8"))
            status=observed.get("status","UNOBSERVED")
            cases=len(observed.get("case_results") or [])
            model_calls=observed.get("observed_model_call_starts","UNOBSERVED")
        else:
            status="NO_SUMMARY_CENSORED";cases=0;model_calls="UNOBSERVED"
        if status=="SCREEN_COMPLETE" and (process_status!=0 or cases!=2 or
                type(model_calls) is not int or not 1<=model_calls<=8):
            status="EVIDENCE_CONFLICT_HOLD"
        result={"schema":"r4-first-actor-phase-v1","run_id":plan(args.run_id)["run_id"],
                "status":status,"cases":cases,"model_calls":model_calls,
                "candidate_exit_code":process_status,"management_key_present":False}
    except Exception as exc:
        result={"schema":"r4-first-actor-phase-v1","run_id":plan(args.run_id)["run_id"],
                "status":"ACTOR_ERROR_CENSORED","error_type":type(exc).__name__,
                "management_key_present":False}
    sanitized_write(files["actor"],result)
    return result

def cleanup(args,key_module=None)->dict:
    """Management-key process runs with if: always() in a separate Actions step."""
    admitted()
    p=plan(args.run_id)
    temp=args.temporary
    if temp.is_symlink():raise Boundary("TEMP_ROOT_SYMLINK")
    temp.mkdir(parents=True,exist_ok=True)
    files=state_paths(temp)
    result={"schema":"r4-first-key-cleanup-v1","run_id":p["run_id"],
            "state":"NOT_MINTED","secret_emitted":False}
    manager=os.environ.get(MGMT,"")
    key_record=files["receipt"]
    try:
        if key_record.exists():
            private=json.loads(key_record.read_text(encoding="utf-8"))
            digest=private.get("key_hash")
            if not isinstance(digest,str) or not re.fullmatch(r"[a-f0-9]{64}",digest):
                result["state"]="UNKNOWN_CREATE_NO_HASH"
            elif not manager:
                result["state"]="CLEANUP_AUTHORITY_MISSING"
            else:
                _admit_sources(args.subject,args.canonical,args.donor,args.preflight,args.expected_subject_sha)
                module=key_module or load(args.donor/"prototype/sidecar/ops/openrouter_disposable_key.py","r4_cleanup_key")
                # No inferred success from PATCH response alone; independent
                # GET must match the exact hash and disabled=true.
                module.disable_key(management_key=manager,receipt_path=key_record)
                got=module.inspect_key(management_key=manager,receipt_path=key_record)
                result["state"]="DISABLED_VERIFIED" if got.get("hash")==digest and got.get("disabled") is True else "DISABLE_UNVERIFIED"
                if result["state"]=="DISABLED_VERIFIED":result["key_hash"]=digest
        elif files["child"].exists():
            result["state"]="ORPHAN_CHILD_WITHOUT_RECEIPT"
    except Exception as exc:
        result["state"]="CLEANUP_ERROR"
        result["error_type"]=type(exc).__name__
    finally:
        # Even if provider cleanup fails, local inference-key file is removed.
        # The provider-side expiry/spend cap remains the fallback, not proof.
        files["child"].unlink(missing_ok=True)
        key_record.unlink(missing_ok=True)
        if files["allowlist"].exists():
            # Never silently clobber a prior cleaned state on repeated runs.
            raise Boundary("CLEANUP_ALREADY_RECORDED")
        sanitized_write(files["allowlist"],result)
    return result

def main()->int:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("phase",choices=["preflight","mint","actor","cleanup"])
    ap.add_argument("--run-id",required=True)
    ap.add_argument("--subject",type=Path,required=True)
    ap.add_argument("--canonical",type=Path,required=True)
    ap.add_argument("--donor",type=Path,required=True)
    ap.add_argument("--preflight",type=Path,required=True)
    ap.add_argument("--expected-subject-sha",required=True)
    ap.add_argument("--native-python",type=Path,required=True)
    ap.add_argument("--temporary",type=Path,required=True)
    args=ap.parse_args()
    args.subject=args.subject.resolve();args.canonical=args.canonical.resolve()
    args.donor=args.donor.resolve();args.preflight=args.preflight.resolve()
    args.temporary=args.temporary.absolute();args.native_python=args.native_python.absolute()
    try:
        if args.phase=="preflight":result=preflight(args)
        elif args.phase=="mint":result=mint(args)
        elif args.phase=="actor":result=actor(args)
        else:result=cleanup(args)
        print(json.dumps({"phase":args.phase,"state":result.get("state",result.get("status")),
            "secret_emitted":False},sort_keys=True))
        if args.phase=="preflight":return 0 if result["state"] in ("READ_ONLY_PREFLIGHT_PASS","EXISTING_KEY_RECONCILE") else 2
        if args.phase=="mint":return 0 if result["state"]=="CHILD_MINTED_VERIFIED" else 2
        if args.phase=="actor":return 0 if result["status"]=="SCREEN_COMPLETE" else 2
        return 0 if result["state"] in ("DISABLED_VERIFIED","NOT_MINTED") else 2
    except Exception as exc:
        print(json.dumps({"phase":args.phase,"state":"HOLD",
             "reason_type":type(exc).__name__,"secret_emitted":False},sort_keys=True))
        return 2
if __name__=="__main__":raise SystemExit(main())
