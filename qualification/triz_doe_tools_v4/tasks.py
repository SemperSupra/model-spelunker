"""Fresh bounded engineering tasks, public original data, immutable tool projections."""
import json,random,hashlib
SEED=20261204
ARMS={"plain":"Solve and verify every stated requirement.","triz":"Identify the conflicting requirements, use available resources, solve, and falsify any invalid proposal."}
TASKS=[
 dict(id="circle",op="solve_closure",problem="Two equal circles centered at (0,0) and (8,0), radius 5. Find the joint point on both circles with negative y. Fault changes the center separation to 12 with same radii. Return JSON x,y (numbers), fault_status (HOLD or SOLVE).",fields=["x","y","fault_status"],distance=8,radius=5,fault_distance=12),
 dict(id="graph",op="find_separator",problem="Undirected graph vertices 0 through 6, edges (0,1),(0,2),(1,3),(2,3),(3,4),(3,5),(4,6),(5,6). Remove at most one vertex, preserving anchors 0 and 6, so anchors are disconnected. Return JSON separator (list of integer IDs), components (number of connected components after removal), fault_status (HOLD or SOLVE for the empty-separator negative).",fields=["separator","components","fault_status"],edges=[[0,1],[0,2],[1,3],[2,3],[3,4],[3,5],[4,6],[5,6]]),
 dict(id="schedule",op="fit_schedule",problem="Linear translation schedule in millimeters: zero at neutral, training -20 degrees -> -3 mm and +20 -> +3 mm. Return JSON slope (mm/degree), minus10 and plus10 (mm), fault_status (HOLD or SOLVE for +25 degrees which exceeds training interval or 3 mm limit). No claim of physiological motion.",fields=["slope","minus10","plus10","fault_status"],train_angle=20,train_shift=3,query=10,fault_angle=25)
]
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def tool(t):
    return {"type":"function","function":{"name":t["op"],"description":"Execute the deterministic engineering operation on the immutable current task only. Returns numerical/graph candidate and fault classification.","parameters":{"type":"object","properties":{"task_id":{"type":"string","enum":[t["id"]]}},"required":["task_id"],"additionalProperties":False}}}
def messages(t,arm,enabled):
    s="Return exactly the requested JSON result. Verify the requirements; no invented execution."
    if enabled:s+=" A read-only deterministic tool is available; call it once with task_id "+t["id"]+" before returning the final JSON."
    return [{"role":"system","content":s},{"role":"user","content":ARMS[arm]+"\n"+t["problem"]}]
def payload(t,arm,enabled,ms=None,final=False):
    v=dict(model="qwen3:1.7b",messages=ms or messages(t,arm,enabled),stream=False,think=False,options=dict(temperature=0,seed=SEED,num_predict=192,num_ctx=2048,num_thread=4),keep_alive="5m")
    if enabled and not final:v["tools"]=[tool(t)]
    else:v["format"]="json"
    return v
def design():
    jobs=[(t["id"],a,e) for t in TASKS for a in ARMS for e in [False,True]];random.Random(SEED).shuffle(jobs)
    return dict(schema="task-bound-tool-crossover/v1",task_id="engineering.contradiction-donor-doe-tools-v4",tasks=TASKS,arms=ARMS,order=jobs,seed=SEED,first_request_sha256=[dict(task=t["id"],arm=a,tool=e,sha256=hashlib.sha256(canon(payload(t,a,e)).encode()).hexdigest()) for t in TASKS for a in ARMS for e in [False,True]],max_calls=18,tool_policy="one task-specific allowlisted operation with exact task_id; no shell, network, filesystem, cross-task or arbitrary code; final response independently checked",scope="three new bounded numeric/graph tasks, guidance x tool exposure crossover; no general actor or methodology qualification")
