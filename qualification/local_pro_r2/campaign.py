#!/usr/bin/env python3
"""Actual native Qwen CPU pilot: original harness vs R0 control vs repair."""
import argparse,hashlib,importlib.util,json,math,os,shutil,subprocess,sys,time,traceback,urllib.request
from pathlib import Path
HERE=Path(__file__).resolve().parent
P=json.loads((HERE/"protocol.json").read_text(encoding="utf-8"))
def need(ok,message):
    if not ok: raise ValueError(message)
def sha(b): return hashlib.sha256(b).hexdigest()
def save(p,x):
    with p.open("x",encoding="utf-8") as f: json.dump(x,f,indent=2,sort_keys=True,ensure_ascii=False,allow_nan=False);f.write("\n")
def read(p): return json.loads(p.read_text(encoding="utf-8"))
def git(root,*args): return subprocess.check_output(["git","-C",str(root),*args],text=True).strip()
def bind(root,rel):
    b=(root/rel).read_bytes()
    need(b==subprocess.check_output(["git","-C",str(root),"cat-file","blob","HEAD:"+rel]),"source mutated: "+rel)
    return sha(b)
def loadmodule(path,name):
    spec=importlib.util.spec_from_file_location(name,path);obj=importlib.util.module_from_spec(spec)
    sys.modules[name]=obj;spec.loader.exec_module(obj);return obj
def model():
    with urllib.request.urlopen("http://127.0.0.1:11434/api/tags",timeout=8) as r:
        m=next((x for x in json.load(r)["models"] if x.get("name")==P["model"]),None)
    need(m and m["digest"].removeprefix("sha256:")==P["model_digest"],"pinned model mismatch")
    return {"name":m["name"],"digest":m["digest"],"size_bytes":m["size"]}
def freeze_native(snapshot,trial,paths):
    old=read(snapshot/"snapshot_manifest.json")
    need(set(old["files"])==set(paths),"snapshot file set mismatch")
    dest=trial/"native-frozen";dest.mkdir()
    new={"schema_version":1,"files":{}}
    for path in paths:
        obj=old["files"][path]
        need(obj.get("present") is True,"output missing")
        b=(snapshot/path).read_bytes()
        need(obj["sha256"]=="sha256:"+sha(b) and obj["size_bytes"]==len(b),"snapshot integrity violation")
        p=dest/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
        new["files"][path]={"present":True,"sha256":sha(b),"size_bytes":len(b)}
    save(trial/"native-manifest.json",new)
    return dest,new,sha(json.dumps(new,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode())
def trial(a,profile,acceptance,arm,directory):
    began=time.monotonic();deadline=began+P["trial_budget_seconds"]
    directory.mkdir()
    original=a.canonical/"qualification/tasks"/a.task
    task=directory/"development-task"
    shutil.copytree(original,task)
    decl=read(task/"task.json")
    need(decl["id"]==a.task and decl["limits"]["wall_seconds"]>0,"task mismatch")
    decl["limits"]["wall_seconds"]=min(decl["limits"]["wall_seconds"],P["task_per_attempt_wall_seconds"])
    decl["verifier"]="dev_verify.py"
    (task/"task.json").write_text(json.dumps(decl,indent=2,sort_keys=True,ensure_ascii=False)+"\n",encoding="utf-8")
    (task/"dev_verify.py").write_text("import subprocess,sys\nraise SystemExit(subprocess.run([sys.executable,"
       +repr(str(HERE/"development.py"))+",sys.argv[1],"+repr(a.task)
       +"],check=False,timeout=10).returncode)\n",encoding="utf-8")
    candidate={"harness":{"name":"openworker","version":P["harness_source"],"artifact_ref":P["harness_artifact"]},
        "model":{"provider":"ollama","id":P["model"],"artifact_ref":"ollama-sha256:"+P["model_digest"]},
        "toolset":decl["projected_tools"],
        "configuration":{"max_tokens":2048,"max_iterations":4,"reasoning_effort":"none",
                         "context":32768,"tool_repeat_limit":2,"scope":"real-public-cpu"}}
    save(directory/"candidate.json",candidate)
    native=[sys.executable,str(HERE/"native_actor.py"),str(a.native_python),
            str(a.canonical/"qualification/adapters/openworker_projected.py")]
    request={"repo_root":str(a.canonical),"task_dir":str(task),
       "candidate_metadata":str(directory/"candidate.json"),"candidate_command":native,
       "repair_command":native,"output_dir":str(directory/"profile"),
       "source_commit":P["canonical"],"substrate_id":"public-linux-x64-real-cpu-r2",
       "budget_seconds":deadline-time.monotonic(),"closeout_reserve_seconds":P["closeout_reserve_seconds"],
       "max_attempts":2 if arm=="repair" else 1}
    save(directory/"request.json",request)
    final={"status":"NOT_EVALUATED","accepted":False}
    selected=None
    attempts=[]
    if arm=="native":
        cap=min(decl["limits"]["wall_seconds"],math.floor(deadline-time.monotonic()-P["closeout_reserve_seconds"]-1))
        need(cap>0,"native budget admission")
        args=[sys.executable,str(a.canonical/"qualification/run_task.py"),"--task-commit",P["canonical"],
            "--substrate-profile-id","public-linux-x64-real-cpu-r2",
            "--substrate-profile-commit",P["canonical"],
            "--candidate-env-mode","minimal","--timeout-override",str(cap),
            "--snapshot-dir",str(directory/"native-snapshot"),"--diagnostics",str(directory/"native-diagnostics.json"),
            str(task),str(directory/"candidate.json"),str(directory/"native-receipt.json"),"--",*native]
        with (directory/"native-runner.stdout").open("wb") as out,(directory/"native-runner.stderr").open("wb") as err:
            proc=subprocess.run(args,cwd=a.canonical,stdout=out,stderr=err,
                timeout=max(.01,deadline-time.monotonic()-P["closeout_reserve_seconds"]),check=False)
        receipt=read(directory/"native-receipt.json");attempts=[receipt]
        obs=receipt["observation"];need(proc.returncode==(0 if obs["success"] else 1),"native exit/receipt mismatch")
        if obs["termination_class"] in {"semantic-success","semantic-failure"}:
            try: selected=freeze_native(directory/"native-snapshot",directory,decl["allowed_write_paths"])
            except (ValueError,OSError,KeyError): pass
        status="FROZEN" if selected else "NOT_FROZEN"
        save(directory/"native-control.json",{"status":status,"runner_exit":proc.returncode})
    else:
        request["budget_seconds"]=deadline-time.monotonic()
        result=profile.run_profile(request)
        attempts=[a.get("receipt") for a in result["attempts"]]
        status=result["status"]
        if status=="FROZEN":
            artifact=result["artifact"]
            selected=(Path(artifact["directory"]),read(Path(artifact["manifest_path"])),artifact["manifest_sha256"])
        save(directory/"profile-control.json",result)
    if selected and deadline-time.monotonic()>0:
        final=acceptance.evaluate_frozen(*selected,
            [sys.executable,str(HERE/"final_oracle.py"),str(a.canonical),a.task],deadline-time.monotonic())
    save(directory/"final-acceptance.json",final)
    reports=[]
    for receipt in attempts:
        if not isinstance(receipt,dict):
            reports.append({"status":"NO_CANONICAL_RECEIPT"});continue
        obs=receipt["observation"]
        reports.append({"run_id":receipt["run_id"],"model_id":receipt["candidate"]["model"].get("id"),
            "model_artifact":receipt["candidate"]["model"].get("artifact_ref"),
            "configuration_digest":receipt["candidate"]["configuration_digest"],
            "development_success":obs["success"],"termination":obs.get("termination_class"),
            "failure_class":obs.get("failure_class"),"timed_out":obs.get("timed_out"),
            "candidate_exit":obs.get("candidate_exit_code"),"development_exit":obs.get("verifier_exit_code"),
            "model_calls_started":obs.get("workload",{}).get("model_calls_started"),
            "model_rounds":obs.get("workload",{}).get("model_rounds"),
            "input_tokens":obs.get("input_tokens"),"output_tokens":obs.get("output_tokens"),
            "candidate_wall_seconds":obs.get("wall_seconds")})
    need(len(reports)<=2 and (arm=="repair" or len(reports)<=1),"attempt overflow")
    out={"task":a.task,"arm":arm,"block":a.block,"scope":P["scope"],
       "controller_status":status,"final_status":final["status"],"accepted":bool(final["accepted"]),
       "attempts":reports,"attempts_started":len(reports),
       "wall_prefix_seconds":time.monotonic()-began,"task_wall_cap_seconds":decl["limits"]["wall_seconds"],
       "trial_budget_seconds":P["trial_budget_seconds"],"original_task_sha256":sha((original/"task.json").read_bytes()),
       "development_task_sha256":sha((task/"task.json").read_bytes())}
    save(directory/"trial-result.json",out)
    return out
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("canonical","r0","native-python","output"):parser.add_argument("--"+k,required=True,type=Path)
    parser.add_argument("--task",choices=P["tasks"],required=True)
    parser.add_argument("--block",type=int,choices=(1,2),required=True)
    a=parser.parse_args()
    a.canonical=a.canonical.resolve(strict=True);a.r0=a.r0.resolve(strict=True)
    a.native_python=a.native_python.absolute();a.output=a.output.absolute()
    a.output.mkdir(parents=True,exist_ok=False)
    need(git(a.canonical,"rev-parse","HEAD")==P["canonical"],"canonical revision")
    need(git(a.r0,"rev-parse","HEAD")==P["controller"],"controller revision")
    need(git(HERE.parents[1],"rev-parse","HEAD")==os.environ["LOCAL_PRO_R2_SOURCE"],"R2 revision")
    refs={}
    for root,paths in [(a.canonical,["qualification/run_task.py","qualification/reduce_evidence.py",
        "qualification/endpoint_policy.py","qualification/adapters/openworker_projected.py",
        "qualification/adapters/tool_repeat_limit.py","qualification/adapters/response_usage_observations.py",
        "qualification/tasks/"+a.task+"/task.json","qualification/tasks/"+a.task+"/verify.py"]),
        (a.r0,["qualification/local_pro_r0/profile.py","qualification/local_pro_r0/independent_acceptance.py"]),
        (HERE.parents[1],["qualification/local_pro_r2/"+x for x in ["protocol.json","campaign.py","development.py",
                    "native_actor.py","final_oracle.py"]])]:
        for rel in paths:refs[root.name+":"+rel]=bind(root,rel)
    ident=model()
    save(a.output/"provenance.json",{"source_sha256":refs,"source_revision":os.environ["LOCAL_PRO_R2_SOURCE"],
        "canonical":P["canonical"],"r0":P["controller"],"model":ident,"task":a.task,"block":a.block})
    profile=loadmodule(a.r0/"qualification/local_pro_r0/profile.py","r0_profile")
    acceptance=loadmodule(a.r0/"qualification/local_pro_r0/independent_acceptance.py","r0_acceptance")
    arms=list(P["arms"]);arms=arms[a.block-1:]+arms[:a.block-1]
    rows=[]
    for arm in arms:
        try: row=trial(a,profile,acceptance,arm,a.output/arm)
        except Exception as e:
            row={"task":a.task,"arm":arm,"block":a.block,"scope":P["scope"],
                 "controller_status":"UNKNOWN","final_status":"NOT_EVALUATED","accepted":False,
                 "attempts":[],"error":type(e).__name__,"detail":str(e)}
            print(traceback.format_exc(),flush=True)
        rows.append(row)
        print(json.dumps({k:v for k,v in row.items() if k!="attempts"},sort_keys=True),flush=True)
    result={"schema":"local-pro-r2-real-screen-v1","scope":P["scope"],"task":a.task,"block":a.block,
        "arms":rows,"complete_arms":sum("error" not in r for r in rows),
        "started_model_calls":sum(o.get("model_calls_started") or 0
            for r in rows for o in r.get("attempts",[]) if isinstance(o,dict)),
        "accepted_arms":sum(r["accepted"] for r in rows),"production_admission":"NOT_ESTABLISHED"}
    save(a.output/"summary.json",result)
    members={p.relative_to(a.output).as_posix():{"sha256":sha(p.read_bytes()),"size":p.stat().st_size}
        for p in sorted(a.output.rglob("*")) if p.is_file()}
    save(a.output/"evidence-manifest.json",members)
    print(json.dumps({k:v for k,v in result.items() if k!="arms"},sort_keys=True),flush=True)
    return 0 if result["complete_arms"]==3 else 1
if __name__=="__main__":raise SystemExit(main())
