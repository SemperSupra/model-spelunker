#!/usr/bin/env python3
"""Prospective R7: native Pi + pinned Qwen3:1.7b, one call per held-out Git repair fixture.
No user credentials, no arbitrary tools, no source changes beyond disposable Git worktrees.
"""
from __future__ import annotations
import argparse, ast, hashlib, importlib.util, json, os, random, re, socket
import subprocess, tempfile, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path

MODEL="qwen3:1.7b"
MODEL_DIGEST="8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
GIT_BLOB="b3fcd0b25aa65543b8edea5f71094706f0d5731f"
CORE="You are repairing a publicly synthesized Python function. Output exactly ONE replacement source line, no code fence, explanation, or full function. Do not change any other line."
TASKS={
"median_three":{
 "source":"def median_three(a, b, c):\n    ordered = sorted([a, b, c])\n    return ordered[0]\n",
 "incorrect":"    return ordered[0]",
 "goal":"The function must return the middle of three supplied values, including negative values and duplicates.",
 "public_example":"For (9, 2, 5), the returned middle value should be 5."},
"positive_triples":{
 "source":"def positive_triples(values):\n    count = 0\n    for start in range(len(values) - 3):\n        if sum(values[start:start + 3]) > 0:\n            count += 1\n    return count\n",
 "incorrect":"    for start in range(len(values) - 3):",
 "goal":"Count all consecutive windows of exactly three values whose sum is strictly positive. Include the last possible window. Return zero for lists shorter than three.",
 "public_example":"For [2, 2, 2], there is one length-three window, with positive sum."}
}
ORDER=((0,"median_three"),(0,"positive_triples"),(1,"positive_triples"),(1,"median_three"))
def sha(raw:bytes)->str:return hashlib.sha256(raw).hexdigest()
def git(repo,*args):
 env={k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
 env.update(GIT_OPTIONAL_LOCKS="0",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT="0")
 p=subprocess.run(["git","-C",str(repo),*args],env=env,capture_output=True,check=True,timeout=12)
 return p.stdout.decode().strip()
def new_checkout(base,source):
 repo=base/"repo";repo.mkdir();(repo/"src").mkdir()
 (repo/"src"/"repair.py").write_text(source)
 (repo/"README.md").write_text("Prospective public R7 task fixture; no private data.\n")
 git(repo,"init","--initial-branch=main")
 git(repo,"config","user.name","Synthetic Fixture")
 git(repo,"config","user.email","synthetic@example.invalid")
 git(repo,"config","commit.gpgsign","false")
 git(repo,"add",".");git(repo,"commit","-m","original source / pre-model freeze")
 return repo,git(repo,"rev-parse","HEAD"),git(repo,"rev-parse","HEAD^{tree}")
def load_git_donor(path):
 raw=path.read_bytes()
 actual=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
 if actual!=GIT_BLOB:raise RuntimeError("Git preflight donor digest drift")
 spec=importlib.util.spec_from_file_location("r7_known_git_donor",path)
 mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
 return mod
def free_port():
 with socket.socket() as sock:sock.bind(("127.0.0.1",0));return sock.getsockname()[1]
def user_text(messages):
 texts=[]
 for msg in messages:
  if not isinstance(msg,dict):return None
  if msg.get("role")!="user":continue
  content=msg.get("content")
  if isinstance(content,str):texts.append(content)
  elif isinstance(content,list):
   texts.extend(item["text"] for item in content if isinstance(item,dict) and item.get("type")=="text" and isinstance(item.get("text"),str))
 return texts
def normalize(task,answer):
 """Strict prospective representation-only postprocessor. Never imports expected repair."""
 original=TASKS[task]["source"]
 incorrect=TASKS[task]["incorrect"]
 if not isinstance(answer,str) or not answer or len(answer)>7000 or "\0" in answer:
  return {"status":"HOLD","reason":"ANSWER_UNAVAILABLE"}
 text=answer.strip()
 fence=chr(96)*3
 if text.startswith(fence):
  m=re.fullmatch(r"\x60{3}(?:python|py)?\s*\n(.*?)\n\x60{3}",text,flags=re.DOTALL)
  if not m:return {"status":"HOLD","reason":"EXTRA_OR_MALFORMED_FENCE"}
  text=m.group(1)
 elif fence in text:return {"status":"HOLD","reason":"STRAY_FENCE"}
 if not text or "\r" in text:return {"status":"HOLD","reason":"INVALID_LINE_ENDINGS"}
 orig_lines=original.splitlines()
 output_lines=text.splitlines()
 position=orig_lines.index(incorrect)
 indentation=incorrect[:len(incorrect)-len(incorrect.lstrip(" "))]
 if len(output_lines)==1:
  line=output_lines[0].strip()
  mode="one_line"
 else:
  if len(output_lines)!=len(orig_lines):return {"status":"HOLD","reason":"FULL_FUNCTION_LINE_COUNT"}
  changed=[i for i,(before,after) in enumerate(zip(orig_lines,output_lines)) if before!=after]
  if changed!=[position]:return {"status":"HOLD","reason":"FULL_FUNCTION_MULTI_EDIT"}
  if not output_lines[position].startswith(indentation):return {"status":"HOLD","reason":"INDENTATION_CHANGED"}
  line=output_lines[position][len(indentation):]
  if line!=line.strip():return {"status":"HOLD","reason":"TRAILING_OR_EXTRA_INDENT"}
  mode="exact_full_function"
 if not line or len(line)>200 or not re.fullmatch(r"[A-Za-z0-9_,. \[\]():+\-*/<>=]+",line):
  return {"status":"HOLD","reason":"REPLACEMENT_GRAMMAR"}
 if line!=line.strip():return {"status":"HOLD","reason":"REPLACEMENT_WHITESPACE"}
 candidate=orig_lines.copy();candidate[position]=indentation+line
 changed="\n".join(candidate)+"\n"
 if changed==original:return {"status":"HOLD","reason":"NO_CHANGE"}
 try:
  original_tree=ast.parse(original);candidate_tree=ast.parse(changed)
 except (SyntaxError,ValueError):return {"status":"HOLD","reason":"SOURCE_SYNTAX"}
 if len(original_tree.body)!=1 or len(candidate_tree.body)!=1 or not isinstance(candidate_tree.body[0],ast.FunctionDef):
  return {"status":"HOLD","reason":"FUNCTION_SCOPE"}
 return {"status":"CANDIDATE","reason":"ONE_EXACT_LINE","line":line,"mode":mode,
         "source":changed,"sha256":sha(changed.encode())}
def direct_strict(task,answer):
 """Original declared output contract; output exactly one unindented statement."""
 if not isinstance(answer,str) or not answer:return {"status":"HOLD","reason":"NO_ANSWER"}
 if "\n" in answer.strip() or "\r" in answer or chr(96) in answer:
  return {"status":"HOLD","reason":"NOT_SINGLE_LINE"}
 return normalize(task,answer)
def build_prompt(task):
 t=TASKS[task]
 return ("Repository task src/repair.py\n"
         "Requirement: "+t["goal"]+"\n"
         "Source (read only; do not write arbitrary files):\n"
         +t["source"]+"\n"
         "Identify the ONE incorrect line and return ONLY its corrected replacement without indentation.")
def one_model_identity():
 with urllib.request.urlopen("http://127.0.0.1:11434/api/tags",timeout=8) as resp:
  rows=json.load(resp)["models"]
 matched=[r for r in rows if r.get("name")==MODEL]
 if len(matched)!=1 or str(matched[0].get("digest","")).removeprefix("sha256:")!=MODEL_DIGEST:
  raise RuntimeError("unqualified model identity")
 return {"name":matched[0]["name"],"digest":matched[0]["digest"],"size_bytes":matched[0]["size"]}
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--pi",required=True,type=Path)
 ap.add_argument("--git-donor",required=True,type=Path)
 ap.add_argument("--out",required=True,type=Path)
 a=ap.parse_args();a.pi=a.pi.resolve(strict=True);a.git_donor=a.git_donor.resolve(strict=True)
 a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=True)
 donor=load_git_donor(a.git_donor)
 start=time.monotonic()
 identity=one_model_identity()
 data={"schema":"mission-model-r7/prospective-v1","model":identity,
       "pi":"@earendil-works/pi-coding-agent@1.6.0",
       "runner_sha256":sha(Path(__file__).read_bytes()),
       "git_donor_blob":GIT_BLOB,"order":[list(x) for x in ORDER],"cells":[],
       "wire":[],"provider_denials":[],"provider_live":False,"provider_stopped":False,
       "attempted_real_model_calls":0,"errors":[]}
 def persist(): (a.out/"observations.json").write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n")
 persist()
 lock=threading.Lock();active={"case_id":None,"prompt":None}
 class Provider(BaseHTTPRequestHandler):
  def log_message(self,*_):pass
  def do_POST(self):
   if self.path!="/v1/chat/completions":
    self.send_error(404);return
   count=int(self.headers.get("Content-Length","0") or "0")
   if count<1 or count>65536:self.send_error(413);return
   raw=self.rfile.read(count)
   with lock:context=dict(active)
   try:
    obj=json.loads(raw)
    if not isinstance(obj,dict) or obj.get("model")!=MODEL:raise ValueError("model")
    messages=obj.get("messages")
    if not isinstance(messages,list) or user_text(messages)!=[context["prompt"]]:
     raise ValueError("final effective prompt mismatch")
    if not any(msg.get("role") in ("system","developer") and CORE in str(msg.get("content",""))
        for msg in messages):raise ValueError("core not present")
    budget=obj.get("max_completion_tokens",obj.get("max_tokens"))
    if type(budget)!=int or not 1<=budget<=768:raise ValueError("generation allowance")
    with lock:
     if sum(x["case_id"]==context["case_id"] for x in data["wire"])>0:
      raise ValueError("duplicate actual inference")
     if data["attempted_real_model_calls"]>=4:raise ValueError("campaign exhausted")
     data["attempted_real_model_calls"]+=1
    request=urllib.request.Request("http://127.0.0.1:11434/v1/chat/completions",
        data=raw,headers={"Content-Type":"application/json"})
    begun=time.monotonic_ns()
    with urllib.request.urlopen(request,timeout=115) as response:
     encoded=response.read(1500001)
     content_type=response.headers.get("Content-Type","text/event-stream")
     if len(encoded)>1500000:raise ValueError("response exceeds bound")
    ended=time.monotonic_ns()
    finish=[];parts=[]
    for line in encoded.decode(errors="replace").splitlines():
     if not line.startswith("data: {"):continue
     try:frame=json.loads(line[6:])
     except ValueError:continue
     for choice in frame.get("choices",[]):
      reason=choice.get("finish_reason")
      if reason:finish.append(reason)
      delta=choice.get("delta") or {}
      if isinstance(delta.get("content"),str):parts.append(delta["content"])
    with lock:
     data["wire"].append({"case_id":context["case_id"],"request_sha256":sha(raw),
       "model":obj.get("model"),"last_user_sha256":sha(context["prompt"].encode()),
       "original_message_identity":True,"prompt_length":len(context["prompt"]),
       "max_completion_tokens":budget,"source_context_claim":32768,
       "wall_seconds":round((ended-begun)/1e9,4),
       "backend_sha256":sha(encoded),"backend_output_chars":len("".join(parts)),
       "finish_reasons":finish,"output_tokens":"UNKNOWN","input_tokens":"UNKNOWN"})
    self.send_response(200);self.send_header("Content-Type",content_type)
    self.send_header("Content-Length",str(len(encoded)));self.end_headers()
    self.wfile.write(encoded)
   except Exception as exc:
    with lock:data["provider_denials"].append({"case_id":context["case_id"],"error":type(exc).__name__+":"+str(exc)})
    try:self.send_error(422)
    except (OSError,ValueError):pass
 server=ThreadingHTTPServer(("127.0.0.1",free_port()),Provider);server.daemon_threads=True
 thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
 data["provider_live"]=True
 try:
  for rep,task in ORDER:
   item=TASKS[task];case=f"rep{rep}-{task}"
   with tempfile.TemporaryDirectory(prefix="r7-heldout-") as directory:
    base=Path(directory);prompt=build_prompt(task)
    home=base/"home";agent=base/"agent";home.mkdir();agent.mkdir()
    models={"providers":{"fixture":{"baseUrl":f"http://127.0.0.1:{server.server_address[1]}/v1",
      "api":"openai-completions","apiKey":"synthetic-not-secret",
      "models":[{"id":MODEL,"contextWindow":32768,"maxTokens":512}]}}}
    (agent/"models.json").write_text(json.dumps(models))
    cmd=[str(a.pi),"-p","--no-session","--no-tools","--no-mcp",
      "--no-extensions","--no-skills","--no-prompt-templates","--no-themes",
      "--no-context-files","--offline","--provider","fixture","--model",MODEL,
      "--system-prompt",CORE,"--",prompt]
    env={"PATH":os.environ["PATH"],"HOME":str(home),"PI_CODING_AGENT_DIR":str(agent),
      "CI":"true","NO_COLOR":"1","PI_OFFLINE":"1","PI_TELEMETRY":"0","LANG":"C.UTF-8"}
    with lock:active.update(case_id=case,prompt=prompt)
    t0=time.monotonic()
    try:
     process=subprocess.run(cmd,cwd=base,env=env,capture_output=True,text=True,timeout=130)
     exitcode,stdout,stderr=process.returncode,process.stdout,process.stderr
    except subprocess.TimeoutExpired as exc:
     exitcode=None;stdout=str(exc.stdout or "");stderr="TIMEOUT"
    elapsed=round(time.monotonic()-t0,4)
    if len(stdout)>8000:stdout=stdout[:8000];data["errors"].append(case+":answer truncated for evidence")
    strict=direct_strict(task,stdout.strip())
    normalized=normalize(task,stdout.strip())
    treatment_rows=[]
    for mode,candidate in [("strict",strict),("normalized",normalized)]:
     trial=base/("trial-"+mode);trial.mkdir()
     repo,commit,tree=new_checkout(trial,item["source"])
     pre=donor.read_checkout(repo,commit,tree)
     if pre["verdict"]!="MATCH":raise RuntimeError("pre-model checkout invalid "+case)
     target=repo/"src"/"repair.py"
     if candidate["status"]=="CANDIDATE":
      target.write_text(candidate["source"])
     final=target.read_text()
     workspace=git(repo,"status","--porcelain=v1","--untracked-files=all")
     treatment_rows.append({"mode":mode,"status":candidate["status"],
       "reason":candidate["reason"],"candidate_line":candidate.get("line"),
       "candidate_mode":candidate.get("mode"),"preflight":"MATCH",
       "commit":commit,"tree":tree,"input_source_sha256":sha(item["source"].encode()),
       "final_source":final,"final_sha256":sha(final.encode()),
       "workspace_status":workspace,"effect_attempted":candidate["status"]=="CANDIDATE"})
    wire=[x for x in data["wire"] if x.get("case_id")==case]
    row={"case_id":case,"rep":rep,"task":task,"source_sha256":sha(item["source"].encode()),
      "prompt":prompt,"prompt_sha256":sha(prompt.encode()),"native_exit":exitcode,
      "stdout":stdout,"stderr":stderr[-1400:],"wall_seconds":elapsed,
      "provider_observed":len(wire),"treatments":treatment_rows}
    data["cells"].append(row);persist()
    print("R7_CASE="+json.dumps({"case":case,"exit":exitcode,"real_model_calls":len(wire),
      "strict_status":strict["status"],"normalized_status":normalized["status"],
      "model_output_chars":len(stdout),"wall_seconds":elapsed}),flush=True)
    if exitcode is None or len(wire)!=1:
     data["errors"].append(case+":missing native/provider observation")
     break
 finally:
  server.shutdown();server.server_close();thread.join(timeout=3)
  data["provider_stopped"]=not thread.is_alive()
  data["total_wall_seconds"]=round(time.monotonic()-start,4)
  persist()
 print("R7_OBSERVED="+json.dumps({"cases":len(data["cells"]),
   "actual_model_calls":data["attempted_real_model_calls"],"errors":data["errors"],
   "wall_seconds":data["total_wall_seconds"]}),flush=True)
if __name__=="__main__":main()
