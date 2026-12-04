import os,sys,zipfile,hashlib,json,copy
from pathlib import Path
from hostroute import TASKS,BASE,canon,digest,mint,consume,context,assess
P=Path("evidence");P.mkdir(exist_ok=True)
PIN="a4d74a5a68da4c9962e5b732db4be8fd2544e2574e464e34af1a373394068ba2"
def get(z,n):
    a=[x for x in z.namelist() if x==n or x.endswith("/"+n)];assert len(a)==1;return z.read(a[0])
def main():
    raw=Path(sys.argv[1]).read_bytes();assert hashlib.sha256(raw).hexdigest()==PIN
    import io
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert z.testzip() is None
        prior=json.loads(get(z,"receipt.json"));obsraw=get(z,"observations.json");designraw=get(z,"design.json")
        assert prior["source_sha"]==BASE and hashlib.sha256(obsraw).hexdigest()==prior["observations_sha256"] and hashlib.sha256(designraw).hexdigest()==prior["design_sha256"]
        obs=json.loads(obsraw);design=json.loads(designraw)
    assert len(obs)==12 and design["tasks"]==TASKS and prior["actual_calls"]==18
    cases=[];controls=[];by={t["id"]:t for t in TASKS}
    for x in obs:
        t=by[x["task"]];a=x["first"]
        assert digest(a["request"])==a["request_sha256"]
        assert a["request_sha256"]==next(z["sha256"] for z in design["first_request_sha256"] if z["task"]==x["task"] and z["arm"]==x["arm"] and z["tool"]==x["tool"])
        final=x["second"] or a
        assert digest(final["request"])==final["request_sha256"]
        old=assess(t,x["proposal"])["passed"]
        if not x["tool"]:
            cases.append(dict(task=x["task"],arm=x["arm"],route="prior_prompt_only",old_model_pass=old,host_pass=None,old_model_proposal=x["proposal"]));continue
        assert x["tool_accepted"] and x["second"] and a["status"]=="RESPONSE"
        calls=a["message"]["tool_calls"];assert len(calls)==1
        c=calls[0];req=a["request_sha256"];e=mint(t["id"],req,c,"observed_actor");v=consume(e,t["id"],req,c,"observed_actor")
        assert digest(v)==digest(x["tool_output"])
        assert final["request"]["messages"][-2]==a["message"] and json.loads(final["request"]["messages"][-1]["content"])==v
        cases.append(dict(task=t["id"],arm=x["arm"],route="observed_actor",request=a["request"],call=c,request_sha256=req,envelope=e,host_pass=True,old_model_pass=old,old_model_proposal=x["proposal"],prior_tool_output=x["tool_output"]))
        # Test both raw corruption and a maliciously recomputed digest; verifier context remains fixed.
        for label in ["digest","result_rehash","task_rehash","request_rehash","source_rehash","gate_rehash","route_rehash","call_rehash","extra_rehash","cross_task_call","unknown_operation","extra_argument"]:
            bad=copy.deepcopy(e);cc=copy.deepcopy(c)
            if label=="digest":bad["sha256"]="0"*64
            elif label=="result_rehash":bad["body"]["result"]["fault_status"]="SOLVE"
            elif label=="task_rehash":bad["body"]["task_id"]="other"
            elif label=="request_rehash":bad["body"]["request_sha256"]="0"*64
            elif label=="source_rehash":bad["body"]["source_revision"]="stale"
            elif label=="gate_rehash":bad["body"]["gate"]["passed"]=False
            elif label=="route_rehash":bad["body"]["route"]="direct_control"
            elif label=="call_rehash":bad["body"]["call_sha256"]="0"*64
            elif label=="extra_rehash":bad["body"]["extra"]="unexpected"
            elif label=="cross_task_call":cc["function"]["arguments"]["task_id"]="other"
            elif label=="unknown_operation":cc["function"]["name"]="arbitrary"
            elif label=="extra_argument":cc["function"]["arguments"]["extra"]=True
            if label.endswith("_rehash"):bad["sha256"]=digest(bad["body"])
            try:consume(bad,t["id"],req,cc,"observed_actor")
            except (ValueError,TypeError,KeyError) as ex:controls.append(dict(task=t["id"],arm=x["arm"],label=label,rejected=True,reason=str(ex),envelope=bad,call=cc,expected_request_sha256=req))
            else:raise AssertionError(label)
    for t in TASKS:
        call={"function":{"name":t["op"],"arguments":{"task_id":t["id"]}}};req=digest(dict(task=t,route="direct_control",source_revision=BASE))
        e=mint(t["id"],req,call,"direct_control");v=consume(e,t["id"],req,call,"direct_control")
        cases.append(dict(task=t["id"],route="direct_control",request_sha256=req,call=call,envelope=e,host_pass=True,old_model_pass=None))
    assert len(cases)==15 and len(controls)==72
    for n,v in [("observations.json",cases),("controls.json",controls),("prior-design.json",design)]: (P/n).write_text(canon(v))
    (P/"prior-observations.json").write_bytes(obsraw)
    r=dict(source_sha=os.environ["SOURCE_REVISION"],parent_source=BASE,archive_sha256=PIN,prior_observations_sha256=prior["observations_sha256"],actual_new_model_calls=0,prior_model_calls=18,prior_prompt_only_passes=sum(x["old_model_pass"] for x in cases if x["route"]=="prior_prompt_only"),prior_tool_model_final_passes=sum(x["old_model_pass"] for x in cases if x["route"]=="observed_actor"),host_replay_passes=sum(x["host_pass"] for x in cases if x["route"]=="observed_actor"),direct_control_passes=sum(x["host_pass"] for x in cases if x["route"]=="direct_control"),tamper_rejections=len(controls),scope="exact observed R5 tool calls replayed with direct typed host result; no new model inference or generalized security/route qualification")
    for n in ["observations","controls","prior-design","prior-observations"]:r[n+"_sha256"]=hashlib.sha256((P/(n+".json")).read_bytes()).hexdigest()
    (P/"receipt.json").write_text(canon(r));print("RECEIPT",canon(r))
if __name__=="__main__":main()
