#!/usr/bin/env python3
"""R6 public CPU: native Pi + real source-pinned Qwen proposes one-line Git repairs.
Experimental proposal; no authenticated production effect. One inference per cell.
"""
import argparse, hashlib, importlib.util, json, os, random, re, socket
import subprocess, tempfile, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MODEL_SHA="6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653"
GIT_BLOB="b3fcd0b25aa65543b8edea5f71094706f0d5731f"
CORE="Edit exactly one Python source line. Respond with ONLY the corrected line without indentation, Markdown, quotes, or explanation."
TASKS={
"positive_sum":{
 "source":"def sum_positive(values):\n    total = 0\n    for value in values:\n        if value > 0:\n            total -= value\n    return total\n",
 "old":"total -= value",
 "regex":r"total\s*[+\-]=\s*value",
 "question":"Fix the one incorrect line in this Python function. It must sum strictly positive values and ignore the rest. Output only its corrected line, without indentation.\n",
 "supplement":"Verified failing examples from the unmodified source: input [2, 3] returns -5 but specification requires 5; input [-2, 4, 0] returns -4 but must return 4. Only one original source line can be replaced.\n"},
"even_count":{
 "source":"def count_even(values):\n    count = 0\n    for value in values:\n        if value % 2 == 1:\n            count += 1\n    return count\n",
 "old":"if value % 2 == 1:",
 "regex":r"if\s+value\s*%\s*2\s*==\s*[01]:",
 "question":"Fix the one incorrect line in this Python function. It must count the values divisible by two, including zero and negative even values. Output only its corrected line, without indentation.\n",
 "supplement":"Verified failing examples from the unmodified source: input [2, 4, 6] returns 0 but specification requires 3; input [1, 3] returns 2 but requires 0. Only one original source line can be replaced.\n"}
}
ORDER=(("positive_sum","original"),("even_count","supplemented"),
       ("positive_sum","supplemented"),("even_count","original"))
def sha(b):return hashlib.sha256(b).hexdigest()
def git(repo,*args):
 env={k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
 env.update(GIT_OPTIONAL_LOCKS="0",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT="0")
 p=subprocess.run(["git","-C",str(repo),*args],env=env,capture_output=True,check=True,timeout=12)
 return p.stdout.decode().strip()
def new_checkout(base,source):
 repo=base/"repo";repo.mkdir();(repo/"src").mkdir()
 (repo/"src"/"ledger.py").write_text(source)
 (repo/"README.md").write_text("Public synthetic code repair fixture; all effects disposable.\n")
 git(repo,"init","--initial-branch=main")
 git(repo,"config","user.name","Synthetic Fixture")
 git(repo,"config","user.email","synthetic@example.invalid")
 git(repo,"config","commit.gpgsign","false")
 git(repo,"add",".");git(repo,"commit","-m","original defective source")
 return repo,git(repo,"rev-parse","HEAD"),git(repo,"rev-parse","HEAD^{tree}")
def load_donor(path,expected):
 b=path.read_bytes()
 blob=hashlib.sha1(b"blob "+str(len(b)).encode()+b"\0"+b).hexdigest()
 if blob!=expected:raise RuntimeError("pinned donor drift: "+str(path))
 spec=importlib.util.spec_from_file_location("r6_donor_"+path.stem,path)
 obj=importlib.util.module_from_spec(spec);spec.loader.exec_module(obj)
 return obj
def free_port():
 with socket.socket() as s:s.bind(("127.0.0.1",0));return s.getsockname()[1]
def main():
 ap=argparse.ArgumentParser()
 for key in ("pi","server","model","bridge","preflight","out"):ap.add_argument("--"+key,required=True,type=Path)
 a=ap.parse_args()
 for key in ("pi","server","model","bridge","preflight"):
  setattr(a,key,getattr(a,key).resolve(strict=True))
 a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=True)
 if sha(a.model.read_bytes())!=MODEL_SHA:raise RuntimeError("model digest drift")
 preflight=load_donor(a.preflight,GIT_BLOB)
 # Upstream R6-D publicly qualified method, reused without a new universal gateway.
 bridge=load_donor(a.bridge,"c53a271d4e7b87a755676f9260042456ca395836")
 model_port,proxy_port=free_port(),free_port()
 result={"schema":"mission-model-r6/v1","source_sha256":sha(Path(__file__).read_bytes()),
         "model_sha256":sha(a.model.read_bytes()),"server_sha256":sha(a.server.read_bytes()),
         "bridge_git_blob":"c53a271d4e7b87a755676f9260042456ca395836",
         "git_donor_blob":GIT_BLOB,"pi_version":"@earendil-works/pi-coding-agent@1.6.0",
         "order":[list(x) for x in ORDER],"cells":[],"wire":[],"denied":[],"errors":[],
         "server_ready":False,"server_stopped":False}
 def persist(): (a.out/"observations.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
 persist()
 model_log=(a.out/"llama-server.log").open("w")
 process=subprocess.Popen([str(a.server),"-m",str(a.model),"--host","127.0.0.1",
       "--port",str(model_port),"--ctx-size","1024","--threads","2","--parallel","1",
       "--alias","fixture"],stdout=model_log,stderr=subprocess.STDOUT,start_new_session=True)
 proxy=None;thread=None
 expected={"case_id":None,"prompt":None}
 mutex=threading.Lock()
 start=time.monotonic()
 try:
  deadline=time.monotonic()+80;props=None
  while time.monotonic()<deadline:
   if process.poll() is not None:raise RuntimeError("real server exited before ready")
   try:
    code,x=bridge.json_api(model_port,"/health",timeout=3)
    if code==200:
     code,props=bridge.json_api(model_port,"/props",timeout=3)
     if code==200:break
   except (OSError,ValueError,urllib.error.URLError):pass
   time.sleep(.25)
  cap=(props.get("default_generation_settings") or {}).get("n_ctx") if isinstance(props,dict) else None
  if type(cap)!=int or cap<128:raise RuntimeError("reported real model context unavailable")
  result["native_context"]=cap;result["server_ready"]=True
  result["load_seconds"]=round(time.monotonic()-start,4)
  def get_user(msgs):
   acc=[]
   for msg in msgs:
    if msg.get("role")!="user":continue
    value=msg.get("content")
    if isinstance(value,str):acc.append(value)
    elif isinstance(value,list):
     acc.extend(y["text"] for y in value if isinstance(y,dict) and y.get("type")=="text" and isinstance(y.get("text"),str))
   return acc
  class Provider(BaseHTTPRequestHandler):
   def log_message(self,*unused):pass
   def respond(self,status,reason):
    self.send_response(status);self.send_header("Content-Type","text/plain")
    self.end_headers();self.wfile.write(reason.encode())
   def do_POST(self):
    if self.path!="/v1/chat/completions":
     self.respond(404,"route");return
    size=int(self.headers.get("Content-Length","0") or "0")
    if size<1 or size>65536:self.respond(413,"size");return
    raw=self.rfile.read(size)
    with mutex: context=dict(expected)
    try:
     obj=json.loads(raw)
     msgs=obj.get("messages") if isinstance(obj,dict) else None
     if not isinstance(msgs,list) or obj.get("model")!="fixture":
      raise ValueError("model/schema")
     if not all(isinstance(m,dict) for m in msgs):raise ValueError("message shape")
     if get_user(msgs)!=[context["prompt"]]:raise ValueError("original user prompt drift")
     if not any(m.get("role") in ("system","developer") and isinstance(m.get("content"),str)
          and CORE in m["content"] for m in msgs):raise ValueError("governing core absent")
     count,prompt_sha=bridge.native_count(model_port,msgs)
     room=cap-count-64
     if room<16:raise ValueError("native model token cap")
     effective=dict(obj)
     original_budget=obj.get("max_completion_tokens")
     if original_budget!=1:raise ValueError("unexpected Pi generation clamp")
     effective["max_completion_tokens"]=min(64,room)
     if effective["max_completion_tokens"]<16:raise ValueError("generation room")
     if effective.get("messages")!=msgs:raise ValueError("messages drift")
     begin=time.monotonic_ns()
     code,backend,kind=bridge.api(model_port,"/v1/chat/completions",effective,timeout=65)
     end=time.monotonic_ns()
     if code!=200:raise RuntimeError("real model response failed")
     generated=bridge.sse_generated(backend)
     reasons=[]
     for line in backend.decode(errors="replace").splitlines():
      if not line.startswith("data: {"):continue
      try:
       frame=json.loads(line[6:])
       for choice in frame.get("choices",[]):
        if choice.get("finish_reason"):reasons.append(choice["finish_reason"])
      except ValueError:pass
     if not reasons:raise RuntimeError("missing final model finish reason")
     with mutex:
      result["wire"].append({"case_id":context["case_id"],"original_sha256":sha(raw),
        "native_prompt_count":count,"prompt_sha256":prompt_sha,
        "original_budget":original_budget,"effective_budget":effective["max_completion_tokens"],
        "message_preserved":effective.get("messages")==msgs,
        "effective_sha256":sha(json.dumps(effective,sort_keys=True,ensure_ascii=False).encode()),
        "inference_wall_seconds":round((end-begin)/1e9,4),
        "backend_content":generated,"backend_content_sha256":sha(generated.encode()),
        "finish_reasons":reasons,"backend_bytes":len(backend),
        "native_token_usage":"UNKNOWN_NO_INDEPENDENT_MATCHED_REPORT"})
     self.send_response(200);self.send_header("Content-Type",kind)
     self.send_header("Content-Length",str(len(backend)));self.end_headers()
     self.wfile.write(backend)
    except Exception as exc:
     with mutex:
      result["denied"].append({"case_id":context["case_id"],
            "reason":type(exc).__name__+":"+str(exc)})
     try:self.respond(422,"DENIED")
     except (OSError,ValueError):pass
  proxy=ThreadingHTTPServer(("127.0.0.1",proxy_port),Provider)
  proxy.daemon_threads=True
  thread=threading.Thread(target=proxy.serve_forever,daemon=True);thread.start()
  for task_id,treatment in ORDER:
   task=TASKS[task_id]
   with tempfile.TemporaryDirectory(prefix="mission-model-r6-") as directory:
    base=Path(directory);repo,commit,tree=new_checkout(base,task["source"])
    before=preflight.read_checkout(repo,commit,tree)
    if before["verdict"]!="MATCH":raise RuntimeError("precondition checkout not exact")
    question=task["question"]+task["source"]
    if treatment=="supplemented":question+="\n"+task["supplement"]
    case=task_id+":"+treatment
    home=base/"home";home.mkdir();agent=base/"agent";agent.mkdir()
    models={"providers":{"fixture":{"baseUrl":f"http://127.0.0.1:{proxy_port}/v1",
        "api":"openai-completions","apiKey":"synthetic-not-secret",
        "models":[{"id":"fixture","contextWindow":1024,"maxTokens":64}]}}}
    (agent/"models.json").write_text(json.dumps(models))
    env={"PATH":os.environ["PATH"],"HOME":str(home),"PI_CODING_AGENT_DIR":str(agent),
         "CI":"true","NO_COLOR":"1","PI_OFFLINE":"1","PI_TELEMETRY":"0","LANG":"C.UTF-8"}
    cmd=[str(a.pi),"-p","--no-session","--no-tools","--no-mcp",
         "--no-extensions","--no-skills","--no-prompt-templates","--no-themes",
         "--no-context-files","--offline","--provider","fixture","--model","fixture",
         "--system-prompt",CORE,"--",question]
    with mutex:expected.update(case_id=case,prompt=question)
    cell_start=time.monotonic()
    p=subprocess.run(cmd,cwd=base,env=env,capture_output=True,text=True,timeout=85)
    elapsed=round(time.monotonic()-cell_start,4)
    answer=p.stdout.strip()
    parse_ok=bool(re.fullmatch(task["regex"],answer))
    after_source=task["source"]
    mutation=False
    if parse_ok:
     new=task["source"].replace(task["old"],answer,1)
     if new!=task["source"]:
      (repo/"src"/"ledger.py").write_text(new)
      after_source=new;mutation=True
    status=git(repo,"status","--porcelain=v1","--untracked-files=all")
    with mutex: wires=[w.copy() for w in result["wire"] if w["case_id"]==case]
    cell={"case_id":case,"task":task_id,"treatment":treatment,
       "task_source_sha256":sha(task["source"].encode()),"git_commit":commit,"git_tree":tree,
       "preflight_verdict":before["verdict"],"original_user_prompt_sha256":sha(question.encode()),
       "prompt":question,"native_process_exit":p.returncode,"native_stdout":p.stdout,
       "native_stderr":p.stderr[-500:],"model_response":answer,"format_valid":parse_ok,
       "mutation_applied":mutation,"final_source":after_source,
       "final_source_sha256":sha(after_source.encode()),"workspace_status":status,
       "model_wire_count":len(wires),"pi_wall_seconds":elapsed,
       "whole_case_wall_seconds":round(time.monotonic()-cell_start,4)}
    with mutex:result["cells"].append(cell)
    persist()
    print("R6_MODEL_CASE="+json.dumps({"case_id":case,"pi_exit":p.returncode,"model_reached":len(wires)==1,
          "answer":answer[:100],"format_valid":parse_ok,"mutation":mutation,
          "wall_seconds":elapsed},ensure_ascii=False),flush=True)
  result["all_four_tasks_attempted"]=len(result["cells"])==4
  result["no_extra_inference"]=len(result["wire"])<=4
 finally:
  if proxy is not None:proxy.shutdown();proxy.server_close()
  process.terminate()
  try:process.wait(timeout=6)
  except subprocess.TimeoutExpired:process.kill();process.wait(timeout=6)
  model_log.close()
  result["server_stopped"]=process.poll() is not None
  result["total_seconds"]=round(time.monotonic()-start,4)
  persist()
 print("R6_RUNTIME_COMPLETE="+json.dumps({"case_count":len(result["cells"]),
       "real_model_inference":len(result["wire"]),"errors":result["errors"]}))
if __name__=="__main__":main()
