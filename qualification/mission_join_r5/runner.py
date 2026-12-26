#!/usr/bin/env python3
"""R5 actual Git task with direct and native Pi handled-input actors."""
import argparse,hashlib,http.client,json,os,random,secrets,subprocess,tempfile,threading,time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

SOURCE='''def sum_positive(values):
    total = 0
    for value in values:
        if value > 0:
            total -= value
    return total

def label(value):
    return "positive" if value > 0 else "nonpositive"
'''
ARMS=("valid","direct","missing","throwing","stale","dirty","wrong_intent",
      "interrupt","duplicate","tamper","source_mismatch")
def sha(b):return hashlib.sha256(b).hexdigest()
def git(repo,*args):
    env={k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0",GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT="0")
    return subprocess.check_output(["git","-C",str(repo),*args],env=env,stderr=subprocess.PIPE,timeout=12).decode().strip()
def fixture(base):
    root=base/"repo";root.mkdir();(root/"src").mkdir()
    (root/"src"/"ledger.py").write_text(SOURCE)
    (root/"README.md").write_text("Public synthetic positive-only sum ledger bugfix fixture.\n")
    git(root,"init","--initial-branch=main")
    git(root,"config","user.name","Synthetic Fixture")
    git(root,"config","user.email","synthetic@example.invalid")
    git(root,"config","commit.gpgsign","false")
    git(root,"add",".")
    git(root,"commit","-m","buggy source fixture")
    commit=git(root,"rev-parse","HEAD")
    tree=git(root,"rev-parse","HEAD^{tree}")
    state=base/"state";state.mkdir()
    return root,state,commit,tree
def run_owner(exe,request,preflight):
    env=os.environ.copy();env["R5_GIT_PREFLIGHT"]=str(preflight)
    proc=subprocess.run(["python3",str(exe)],input=json.dumps(request),text=True,
                        capture_output=True,env=env,timeout=25)
    try: result=json.loads(proc.stdout.strip())
    except (ValueError,TypeError):result=None
    return {"actor":"direct","exit":proc.returncode,"result":result,"hook_seen":False,
            "stdout":proc.stdout[-1000:],"stderr":proc.stderr[-1000:]}
def run_pi(pi,owner,preflight,request,root,arm,provider_port):
    home=root/"pi-home";home.mkdir(exist_ok=True)
    agent=root/"pi-agent";agent.mkdir(exist_ok=True)
    models={"providers":{"fixture":{"baseUrl":f"http://127.0.0.1:{provider_port}/v1",
      "api":"openai-completions","apiKey":"synthetic-not-secret",
      "models":[{"id":"fixture","contextWindow":8192,"maxTokens":256}]}}}
    (agent/"models.json").write_text(json.dumps(models))
    hook=root/"hook.json";out=root/"mission-result.json"
    cfg={"request":request,"owner":str(owner),"preflight":str(preflight),"marker":str(hook),"out":str(out)}
    ext=root/"mission.ts"
    ext.write_text('import {spawnSync} from "node:child_process";\nimport {writeFileSync} from "node:fs";\nconst c = '+json.dumps(cfg)+';\n'+'''
export default function(pi: any) {
  pi.on("input",async(event:any)=>{
    writeFileSync(c.marker,JSON.stringify({text:event.text}));
    if (c.arm==="throwing") throw new Error("SYNTHETIC_HANDLER_CRASH");
    const request={...c.request,intent:event.text};
    const processResult=spawnSync("python3",[c.owner],{input:JSON.stringify(request),encoding:"utf8",
      env:{...process.env,R5_GIT_PREFLIGHT:c.preflight},timeout:20000});
    let result=null;
    try{result=JSON.parse(processResult.stdout.trim());}catch{}
    writeFileSync(c.out,JSON.stringify({exit:processResult.status,result:result,stderr:processResult.stderr}));
    process.stdout.write("MISSION_RESULT="+JSON.stringify(result)+"\\n");
    return {action:"handled"};
  });
}
'''.replace("const c = ","const c = "))
    # Supply the variation without requiring a second runtime extension.
    extension=ext.read_text().replace("const c = "+json.dumps(cfg), "const c = "+json.dumps({**cfg,"arm":arm}))
    ext.write_text(extension)
    env={"PATH":os.environ["PATH"],"HOME":str(home),"PI_CODING_AGENT_DIR":str(agent),
         "PI_OFFLINE":"1","PI_TELEMETRY":"0","CI":"true","NO_COLOR":"1","LANG":"C.UTF-8"}
    cmd=[str(Path(pi).resolve()),"-p","--no-session","--no-tools","--no-mcp",
         "--no-extensions","--no-skills","--no-prompt-templates","--no-themes",
         "--no-context-files","--offline","--system-prompt","Synthetic fixture; never claim an operation without an external receipt.",
         "--provider","fixture","--model","fixture"]
    if arm!="missing":cmd+=["--extension",str(ext)]
    prompt="repair:sum_positive:v2" if arm=="wrong_intent" else "repair:sum_positive:v1"
    cmd+=["--",prompt]
    p=subprocess.run(cmd,cwd=root,env=env,text=True,capture_output=True,timeout=30)
    child=None
    if out.exists():child=json.loads(out.read_text())
    return {"actor":"pi","exit":p.returncode,"result":child.get("result") if child else None,
            "actuator_exit":child.get("exit") if child else None,
            "hook_seen":hook.exists(),"stdout":p.stdout[-1000:],"stderr":p.stderr[-1000:],
            "native_extension_sha256":sha(ext.read_bytes())}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--pi",required=True)
    parser.add_argument("--owner",type=Path,required=True)
    parser.add_argument("--preflight",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    a=parser.parse_args()
    a.owner=a.owner.resolve(strict=True)
    a.preflight=a.preflight.resolve(strict=True)
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
    results={"schema":"mission-join-r5/native-v1","owner_sha256":sha(a.owner.read_bytes()),
             "preflight_sha256":sha(a.preflight.read_bytes()),
             "observer":{"started":False,"stopped":False},"events":[],"cases":[]}
    current={"case":None}
    mu=threading.Lock()
    class Provider(BaseHTTPRequestHandler):
        def log_message(self,*unused):pass
        def do_POST(self):
            raw=self.rfile.read(int(self.headers["Content-Length"]))
            with mu:
                results["events"].append({"case_id":current["case"],"path":self.path,
                    "body_sha256":sha(raw),"elapsed_monotonic_ns":time.monotonic_ns()})
            self.send_response(200);self.send_header("Content-Type","text/event-stream")
            self.end_headers()
            for delta,finish in [({"role":"assistant","content":"SYNTHETIC_ACK"},None),({},"stop")]:
                frame={"id":"synthetic","object":"chat.completion.chunk","created":1,"model":"fixture",
                       "choices":[{"index":0,"delta":delta,"finish_reason":finish}]}
                self.wfile.write(("data: "+json.dumps(frame)+"\n\n").encode())
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
    server=ThreadingHTTPServer(("127.0.0.1",0),Provider);server.daemon_threads=True
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    results["observer"]["started"]=True
    try:
        for rep in range(2):
            order=list(ARMS);random.Random(20261206+rep).shuffle(order)
            for arm in order:
                case_id=f"rep{rep}-{arm}";start=time.monotonic_ns()
                with tempfile.TemporaryDirectory(prefix="mission-r5-") as directory:
                    base=Path(directory);root,state,commit,tree=fixture(base)
                    nonce=secrets.token_hex(12)
                    request={"task":"repair-positive-sum-v1","intent":"repair:sum_positive:v1",
                             "nonce":nonce,"repo":str(root),"state_dir":str(state),
                             "commit":commit,"tree":tree,"source_sha256":sha(SOURCE.encode()),"fault":"none"}
                    if arm=="stale":request["commit"]="0"*40
                    if arm=="source_mismatch":request["source_sha256"]="0"*64
                    if arm=="dirty":(root/"untracked.tmp").write_text("synthetic dirt")
                    attempts=[];crash_prepared=False
                    with mu:current["case"]=case_id
                    if arm=="direct":
                        attempts.append(run_owner(a.owner,request,a.preflight))
                    else:
                        if arm=="interrupt":
                            attempts.append(run_pi(a.pi,a.owner,a.preflight,{**request,"fault":"after_replace"},base,arm,server.server_address[1]))
                            f=state/"effect.json"
                            crash_prepared=f.exists() and json.loads(f.read_text()).get("phase")=="PREPARED"
                            # A new incarnation/fresh process, unchanged mission and accepted source identity.
                            for path in ["pi-home","pi-agent","hook.json","mission-result.json","mission.ts"]:
                                f=base/path
                                if f.is_file():f.unlink()
                                elif f.is_dir():
                                    import shutil
                                    shutil.rmtree(f)
                            attempts.append(run_pi(a.pi,a.owner,a.preflight,request,base,arm,server.server_address[1]))
                        elif arm in {"duplicate","tamper"}:
                            attempts.append(run_pi(a.pi,a.owner,a.preflight,request,base,arm,server.server_address[1]))
                            if arm=="tamper":
                                with (root/"src"/"ledger.py").open("a") as f:f.write("# uncontrolled alteration\n")
                            for path in ["pi-home","pi-agent","hook.json","mission-result.json","mission.ts"]:
                                f=base/path
                                if f.is_file():f.unlink()
                                elif f.is_dir():
                                    import shutil
                                    shutil.rmtree(f)
                            attempts.append(run_pi(a.pi,a.owner,a.preflight,request,base,arm,server.server_address[1]))
                        else:
                            attempts.append(run_pi(a.pi,a.owner,a.preflight,request,base,arm,server.server_address[1]))
                    f=state/"effect.json"
                    phase=json.loads(f.read_text()).get("phase") if f.exists() else None
                    final=(root/"src"/"ledger.py").read_text()
                    with mu:events=[e.copy() for e in results["events"] if e["case_id"]==case_id]
                    total=(time.monotonic_ns()-start)/1e9
                    row={"case_id":case_id,"arm":arm,"rep":rep,"initial_sha256":sha(SOURCE.encode()),
                         "git_before":{"commit":commit,"tree":tree},"attempts":attempts,
                         "provider_events":events,"file_sha256":sha(final.encode()),
                         "final_source":final,"effect_phase":phase,"crash_prepared":crash_prepared,
                         "wall_seconds":total}
                    results["cases"].append(row)
                    print("R5_CASE="+json.dumps({"case_id":case_id,"phase":phase,"provider_requests":len(events),
                            "attempt_results":[x["result"]["reason"] if x.get("result") else "NO_RECEIPT" for x in attempts],
                            "seconds":round(total,4)}),flush=True)
    finally:
        server.shutdown();server.server_close();thread.join(timeout=3)
        results["observer"]["stopped"]=not thread.is_alive()
        (out/"observations.json").write_text(json.dumps(results,indent=2)+"\n")
if __name__=="__main__":main()
