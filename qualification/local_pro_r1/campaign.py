#!/usr/bin/env python3
"""R1: actual pinned native harness, scripted HTTP/SSE, three paired arms."""
from __future__ import annotations
import argparse,hashlib,importlib.util,json,math,os,shutil,subprocess,sys,threading,time,traceback
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
HERE=Path(__file__).resolve().parent
P=json.loads((HERE/"protocol.json").read_text(encoding="utf-8"))
GOOD,WRONG="READY\n","REPAIRABLE\n"

def need(condition,label):
    if not condition: raise ValueError(label)
def sha(data): return hashlib.sha256(data).hexdigest()
def dump(path,value):
    with path.open("x",encoding="utf-8") as f:
        json.dump(value,f,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)
        f.write("\n")
def load(path): return json.loads(path.read_text(encoding="utf-8"))
def module(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec)
    sys.modules[name]=m
    spec.loader.exec_module(m)
    return m
def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],text=True).strip()
def checked_source(root,relative):
    raw=(root/relative).read_bytes()
    blob=subprocess.check_output(["git","-C",str(root),"cat-file","blob","HEAD:"+relative])
    need(raw==blob,"checkout byte drift: "+relative)
    return sha(raw)
def write_action(value):
    return {"name":"write_file","arguments":{"path":"value.txt","content":value}}
def read_action():
    return {"name":"read_file","arguments":{"path":"value.txt"}}

class Server(ThreadingHTTPServer):
    daemon_threads=True
    block_on_close=False
    def __init__(self,path,case,arm,instruction,wire):
        super().__init__(("127.0.0.1",0),Handler)
        self.path,self.case,self.arm,self.instruction,self.wire=path,case,arm,instruction,wire
        self.records,self.errors,self.count=[],[],0
        self.lock=threading.Lock()
    def reply(self,p,n):
        need(isinstance(p,dict),"request shape")
        need(p.get("model")=="synthetic-loopback" and p.get("stream") is True,"model/transport")
        need(type(p.get("max_tokens")) is int and p["max_tokens"]==256,"token cap")
        need(p.get("parallel_tool_calls") is False,"parallel setting")
        tools=p.get("tools")
        need(isinstance(tools,list) and len(tools)==2 and
             {t["function"]["name"] for t in tools}=={"read_file","write_file"},"tool projection")
        messages=p.get("messages")
        need(isinstance(messages,list),"messages")
        users=[m["content"] for m in messages if m.get("role")=="user"]
        need(len(users)==1 and isinstance(users[-1],str),"user instruction")
        tm=[m for m in messages if m.get("role")=="tool"]
        repair=self.case=="wrong" and self.arm=="repair" and n>=3
        step=n-2 if repair else n
        tag="repair" if repair else "initial"
        if repair:
            original,separator,feedback=users[-1].partition("\n\nDevelopment-check feedback:\n")
            need(separator and original==self.instruction,"repair instruction drift")
            feedback=json.loads(feedback)
            need(feedback.get("verifier_exit_code")==1 and feedback.get("failure_class")=="false-completion"
                 and "false-completion" in feedback.get("failure_signals",[]),"missing clean dev failure")
            need(set(feedback)=={"verifier_exit_code","failure_class","failure_signals"},"feedback surface drift")
        else: need(users[-1]==self.instruction,"original instruction drift")
        need(len(tm)==step-1,"tool history length")
        need([m.get("tool_call_id") for m in tm]==["call-"+tag+"-"+str(i) for i in range(1,step)],"tool transaction join")
        if repair:
            need(step in (1,2,3),"repair request cap")
            if step>=2:
                need("REPAIRABLE" in json.dumps(tm[0].get("content"),ensure_ascii=False),"prior output not observed through native read")
            action=read_action() if step==1 else write_action(GOOD) if step==2 else None
        elif self.case=="terminal_repeat":
            need(step in (1,2,3),"terminal repeat exceeded bound")
            action=write_action(GOOD)
        else:
            need(step in (1,2),"unexpected initial request")
            action=write_action(WRONG if self.case=="wrong" else GOOD) if step==1 else None
        return self.wire.response_bytes(tag,step,action),{"attempt":tag,"step":step,"tool_messages":len(tm),
            "action":action["name"] if action else "stop","prior_output_observed":repair and step>=2}

class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
    def log_message(self,*_): pass
    def do_POST(self):
        s=self.server
        self.connection.settimeout(4)
        with s.lock:
            s.count+=1
            n=s.count
        status=400
        raw=b""
        reply=b'{"error":{"message":"finite protocol rejected request"}}'
        rec={"index":n}
        try:
            need(n<=8 and self.path=="/v1/chat/completions","request cap or route")
            need(self.headers.get("Authorization")=="Bearer local-no-auth","unexpected authorization")
            size=int(self.headers.get("Content-Length","0"))
            need(0<size<=262144,"request size")
            raw=self.rfile.read(size)
            need(len(raw)==size,"truncated request")
            reply,detail=s.reply(json.loads(raw),n)
            rec.update(detail)
            status=200
        except Exception as e:
            s.errors.append({"index":n,"type":type(e).__name__,"detail":str(e)})
        rec.update(status=status,request_sha256=sha(raw),response_sha256=sha(reply))
        if n<=8:
            (s.path/f"request-{n}.json").write_bytes(raw)
            (s.path/f"response-{n}.sse").write_bytes(reply)
            s.records.append(rec)
        self.send_response(status)
        self.send_header("Content-Type","text/event-stream" if status==200 else "application/json")
        self.send_header("Content-Length",str(len(reply)))
        self.send_header("Connection","close")
        self.end_headers()
        self.wfile.write(reply)
        self.close_connection=True

def baseline_freeze(snapshot,out):
    source=load(snapshot/"snapshot_manifest.json")
    data=(snapshot/"value.txt").read_bytes()
    need(source=={"schema_version":1,"files":{"value.txt":{"present":True,"sha256":"sha256:"+sha(data),"size_bytes":len(data)}}},"baseline snapshot mismatch")
    out.mkdir()
    (out/"value.txt").write_bytes(data)
    manifest={"schema_version":1,"files":{"value.txt":{"present":True,"sha256":sha(data),"size_bytes":len(data)}}}
    dump(out.parent/"baseline-frozen-manifest.json",manifest)
    return out,manifest,sha(json.dumps(manifest,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode())

def run_trial(a,profile,acceptance,wire,language,case,arm,trial):
    started=time.monotonic()
    deadline=started+P["trial_budget_seconds"]
    trial.mkdir()
    http=trial/"http"
    http.mkdir()
    task=trial/"task"
    shutil.copytree(a.canonical/"qualification/tasks/text-repair-v0",task)
    declaration=load(task/"task.json")
    need(declaration["instruction"]==P["languages"]["en"] and declaration["allowed_write_paths"]==["value.txt"]
         and declaration["projected_tools"]==["read_file","write_file"],"canonical task changed")
    if language!="en":
        declaration["instruction"]=P["languages"][language]
        (task/"task.json").write_text(json.dumps(declaration,ensure_ascii=False,sort_keys=True)+"\n",encoding="utf-8")
    instruction=declaration["instruction"]
    metadata={"harness":{"name":"openworker","version":P["harness_source"],"artifact_ref":P["artifact"]},
              "model":{"provider":"local-openai","id":"synthetic-loopback"},"toolset":["read_file","write_file"],
              "configuration":{"max_tokens":256,"max_iterations":4,"tool_repeat_limit":2,"tool_hint_mode":"none","provider":"FINITE_SCRIPT_NOT_A_MODEL"}}
    dump(trial/"candidate.json",metadata)
    server=Server(http,case,arm,instruction,wire)
    thread=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.02},daemon=True)
    thread.start()
    final={"status":"NOT_EVALUATED","accepted":False}
    receipts,snapshots=[],[]
    frozen=None
    try:
        cmd=[sys.executable,str(HERE/"native_actor.py"),str(a.native_python),
             str(a.canonical/"qualification/adapters/openworker_projected.py"),str(server.server_port)]
        reserve=P["closeout_reserve_seconds"]
        request={"repo_root":str(a.canonical),"task_dir":str(task),"candidate_metadata":str(trial/"candidate.json"),
            "candidate_command":cmd,"repair_command":cmd,"output_dir":str(trial/"profile"),"source_commit":P["runner"],
            "substrate_id":"public-linux-x64-native-loopback-r1","budget_seconds":deadline-time.monotonic(),
            "closeout_reserve_seconds":reserve,"max_attempts":2 if arm=="repair" else 1}
        dump(trial/"request.json",request)
        if arm=="native":
            cap=min(declaration["limits"]["wall_seconds"],math.floor(deadline-time.monotonic()-reserve-1))
            need(cap>=1,"no native admission budget")
            argv=[sys.executable,str(a.canonical/"qualification/run_task.py"),"--task-commit",P["runner"],
                "--substrate-profile-id",request["substrate_id"],"--substrate-profile-commit",P["runner"],
                "--timeout-override",str(cap),"--candidate-env-mode","minimal","--snapshot-dir",str(trial/"snapshot"),
                "--diagnostics",str(trial/"diagnostics.json"),str(task),str(trial/"candidate.json"),str(trial/"receipt.json"),"--",*cmd]
            with (trial/"runner.stdout").open("wb") as out,(trial/"runner.stderr").open("wb") as err:
                proc=subprocess.run(argv,cwd=a.canonical,stdout=out,stderr=err,timeout=max(.01,deadline-time.monotonic()-reserve))
            raw=load(trial/"receipt.json")
            receipts,snapshots=[raw],[trial/"snapshot"]
            obs=raw["observation"]
            need(proc.returncode==(0 if obs["success"] else 1),"native exit/receipt mismatch")
            if obs["termination_class"] in {"semantic-success","semantic-failure"}:
                frozen=baseline_freeze(trial/"snapshot",trial/"frozen")
            control={"status":"FROZEN" if frozen else "ERROR","returncode":proc.returncode}
        else:
            request["budget_seconds"]=deadline-time.monotonic()
            control=profile.run_profile(request)
            for attempt in control["attempts"]:
                receipts.append(attempt.get("receipt"))
                snapshots.append(Path(attempt["snapshot_dir"]) if attempt.get("snapshot_dir") else None)
            if control["status"]=="FROZEN":
                artifact=control["artifact"]
                frozen=(Path(artifact["directory"]),load(Path(artifact["manifest_path"])),artifact["manifest_sha256"])
            need(control["acceptance"]=="NOT_EVALUATED","premature acceptance")
        dump(trial/"control.json",control)
        if frozen and deadline-time.monotonic()>0:
            final=acceptance.evaluate_frozen(*frozen,[sys.executable,str(HERE/"final_oracle.py")],deadline-time.monotonic())
        dump(trial/"final.json",final)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
        dump(trial/"wire.json",{"count":server.count,"records":server.records,"errors":server.errors})
    expected=P["expected"][case][arm]
    need(not server.errors and not thread.is_alive(),"wire errors or live server")
    need(len(receipts)==expected[0] and all(isinstance(r,dict) for r in receipts),"attempt conservation")
    need(server.count==expected[1] and len(server.records)==server.count,"wire count")
    need(final["status"]==expected[2] and final["accepted"] is (expected[2]=="PASS"),"final disposition")
    for r in receipts:
        obs=r["observation"]
        need(r["candidate"]["harness"]["name"]=="openworker" and r["task"]["source_commit"]==P["runner"],"receipt identity")
        need(not obs["timed_out"],"unexpected timeout")
        need(obs["workload"]["model_calls_started"]>=1,"missing native call-start evidence")
    obs=[r["observation"] for r in receipts]
    expected_calls=[3] if case=="terminal_repeat" else [2,3] if expected[0]==2 else [2]
    need([o["workload"]["model_calls_started"] for o in obs]==expected_calls,"wire/runner call join")
    need(len({r["run_id"] for r in receipts})==len(receipts),"duplicate run identity")
    need(snapshots[0] and (snapshots[0]/"value.txt").read_bytes()==(WRONG if case=="wrong" else GOOD).encode(),"initial snapshot bytes")
    if case=="terminal_repeat":
        need(not obs[0]["success"] and obs[0]["verifier_exit_code"]==0 and
             "REPEAT_LIMIT_EXCEEDED" in obs[0]["engine_error_types"] and frozen is None,"correct bytes with terminal engine error admitted")
    elif expected[0]==2:
        need(not obs[0]["success"] and obs[0]["verifier_exit_code"]==1 and obs[1]["success"] and obs[1]["verifier_exit_code"]==0,"repair verdicts")
        need(server.records[3]["prior_output_observed"] and server.records[4]["prior_output_observed"],"missing read-through repair witness")
        need((snapshots[1]/"value.txt").read_bytes()==GOOD.encode(),"repair snapshot")
        derived=trial/"profile/attempt-1/task"
        need((derived/"fixture/value.txt").read_bytes()==WRONG.encode(),"repair input fixture")
        need(load(derived/"task.json")["allowed_write_paths"]==declaration["allowed_write_paths"],"grant drift")
    else: need(obs[0]["success"] is (case=="clean"),"initial semantic verdict")
    need((task/"fixture/value.txt").read_bytes()==b"BROKEN\n","original fixture mutation")
    need(time.monotonic()<=deadline,"trial deadline")
    return {"language":language,"case":case,"arm":arm,"passed":True,"final":final["status"],"accepted":final["accepted"],
        "attempts":len(receipts),"http_requests":server.count,"run_ids":[r["run_id"] for r in receipts],
        "configuration_digests":[r["candidate"]["configuration_digest"] for r in receipts],"elapsed_to_checks_seconds":time.monotonic()-started}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("canonical","r0","native-python","output"): parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--rep",type=int,choices=(1,2,3),required=True)
    a=parser.parse_args()
    a.canonical=a.canonical.resolve(strict=True)
    a.r0=a.r0.resolve(strict=True)
    a.native_python=a.native_python.absolute()
    a.output=a.output.absolute()
    a.output.mkdir(parents=True)
    need(git(a.canonical,"rev-parse","HEAD")==P["runner"],"canonical revision")
    need(git(a.r0,"rev-parse","HEAD")==P["r0"],"R0 revision")
    need(os.access(a.canonical/"qualification/run_task.py",os.X_OK),"R37 runner mode")
    source_root=HERE.parents[1]
    need(git(source_root,"rev-parse","HEAD")==os.environ["LOCAL_PRO_R1_SOURCE"],"R1 source revision")
    source={}
    for root,paths in [(a.canonical,["qualification/run_task.py","qualification/reduce_evidence.py","qualification/endpoint_policy.py",
        "qualification/adapters/openworker_projected.py","qualification/adapters/tool_repeat_limit.py","qualification/adapters/local_openai_route.py",
        "qualification/adapters/tool_result_observations.py","qualification/adapters/response_usage_observations.py",
        "qualification/tests/test_openworker_loopback_native.py","qualification/tasks/text-repair-v0/task.json",
        "qualification/tasks/text-repair-v0/verify.py","qualification/tasks/text-repair-v0/fixture/value.txt"]),
        (a.r0,["qualification/local_pro_r0/profile.py","qualification/local_pro_r0/independent_acceptance.py"]),
        (source_root,["qualification/local_pro_r1/"+x for x in ["campaign.py","native_actor.py","final_oracle.py","protocol.json"]])]:
        for p in paths: source[p]=checked_source(root,p)
    profile=module(a.r0/"qualification/local_pro_r0/profile.py","r0_profile")
    acceptance=module(a.r0/"qualification/local_pro_r0/independent_acceptance.py","r0_acceptance")
    wire=module(a.canonical/"qualification/tests/test_openworker_loopback_native.py","native_wire_fixture")
    identity=wire.native_identity(a.native_python)
    dump(a.output/"provenance.json",{"source_commit":os.environ["LOCAL_PRO_R1_SOURCE"],"canonical":P["runner"],"r0":P["r0"],
         "source_sha256":source,"native_identity":identity,"scope":P["scope"]})
    rows=[]
    rotate=lambda xs,n:xs[n:]+xs[:n]
    for lang in rotate(list(P["languages"]),a.rep-1):
        for i,case in enumerate(P["cases"]):
            for arm in rotate(P["arms"],(a.rep-1+i)%3):
                path=a.output/f"{lang}--{case}--{arm}"
                try: row=run_trial(a,profile,acceptance,wire,lang,case,arm,path)
                except Exception as e:
                    row={"language":lang,"case":case,"arm":arm,"passed":False,"error":type(e).__name__,"detail":str(e)}
                    print(traceback.format_exc(),flush=True)
                rows.append(row)
                print(json.dumps(row,ensure_ascii=False,sort_keys=True),flush=True)
                if path.is_dir(): dump(path/"trial.json",row)
    valid=[r for r in rows if r["passed"]]
    allids=[x for r in valid for x in r["run_ids"]]
    passed=len(valid)==27 and len(allids)==len(set(allids))==30 and sum(r["http_requests"] for r in valid)==72
    passed=passed and len({d for r in valid for d in r["configuration_digests"]})==1
    summary={"rep":a.rep,"scope":P["scope"],"passed":passed,"rows":rows,"expected_trials":27,"passed_trials":len(valid),
        "canonical_calls":len(allids),"scripted_http_requests":sum(r["http_requests"] for r in valid),"model_inference_calls":0,"semantic_task_families":1,
        "final_counts":{s:sum(r["final"]==s for r in valid) for s in ["PASS","FAIL","NOT_EVALUATED"]}}
    dump(a.output/"summary.json",summary)
    members={p.relative_to(a.output).as_posix():{"sha256":sha(p.read_bytes()),"bytes":p.stat().st_size} for p in sorted(a.output.rglob("*")) if p.is_file()}
    dump(a.output/"manifest.json",{"schema_version":1,"files":members})
    print(json.dumps({k:v for k,v in summary.items() if k!="rows"},sort_keys=True),flush=True)
    return 0 if passed else 1
if __name__=="__main__": raise SystemExit(main())
