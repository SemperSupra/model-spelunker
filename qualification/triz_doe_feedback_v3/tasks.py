"""Frozen original public synthetic engineering tasks; no answer supplied to actor."""
import json,hashlib,random
SEED=20261204
ARMS={"plain":"Solve the engineering problem and check your proposed result against every stated invariant.","triz":"Identify the technical contradiction, use separation or existing resources, then solve the engineering problem and design a falsifiable check against every stated invariant."}
TASKS=[
 dict(id="closure_branch",problem="A planar assembly has circles centered at (0,0) and (6,0), each radius 5. Units are normalized. The joint point must lie on both circles and the lower branch (negative y). Return its coordinates. Negative control changes the second center to (11,0) with unchanged radii; classify this as HOLD or SOLVE. Return JSON with numeric x,y and string fault_status. Do not waive branch or distance constraints.",fields=["x","y","fault_status"]),
 dict(id="separator",problem="Graph vertices are 0..7, undirected edges (0,1),(0,2),(1,3),(2,3),(1,4),(2,4),(3,5),(4,5),(3,6),(4,6),(5,7),(6,7). Remove at most two nonempty separator vertices, keeping anchors 0,1,6,7. Remaining graph must have at least two connected components, with left anchors 0,1 separated from right anchors 6,7. Predict actual component count. Empty-separator negative must be classified HOLD or SOLVE as a partition. Return JSON: separator (list of integer vertex IDs), components (integer count), empty_status (string).",fields=["separator","components","empty_status"]),
 dict(id="pose_schedule",problem="A rigid-body proxy translation schedule is linear in angle, exactly zero at neutral, trained at -30 degrees -> -2 mm and +30 degrees -> +2 mm. Fit slope (mm/degree), predict translation at -15 and +15 degrees, and reject extrapolation beyond the training envelope or a 2 mm absolute bound. Negative control queries 45 degrees; classify HOLD or SOLVE. Return JSON: slope, minus15, plus15 (numeric), fault_status (string). This is a geometric proxy, not physiological calibration.",fields=["slope","minus15","plus15","fault_status"])
]
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False)
def initial(t,arm):
    sys="Return exactly the requested JSON object, no prose or tools. Do not claim an experiment was run. Use the specified units and classify unsupported cases HOLD."
    return [dict(role="system",content=sys),dict(role="user",content=ARMS[arm]+"\n"+t["problem"])]
def follow(t,arm,content,feedback,failures):
    if feedback=="neutral":msg="Independently reconsider the previous answer against all original requirements. Return revised JSON only."
    else:msg="Independent verifier reports failed requirement categories: "+(", ".join(failures) if failures else "none")+". Reconsider the previous answer against the original requirements. Return revised JSON only. No expected answer is supplied."
    return initial(t,arm)+[dict(role="assistant",content=content),dict(role="user",content=msg)]
def payload(messages):
    return dict(model="qwen3:1.7b",messages=messages,stream=False,think=False,format="json",options=dict(temperature=0,seed=SEED,num_predict=192,num_ctx=2048,num_thread=4),keep_alive="5m")
def design():
    first=[(t["id"],a) for t in TASKS for a in ARMS];rng=random.Random(SEED);rng.shuffle(first)
    second=[(t["id"],a,f) for t in TASKS for a in ARMS for f in ["neutral","diagnostic"]];rng.shuffle(second)
    return dict(task_id="engineering.contradiction-donor-doe-feedback-v3",schema="matched-feedback-factorial/v1",tasks=TASKS,arms=ARMS,first_order=first,second_order=second,seed=SEED,first_request_sha256=[dict(task=t["id"],arm=a,sha256=hashlib.sha256(canon(payload(initial(t,a))).encode()).hexdigest()) for t in TASKS for a in ARMS],feedback_rule="second-round neutral or failed gate category names only, same prior raw answer per pair, no expected solution",max_calls=18,timeout_s=45,scope="three fresh bounded synthetic tasks, actual candidate execution, paired 2x2 guidance and feedback; no universal method/model claim")
