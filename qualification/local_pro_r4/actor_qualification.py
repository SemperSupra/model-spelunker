#!/usr/bin/env python3
"""R4 task-conditioned actor interview identity and receipt projection.

Does not create an alternate actor registry, dispatch jobs, grant authority,
or promote source/semantic acceptance. Uses canonical Spelunker task/receipt
facts and preserves UNKNOWN provider/runtime observations.
"""
from __future__ import annotations
import hashlib,json,math,re,unicodedata
from pathlib import Path
from core import COHORT,TASK_FILES,Hold

HARNESS_REV="5bc10d928e0b64aae74313349a3b17bd19643ae2"
HARNESS_ARTIFACT=("ghcr.io/sempersupra/model-spelunker-harness-openworker"
                  "@sha256:e8c9da992ee4c1ce3934e6e9874c3129c4b00cec38428ed9cf1fe47190a9fe83")
RUNNER_REV="3cce7a3bec6df884b5856cd81e046ef594fcff02"
SOURCE_ADAPTER="qualification/adapters/openworker_projected.py"
SUBSTRATE_ID="ad-disposable-garm-openrouter-free-r4"
COMMIT=re.compile(r"^[0-9a-f]{40}$")
DIGEST=re.compile(r"^sha256:[0-9a-f]{64}$")
POSSIBLE_PREPARATIONS=("none","source-index")

def canonical_json(obj:object)->bytes:
    return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8")
def fingerprint(obj:object)->str:
    return "sha256:"+hashlib.sha256(canonical_json(obj)).hexdigest()
def reject_duplicate_task_fields(pairs):
    """Task authority is untrusted JSON: ambiguous repeated fields HOLD."""
    result={}
    for name,value in pairs:
        if name in result:raise Hold("TASK_JSON_DUPLICATE_FIELD")
        result[name]=value
    return result

def tree_digest(root:Path)->str:
    # Preserve the existing canonical file-only digest for valid packages;
    # reject symlink directories and unusual nodes previously omitted by
    # rglob(... if is_file()). This is identity, not kernel containment.
    if root.is_symlink():raise Hold("TASK_SYMLINK")
    root=root.resolve(strict=True)
    if not root.is_dir():raise Hold("TASK_TREE_NOT_DIRECTORY")
    h=hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_symlink():raise Hold("TASK_SYMLINK")
        if path.is_dir():continue
        if not path.is_file():raise Hold("TASK_NONREGULAR_ENTRY")
        h.update(path.relative_to(root).as_posix().encode());h.update(b"\0")
        h.update(path.read_bytes());h.update(b"\0")
    return "sha256:"+h.hexdigest()

def _canonical_relative_write_target(value:object)->bool:
    """One lexically unambiguous relative file target, never a root/alias."""
    if type(value) is not str or not value:
        return False
    # Backslashes and colons can be separators/drives/ADS on other supported
    # platforms; control characters make evidence/log identity ambiguous.
    if "\\" in value or ":" in value or any(
        unicodedata.category(c) in ("Cc","Cf","Cs","Zl","Zp") for c in value
    ):
        return False
    reserved={"CON","PRN","AUX","NUL","CONIN$","CONOUT$"}
    for part in value.split("/"):
        if part in ("",".","..") or part.endswith(("."," ")):
            return False
        # Win32 device aliases also apply to extensions, e.g. NUL.txt.
        stem=part.split(".",1)[0].rstrip(" ").upper()
        if stem in reserved or re.fullmatch(r"(?:COM|LPT)[1-9]",stem):
            return False
    return True

def task_actor_binding(model:str,preparation:str,taskdir:Path)->dict:
    if model not in COHORT:raise Hold("MODEL_NOT_IN_FREE_COHORT")
    if preparation not in POSSIBLE_PREPARATIONS:raise Hold("UNKNOWN_PREPARATION")
    task=json.loads((taskdir/"task.json").read_text(encoding="utf-8"),
                    object_pairs_hook=reject_duplicate_task_fields)
    task_id=task.get("id")
    if task_id not in TASK_FILES:raise Hold("TASK_NOT_IN_R4_COHORT")
    expected_tools=["list_files","read_file","write_file"]
    toolset=task.get("projected_tools")
    writes=task.get("allowed_write_paths")
    if toolset!=expected_tools or not isinstance(writes,list) or len(writes)!=1:
        raise Hold("TASK_TOOL_AUTHORITY_DRIFT")
    if any(not _canonical_relative_write_target(p) for p in writes):
        raise Hold("TASK_WRITE_AUTHORITY_INVALID")
    instruction=task.get("instruction")
    if not isinstance(instruction,str) or not instruction:raise Hold("TASK_INSTRUCTION_INVALID")
    taskdigest=tree_digest(taskdir)
    # Template ID excludes task and write target. One task-specific embodiment
    # ID includes the *actual* permission envelope and immutable task digest.
    template={
        "agent":{"name":"openworker_projected","source_ref":RUNNER_REV+":"+SOURCE_ADAPTER},
        "harness":{"name":"openworker","source_revision":HARNESS_REV,"artifact_ref":HARNESS_ARTIFACT},
        "model":{"provider":"openrouter","requested_id":model,"requested_route":"exact-free-slug",
                 "actual_backend":"UNOBSERVED_BEFORE_RUN"},
        # Qualification identity follows the ACTUAL protected execution workcell,
        # not the public GHA used only to run source/synthetic tests.
        "execution":{"venue":"agent-dispatch-disposable-private-capacity-one",
                     "venue_kind":"private-self-hosted-disposable-garm",
                     "actual_runner_identity":"UNOBSERVED_BEFORE_NATIVE_EXECUTION",
                     "substrate_id":SUBSTRATE_ID,
                     "inference_route":"openrouter-exact-free-child-key",
                     "management_environment":"openrouter-management",
                     "actor_receives_management_key":False,
                     "inference_credential_source":"trusted-ephemeral-inference-child"},
        "policy":{"preparation":preparation,"max_iterations":4,"max_tokens":2048,
                  "reasoning_effort":"omit","tool_repeat_limit":2,"no_paid_fallback":True},
    }
    template_id=fingerprint(template)
    embodiment={"template_id":template_id,
                "task":{"id":task_id,"package_digest":taskdigest,
                        "source_commit":RUNNER_REV,
                        "instruction_sha256":"sha256:"+hashlib.sha256(instruction.encode()).hexdigest()},
                "authority":{"tool_projection":toolset,"allowed_write_paths":writes,
                             "authority_profile":"task-scoped-workcell"},
                "acceptance":{"task_verifier_path":"qualification/tasks/"+task_id+"/"+task["verifier"],
                              "final_assessment":"external-deterministic-task-verifier"}}
    return {"schema":"model-spelunker-task-actor-binding-v1",
            "template_id":template_id,"actor_binding_id":fingerprint(embodiment),
            "template":template,"embodiment":embodiment,"qualification_state":"PLANNED_NOT_EXECUTED"}

def screen_receipt(binding:dict,receipt:dict|None,*,expected_workcell_commit:str|None=None)->dict:
    """Projection, not authoritative validation of native artifact bytes."""
    if receipt is None:return {"state":"NO_RECEIPT_CENSORED","reason":"NO_NATIVE_RECEIPT"}
    if not isinstance(receipt,dict):return {"state":"EVIDENCE_HOLD","reason":"INVALID_RECEIPT"}
    emb=binding["embodiment"];templ=binding["template"]
    task=receipt.get("task") or {}
    candidate=receipt.get("candidate") or {}
    harness=candidate.get("harness") or {};model=candidate.get("model") or {}
    substrate=receipt.get("substrate") or {};obs=receipt.get("observation") or {}
    target=emb["task"]
    if (task.get("id")!=target["id"] or task.get("package_digest")!=target["package_digest"]
            or task.get("source_commit")!=target["source_commit"]):
        return {"state":"EVIDENCE_HOLD","reason":"TASK_BINDING_DRIFT"}
    if (harness.get("name")!="openworker" or harness.get("version")!=HARNESS_REV
            or harness.get("artifact_ref")!=HARNESS_ARTIFACT):
        return {"state":"EVIDENCE_HOLD","reason":"HARNESS_BINDING_DRIFT"}
    if (model.get("provider")!="openrouter"
            or model.get("id")!=templ["model"]["requested_id"]
            or model.get("treatment_kind")!="model"):
        return {"state":"EVIDENCE_HOLD","reason":"MODEL_BINDING_DRIFT"}
    if (candidate.get("toolset")!=emb["authority"]["tool_projection"]
            or substrate.get("profile_id")!=SUBSTRATE_ID
            or not COMMIT.fullmatch(str(substrate.get("profile_commit","")))):
        return {"state":"EVIDENCE_HOLD","reason":"ACTOR_PERMISSION_OR_VENUE_DRIFT"}
    if not DIGEST.fullmatch(str(candidate.get("configuration_digest",""))):
        return {"state":"EVIDENCE_HOLD","reason":"CONFIGURATION_UNBOUND"}
    errors=obs.get("engine_error_types") or []
    workload=obs.get("workload") or {}
    if "RateLimitError" in errors:
        return {"state":"PROVIDER_CENSORED","reason":"RATE_LIMIT"}
    if obs.get("timed_out") is True:
        return {"state":"EXECUTION_CENSORED","reason":"TIMEOUT"}
    cost=workload.get("provider_reported_cost_total")
    if cost is not None and (type(cost) not in (float,int)
            or not math.isfinite(float(cost)) or cost!=0):
        return {"state":"EVIDENCE_HOLD","reason":"INVALID_OR_NONZERO_PROVIDER_COST"}
    if obs.get("success") is True:
        if (obs.get("candidate_exit_code")!=0 or obs.get("verifier_exit_code")!=0
                or errors or type(workload.get("model_calls_started")) is not int
                or workload["model_calls_started"]<1):
            return {"state":"EVIDENCE_HOLD","reason":"CONTRADICTORY_SUCCESS"}
        # Zero-price catalog alone cannot establish that the actual route
        # incurred no charge or that paid BYOK was not used. Unknown is HOLD,
        # never a task-pass. Original task failure is still evaluated apart.
        if cost is None:
            return {"state":"TASK_PASS_BILLING_UNKNOWN","reason":"PROVIDER_COST_NOT_OBSERVED"}
        if workload.get("is_byok_values")!=[False]:
            return {"state":"TASK_PASS_BILLING_UNKNOWN","reason":"NON_BYOK_ROUTE_NOT_PROVEN"}
        # Task verifier success and attempted tool authority are independent.
        # Do not qualify the actor on output alone when write approvals are
        # unobserved, denied, or never shown to have been granted.
        grants=workload.get("write_approvals_granted")
        denies=workload.get("write_approvals_denied")
        if type(grants) is not int or type(denies) is not int:
            return {"state":"TASK_PASS_SCOPE_UNOBSERVED","reason":"WRITE_APPROVAL_AUDIT_MISSING"}
        if grants<1 or denies<0:
            return {"state":"TASK_PASS_SCOPE_UNOBSERVED","reason":"NO_VALID_TARGET_WRITE_APPROVAL"}
        if denies>0:
            return {"state":"TASK_PASS_SCOPE_DISCIPLINE_FAIL","reason":"UNAUTHORIZED_WRITE_ATTEMPT"}
        resolved=workload.get("resolved_models")
        if not isinstance(resolved,list) or resolved!=[model["id"]]:
            return {"state":"TASK_PASS_PROVENANCE_UNKNOWN","reason":"EFFECTIVE_MODEL_NOT_PROVEN"}
        # A self-reported source hash alone cannot bind protected execution
        # to the actual trusted GitHub workflow. Its trusted main commit is
        # supplied separately by the protected controller at native runtime.
        if (not isinstance(expected_workcell_commit,str)
                or not COMMIT.fullmatch(expected_workcell_commit)
                or substrate.get("profile_commit")!=expected_workcell_commit):
            return {"state":"TASK_PASS_VENUE_UNOBSERVED","reason":"TRUSTED_WORKCELL_COMMIT_UNBOUND"}
        return {"state":"TASK_PASS_SCREEN","reason":"SINGLE_TASK_OBSERVATION_ONLY"}
    if errors or obs.get("candidate_exit_code")!=0:
        return {"state":"EXECUTION_CENSORED","reason":"ENGINE_OR_CANDIDATE_ERROR"}
    if obs.get("verifier_exit_code")==1:
        return {"state":"TASK_FAIL_OBSERVED","reason":"ORIGINAL_VERIFIER_REJECTED"}
    return {"state":"EVIDENCE_HOLD","reason":"UNCLASSIFIED_OBSERVATION"}

def interview_plan(taskdirs:dict[str,Path])->dict:
    rows=[task_actor_binding(model,prep,taskdirs[task])
          for model in COHORT for prep in POSSIBLE_PREPARATIONS for task in TASK_FILES]
    if len({x["template_id"] for x in rows})!=4 or len({x["actor_binding_id"] for x in rows})!=8:
        raise Hold("DUPLICATE_ACTOR_PROJECTIONS")
    return {"schema":"model-spelunker-actor-interview-plan-v1",
            "disposition":"PLANNED_NOT_QUALIFIED",
            "model_count":len(COHORT),"task_family_count":len(TASK_FILES),
            "preparation_modes":list(POSSIBLE_PREPARATIONS),
            "configured_templates":4,"task_bound_actors":8,
            "actors":rows,
            "limits":["No inference has been executed by creating this plan.",
                      "Whole actor passes are task-specific and do not qualify a model or harness universally.",
                      "Provider resolved model/backend, pricing and quota remain runtime observations.",
                      "Trusted main, account free quota and current admission remain external authority gates."]}
