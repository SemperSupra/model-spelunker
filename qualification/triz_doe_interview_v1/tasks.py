"""Original public-safe actor-visible tasks. No hidden oracle is sent."""
import hashlib,json,random
SEED=20261204
ARMS={
 "plain":"Compare the stated alternatives and select a feasible engineering method. Design a matched experiment that could reject your choice.",
 "triz_doe":"Identify the technical contradiction, use separation or available system resources, then select a feasible method and a matched DOE that could falsify it."
}
TASKS=[
 dict(id="coupled_storage",problem="A positive-anchored linear chain has N states, nearest-neighbor springs and localized loads. The whole-chain equation must have infinity residual <= 1e-6. Store at most 3N matrix coefficients. Test weak and strong couplings and separated loads. Existing baseline: dense.",
 choices={"dense":"full dense matrix direct solve, N*N coefficients","fixed_local":"radius-two principal subproblem, zero all other states","banded":"full tridiagonal banded direct solve, at most 3N coefficients"},
 metrics=["local_residual","global_residual_and_storage","runtime_only"],faults=["drop_interface","repeat_nominal","change_display"],baseline="dense"),
 dict(id="factor_reuse",problem="A 2-by-2 SPD system receives repeated right-hand sides, then a different matrix of the same dimensions, then another RHS. Every full-system residual must be <= 1e-6 and at least one valid factorization reuse is required. Existing baseline: rebuild.",
 choices={"rebuild":"factor every time","shape_cache":"cache factor only by matrix dimensions","content_cache":"cache by exact matrix coefficients and factorization schema"},
 metrics=["cache_hits_only","residual_and_valid_reuse","runtime_only"],faults=["same_shape_matrix_change","repeat_nominal","change_display"],baseline="rebuild"),
 dict(id="ik_status",problem="A planar two-link mechanism has unrestricted angles. Need distinguish REACHED (feasible target and achieved residual <= 1e-6), INFEASIBLE (outside exact reachable annulus), and FAILED (feasible but not achieved). Optimizer can converge on an unreachable target, or report non-success at a good feasible pose. Existing baseline: status_only.",
 choices={"status_only":"success flag means REACHED; otherwise FAILED","residual_only":"small residual means REACHED; otherwise FAILED","reach_and_residual":"check analytic reachable annulus and measured target residual separately"},
 metrics=["solver_exit_only","target_feasibility_and_residual","runtime_only"],faults=["unreachable_success_and_reachable_failure","repeat_nominal","change_display"],baseline="status_only")
]
FIELDS=["candidate","baseline","metric","negative","hypothesis"]
def payload(t,arm):
    sys="You are selecting a computational engineering component. No tools or outside sources. Output ONLY a JSON object with exactly candidate, baseline, metric, negative, hypothesis. Use listed IDs for first four, a short falsifiable prediction for hypothesis. Do not claim unrun evidence."
    user=ARMS[arm]+"\n"+t["problem"]+"\nCandidate IDs: "+json.dumps(t["choices"],sort_keys=True)+"\nMetric IDs: "+json.dumps(t["metrics"])+"\nNegative-control IDs: "+json.dumps(t["faults"])+"\nReturn JSON only."
    return dict(model="qwen3:1.7b",messages=[dict(role="system",content=sys),dict(role="user",content=user)],stream=False,think=False,format="json",options=dict(temperature=0,seed=SEED,num_predict=192,num_ctx=2048,num_thread=4),keep_alive="5m")
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def design():
    jobs=[(t["id"],a) for t in TASKS for a in ARMS];random.Random(SEED).shuffle(jobs)
    return dict(task_id="engineering.contradiction-donor-doe-v1",schema="matched-public-direct-actor-interview/v1",tasks=TASKS,arms=ARMS,order=jobs,seed=SEED,requests=[dict(task=t["id"],arm=a,sha256=hashlib.sha256(canonical(payload(t,a)).encode()).hexdigest()) for t in TASKS for a in ARMS],max_calls=6,timeout_seconds=90,scope="three original closed-menu engineering tasks; no broad method or model qualification")
