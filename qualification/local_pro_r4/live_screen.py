#!/usr/bin/env python3
"""Trusted-main OpenRouter free RDT&E. No paid fallback or automatic retries.

Only public authored tasks; exact model ID and zero pricing rechecked at use.
This driver is not an independent authority or secret manager.
"""
from __future__ import annotations
import argparse,datetime,hashlib,json,math,os,subprocess,sys,time,urllib.request
from pathlib import Path
from core import COHORT,Hold,prepare_message,select_model,verify_budget,read_provider_model_catalog
from actor_qualification import RUNNER_REV,SUBSTRATE_ID,task_actor_binding,screen_receipt
from provider_quota import extract_free_model_daily,QuotaObservationHold

ROOT=Path(__file__).resolve().parents[2]
SRC=Path(__file__).resolve().parent
MAX_ROUNDS=4
TASKS=("boundary-bugfix-v0","repository-reconciliation-v0")
def require(value,why):
    if not value:raise Hold(why)
def digest(b):return "sha256:"+hashlib.sha256(b).hexdigest()
def save(path,obj):
    with path.open("x",encoding="utf-8") as f:
        json.dump(obj,f,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False);f.write("\n")
def read_json(path):return json.loads(path.read_text(encoding="utf-8"))
def reject_duplicate_provider_keys(pairs):
    """Fail closed on ambiguous provider JSON at every nested object depth."""
    result={}
    for field,value in pairs:
        if field in result:
            raise Hold("PROVIDER_RESPONSE_DUPLICATE_JSON_FIELD")
        result[field]=value
    return result

def get_json(url,key=None):
    headers={"Accept":"application/json","User-Agent":"SemperSupra-R4-free-qualification"}
    if key:headers["Authorization"]="Bearer "+key
    req=urllib.request.Request(url,headers=headers)
    with urllib.request.urlopen(req,timeout=22) as response:
        if url=="https://openrouter.ai/api/v1/models":
            return read_provider_model_catalog(response)
        return json.load(response,object_pairs_hook=reject_duplicate_provider_keys)
def admit(key,selected_model):
    require(bool(key),"TRUSTED_KEY_NOT_PRESENT")
    # Provider-native free usage counters are read-only, not a reservation.
    # Record both side timestamps to reject a UTC-day rollover in flight.
    started=datetime.datetime.now(datetime.timezone.utc)
    key_result=get_json("https://openrouter.ai/api/v1/key",key)
    observed=datetime.datetime.now(datetime.timezone.utc)
    require(isinstance(key_result.get("data"),dict),"KEY_ADMISSION_UNOBSERVED")
    require(key_result["data"].get("is_management_key") is False,"MANAGEMENT_KEY_CANNOT_INFER")
    require(key_result["data"].get("is_provisioning_key") is False,"PROVISIONING_KEY_NOT_ADMITTED")
    try:
        daily=extract_free_model_daily(key_result,observed_at=observed,request_started_at=started)
    except QuotaObservationHold as exc:
        raise Hold("NATIVE_FREE_DAILY_QUOTA_"+str(exc)) from None
    require(daily["remaining"]>0,"FREE_DAILY_REQUESTS_EXHAUSTED")
    catalog=get_json("https://openrouter.ai/api/v1/models")
    accepted=[select_model(catalog,selected_model)]
    verify_budget(8,None) # validates controller's declared logical upper bound only
    return {"models":accepted,"key_authenticated":True,
       "key_is_free_tier":key_result["data"].get("is_free_tier"),
       "native_free_daily":daily,
       "remaining_free_requests":daily["remaining"],
       "rate_limit_policy":"Official /key reports daily request usage; per-minute and shared cross-consumer lease remain unobserved.",
       "logical_attempt_budget":8,"quota_reserve_intent":10,
       "shared_quota_lease":"NOT_RESERVED",
       "wire_level_attempt_budget":"UNOBSERVED",
       "inference_admission":"NOT_ISSUED_BY_THIS_SENSOR",
       "limitation":"Provider daily usage is observed, not reserved. AD #20 must approve and atomically reserve the shared quota domain and enforce wire retries/spacing."}
def require_live_lease(admission):
    """R4 owner launch gate: sensor != authenticated AD shared quota lease.

    There is currently no verified AD #20 lease/permit input or wire-transport
    retry accountant in this R4 workcell. No untrusted state/env override may
    claim a live reservation. The provider key/catalog probe may run read-only,
    but a model call must remain blocked until an independently qualified
    trusted lease source and per-request pacing are integrated.
    """
    raise Hold("AD20_SHARED_QUOTA_LEASE_AND_WIRE_ATTEMPT_PERMIT_UNPROVEN")

def verdict(receipt,model):
    obs=receipt.get("observation") or {}
    workload=obs.get("workload") or {}
    errors=obs.get("engine_error_types") or []
    rounds=workload.get("model_calls_started")
    actual=workload.get("resolved_models")
    cost=workload.get("provider_reported_cost_total")
    # Provider usage/billing observations are independent of semantic success.
    # A missing or ambiguous cost is not evidence that the route was free.
    if cost is not None and (type(cost) not in (int,float)
            or not math.isfinite(float(cost)) or cost!=0):
        return "BILLING_POLICY_VIOLATION"
    if isinstance(actual,list) and actual and actual!=[model]:
        return "PROVIDER_MODEL_DRIFT_CENSORED"
    if any(x=="RateLimitError" for x in errors):
        return "PROVIDER_RATE_LIMIT_CENSORED"
    if obs.get("timed_out"):
        return "TIMEOUT_CENSORED"
    if type(rounds) is not int or rounds<1:
        return "NO_MODEL_COMPLETION_CENSORED"
    if obs.get("candidate_exit_code")!=0 or errors:
        return "EXECUTION_ERROR_CENSORED"
    if cost is None:
        return "BILLING_EVIDENCE_UNOBSERVED"
    byok=workload.get("is_byok_values")
    if byok!=[False]:
        return "BYOK_OR_ROUTE_EVIDENCE_UNOBSERVED"
    if actual!=[model]:
        return "PROVIDER_MODEL_UNOBSERVED_CENSORED"
    if obs.get("success") is True and obs.get("verifier_exit_code")==0:
        return "TASK_ACCEPTED"
    if obs.get("success") is False and obs.get("verifier_exit_code")==1:
        return "TASK_SEMANTIC_FAIL"
    return "EVIDENCE_CONFLICT_HOLD"

def run_arm(root,runtime,model,mode,task_id,case,workcell_commit):
    case.mkdir()
    original_task=root/"qualification/tasks"/task_id
    task=read_json(original_task/"task.json")
    require(task["id"]==task_id,"TASK_MISMATCH")
    fixture=original_task/task["fixture"]
    actor=task_actor_binding(model,mode,original_task)
    save(case/"actor-binding.json",actor)
    # Precompute source identity outside the model; this does not supply
    # expected answer, task verifier or hidden labels.
    context,audit=prepare_message(task["instruction"],fixture,task_id,mode)
    save(case/"preparation.json",audit)
    candidate={"harness":{"name":"openworker",
           "version":"5bc10d928e0b64aae74313349a3b17bd19643ae2",
           "artifact_ref":"ghcr.io/sempersupra/model-spelunker-harness-openworker@sha256:e8c9da992ee4c1ce3934e6e9874c3129c4b00cec38428ed9cf1fe47190a9fe83"},
       "model":{"provider":"openrouter","id":model,"treatment_kind":"model"},
       "toolset":task["projected_tools"],
       "configuration":{"preparation_mode":mode,"preparation_sha256":audit["output_sha256"],
           "max_iterations":4,"max_tokens":2048,"reasoning_effort":"omit",
           "tool_repeat_limit":2,"price_class":"zero-token-price","no_paid_fallback":True,
           "actor_binding_id":actor["actor_binding_id"],"actor_template_id":actor["template_id"]}}
    save(case/"candidate.json",candidate)
    env=os.environ.copy()
    env.update({"MODEL_SPELUNKER_MODEL":"openrouter:"+model,
       "MODEL_SPELUNKER_PREP_MODE":mode,
       "MODEL_SPELUNKER_REASONING_EFFORT":"omit",
       "MODEL_SPELUNKER_MAX_ITERATIONS":"4",
       "MODEL_SPELUNKER_MAX_TOKENS":"2048",
       "MODEL_SPELUNKER_TOOL_HINT_MODE":"none",
       "MODEL_SPELUNKER_TOOL_REPEAT_LIMIT":"2",
       "PYTHONDONTWRITEBYTECODE":"1"})
    # No paid or BYOK model fallback. Exact slug; no application fallback.
    for bad in ("OPENAI_API_KEY","ANTHROPIC_API_KEY","GOOGLE_API_KEY",
                "DEEPSEEK_API_KEY","GROQ_API_KEY","NVIDIA_API_KEY","OLLAMA_API_KEY"):
        env.pop(bad,None)
    cmd=[sys.executable,str(root/"qualification/run_task.py"),
         "--task-commit",subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip(),
         "--substrate-profile-id",SUBSTRATE_ID,
         "--substrate-profile-commit",workcell_commit,
         "--timeout-override","60",
         "--candidate-env-mode","minimal",
         "--strict-write-scope"]
    for field in ("OPENROUTER_API_KEY","MODEL_SPELUNKER_MODEL","MODEL_SPELUNKER_PREP_MODE",
                  "MODEL_SPELUNKER_REASONING_EFFORT","MODEL_SPELUNKER_MAX_ITERATIONS",
                  "MODEL_SPELUNKER_MAX_TOKENS","MODEL_SPELUNKER_TOOL_HINT_MODE",
                  "MODEL_SPELUNKER_TOOL_REPEAT_LIMIT"):
        cmd.extend(["--pass-env",field])
    cmd.extend([str(original_task),str(case/"candidate.json"),str(case/"receipt.json"),
                "--",sys.executable,str(SRC/"native_actor.py"),str(runtime),
                str(root/"qualification/adapters/openworker_projected.py")])
    start=time.monotonic()
    try:
        # Keep a process timeout distinct from the native 60s per-task limit.
        # Fail-open network retries aren't added by this experiment controller.
        p=subprocess.run(cmd,cwd=root,env=env,capture_output=True,timeout=76,check=False)
        command_exit=p.returncode
    except subprocess.TimeoutExpired:
        command_exit=None
    wall=time.monotonic()-start
    path=case/"receipt.json"
    if not path.is_file():
        actor_result=screen_receipt(actor,None)
        row={"model_id":model,"task_id":task_id,"preparation":mode,"status":"NO_RECEIPT_CENSORED",
             "actor_template_id":actor["template_id"],"actor_binding_id":actor["actor_binding_id"],
             "actor_screen_state":actor_result["state"],"actor_screen_reason":actor_result["reason"],
             "controller_return_code":command_exit,"wall_seconds":wall,"model_starts":"UNKNOWN"}
    else:
        raw=read_json(path)
        outcome=verdict(raw,model)
        actor_result=screen_receipt(actor,raw,expected_workcell_commit=workcell_commit)
        if actor_result["state"]!="TASK_PASS_SCREEN" and outcome=="TASK_ACCEPTED":
            outcome="ACTOR_EVIDENCE_HOLD"
        obs=raw.get("observation") or {}
        metrics=obs.get("workload") or {}
        row={"model_id":model,"task_id":task_id,"preparation":mode,
            "actor_template_id":actor["template_id"],"actor_binding_id":actor["actor_binding_id"],
            "actor_screen_state":actor_result["state"],"actor_screen_reason":actor_result["reason"],
            "status":outcome,"run_id":raw.get("run_id"),"controller_return_code":command_exit,
            "model_starts":metrics.get("model_calls_started"),
            "model_rounds":metrics.get("model_rounds"),
            "tool_calls":obs.get("tool_calls"),
            "wall_seconds":wall,"candidate_wall_seconds":obs.get("wall_seconds"),
            "input_tokens":obs.get("input_tokens"),"output_tokens":obs.get("output_tokens"),
            "provider_cost":metrics.get("provider_reported_cost_total","UNOBSERVED"),
            "model_resolved":metrics.get("resolved_models",[]),
            "verifier_exit_code":obs.get("verifier_exit_code"),
            "failure_class":obs.get("failure_class"),
            "configuration_digest":raw.get("candidate",{}).get("configuration_digest"),
            "evidence_digest":raw.get("evidence_digest")}
    save(case/"allowlisted-result.json",row)
    return row

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--task",choices=TASKS,required=True)
    parser.add_argument("--model",choices=COHORT,required=True)
    parser.add_argument("--canonical",type=Path,required=True)
    parser.add_argument("--native-python",type=Path,required=True)
    parser.add_argument("--workcell-commit",required=True,help="Exact protected main GitHub GARM workcell commit, not subject source SHA")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    require(len(args.workcell_commit)==40 and all(c in "0123456789abcdef" for c in args.workcell_commit), "TRUSTED_WORKCELL_COMMIT_UNOBSERVED")
    args.canonical=args.canonical.resolve(strict=True)
    require(subprocess.check_output(["git","-C",str(args.canonical),"rev-parse","HEAD"],text=True).strip()=="3cce7a3bec6df884b5856cd81e046ef594fcff02","CANONICAL_SOURCE_NOT_REVIEWED")
    args.output=args.output.absolute();args.output.mkdir(parents=True,exist_ok=False)
    result={"schema":"local-pro-r4-protected-garm-v1","scope":"PROTECTED_DISPOSABLE_GARM_EXACT_FREE_MODEL_EXPLORATORY",
       "protected_workcell_commit":args.workcell_commit,
       "source_commit":subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip(),
       "canonical_source_commit":"3cce7a3bec6df884b5856cd81e046ef594fcff02",
       "task":args.task,"source_preparation":"source-index-v1","provider_remaining_request_quota":"UNOBSERVED",
       "case_results":[],"started_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),
       "accepted_work_gains":"NOT_EVALUATED"}
    key=os.environ.get("OPENROUTER_API_KEY","")
    try:
        admission=admit(key,args.model)
        save(args.output/"admission.json",admission)
        require_live_lease(admission)  # deliberate HOLD before any model calls
        # First live rep: hold exact model/harness/authority constant; one
        # source-index factor only. Cross-model interview is a separate rep.
        cells=[(args.model,"none"),(args.model,"source-index")]
        starts=0
        for i,(model,mode) in enumerate(cells,1):
            if i>1:time.sleep(15)
            row=run_arm(args.canonical,args.native_python,model,mode,args.task,
                        args.output/("case-"+str(i)),args.workcell_commit)
            result["case_results"].append(row)
            if type(row.get("model_starts")) is int:
                starts+=row["model_starts"]
            else:
                result["unobserved_model_calls"]=True
                result["abort_after"]="UNOBSERVED_CALL_COUNT"
                break
            if starts>8:raise Hold("LOGICAL_MODEL_CALLS_EXCEEDED")
            if row["status"] in ("PROVIDER_RATE_LIMIT_CENSORED","BILLING_POLICY_VIOLATION",
                                 "PROVIDER_MODEL_DRIFT_CENSORED"):
                result["abort_after"]=row["status"]
                break
        result["observed_model_call_starts"]=starts
        result["status"]="SCREEN_COMPLETE" if len(result["case_results"])==2 else "SCREEN_CENSORED"
    except Hold as exc:
        result["status"]="ADMISSION_OR_EXECUTION_HOLD"
        result["hold_reason"]=str(exc)
    except Exception as exc:
        result["status"]="RUNTIME_ERROR_HOLD"
        result["hold_type"]=type(exc).__name__ # never publish provider/key/URL/headers
    result["finished_utc"]=datetime.datetime.now(datetime.timezone.utc).isoformat()
    save(args.output/"summary.json",result)
    print(json.dumps({k:v for k,v in result.items() if k not in ("case_results",)},sort_keys=True))
    for row in result["case_results"]:
        print(json.dumps({k:v for k,v in row.items() if k not in ("configuration_digest","evidence_digest")},sort_keys=True))
    return 0 if result["status"]=="SCREEN_COMPLETE" else 2
if __name__=="__main__":raise SystemExit(main())
