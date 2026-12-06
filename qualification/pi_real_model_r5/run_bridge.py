#!/usr/bin/env python3
"""Public CPU R5: real Pi -> pre-send native llama.cpp tokenizer -> actual GGUF.

Test-only loopback proxy. It is not a deployable gateway, authenticated model
terminal witness, or an exact full-tools/multimodal admission guarantee.
"""
from __future__ import annotations
import argparse, hashlib, json, os, socket, subprocess, threading, time, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CORE="Public synthetic arithmetic test: answer with only the final numeral, no prose."
ALIAS="fixture"
MODEL_SHA="6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653"
CASES=(("en","What is two plus two? Return only the numeral."),
       ("de","Was ist zwei plus zwei? Antworte nur mit der Zahl."),
       ("th","สองบวกสองเท่ากับเท่าไร? ตอบเป็นตัวเลขเท่านั้น"))
def sha(raw:bytes)->str:return hashlib.sha256(raw).hexdigest()
def api(port:int,path:str,payload=None,timeout=22):
    data=json.dumps(payload,ensure_ascii=False,separators=(",",":")).encode() if payload is not None else None
    req=urllib.request.Request(f"http://127.0.0.1:{port}{path}",data=data,method="POST" if data is not None else "GET")
    if data is not None:req.add_header("Content-Type","application/json")
    with urllib.request.urlopen(req,timeout=timeout) as r:
        return r.status,r.read(1_500_000),r.headers.get("Content-Type","")
def json_api(port,path,payload=None,timeout=22):
    code,raw,_=api(port,path,payload,timeout)
    return code,json.loads(raw)
def native_count(port,messages):
    status,applied=json_api(port,"/apply-template",{"messages":messages})
    prompt=applied.get("prompt") if isinstance(applied,dict) else None
    if status!=200 or not isinstance(prompt,str):raise RuntimeError("native apply-template failed")
    status,tokens=json_api(port,"/tokenize",{"content":prompt,"add_special":True,"parse_special":True})
    ids=tokens.get("tokens") if isinstance(tokens,dict) else None
    if status!=200 or not isinstance(ids,list) or not ids or any(type(t)!=int for t in ids):
        raise RuntimeError("native tokenizer returned untrusted result")
    return len(ids),sha(prompt.encode())
def sse_generated(raw):
    fragments=[]
    for line in raw.decode("utf-8",errors="replace").splitlines():
        if not line.startswith("data: "):continue
        value=line[6:].strip()
        if not value.startswith("{"):continue
        try:frame=json.loads(value)
        except ValueError:continue
        for choice in frame.get("choices",[]):
            delta=choice.get("delta",{})
            part=delta.get("content") if isinstance(delta,dict) else None
            if isinstance(part,str):fragments.append(part)
    return "".join(fragments)

def free_port():
    with socket.socket() as s:s.bind(("127.0.0.1",0));return s.getsockname()[1]
def main():
    p=argparse.ArgumentParser()
    for arg in ("server","model","pi","out"):p.add_argument("--"+arg,required=True,type=Path)
    args=p.parse_args()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    for path in (args.server,args.model,args.pi):
        if not path.is_file():raise RuntimeError("native executable/model absent: "+str(path))
    model_sha=sha(args.model.read_bytes())
    if model_sha!=MODEL_SHA:raise RuntimeError("GGUF digest not pinned")
    model_port,proxy_port=free_port(),free_port()
    evidence={"schema":"r5-pi-real-model-bridge/v1","model_sha256":model_sha,
              "llama_binary_sha256":sha(args.server.read_bytes()),
              "pi_artifact":"@earendil-works/pi-coding-agent@1.6.0",
              "scope":"public CPU synthetic prompts, real GGUF+Pi, test-only token gate",
              "cases":[],"received":[],"denied":[],"errors":[]}
    def save():args.out.write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+"\n")
    save()
    started=time.monotonic()
    with (args.out.parent/"real-model-server.log").open("w") as log:
        proc=subprocess.Popen([str(args.server.resolve()),"-m",str(args.model.resolve()),
                  "--host","127.0.0.1","--port",str(model_port),"--ctx-size","1024",
                  "--threads","2","--parallel","1","--alias",ALIAS],
                  stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        proxy=None
        try:
            props=None
            deadline=time.monotonic()+70
            while time.monotonic()<deadline:
                if proc.poll() is not None:raise RuntimeError("real server exited before ready")
                try:
                    code,r=json_api(model_port,"/health",timeout=3)
                    if code==200:
                        code,props=json_api(model_port,"/props",timeout=3)
                        if code==200:break
                except (OSError,ValueError,urllib.error.URLError):pass
                time.sleep(.25)
            cap=(props.get("default_generation_settings") or {}).get("n_ctx") if isinstance(props,dict) else None
            if type(cap)!=int or cap<128:raise RuntimeError("native engine context missing")
            evidence["native_context_cap"]=cap
            lock=threading.Lock()
            class Provider(BaseHTTPRequestHandler):
                def log_message(self,*_):pass
                def respond(self,status:int,reason:str):
                    self.send_response(status);self.send_header("Content-Type","text/plain")
                    self.end_headers();self.wfile.write(reason.encode())
                def do_POST(self):
                    if self.path!="/v1/chat/completions":
                        self.respond(404,"unsupported route");return
                    size=int(self.headers.get("Content-Length","0") or "0")
                    if not 1<=size<=65536:
                        evidence["denied"].append({"reason":"body-size","status":413})
                        self.respond(413,"body over request bound");return
                    raw=self.rfile.read(size)
                    try:obj=json.loads(raw)
                    except (ValueError,UnicodeError):
                        evidence["denied"].append({"reason":"json","status":400})
                        self.respond(400,"invalid json");return
                    msgs=obj.get("messages") if isinstance(obj,dict) else None
                    if not isinstance(msgs,list) or obj.get("model")!=ALIAS or any(not isinstance(m,dict) for m in msgs):
                        evidence["denied"].append({"reason":"model-or-schema","status":422})
                        self.respond(422,"unsupported model/schema");return
                    core_seen=any(m.get("role") in ("system","developer") and isinstance(m.get("content"),str)
                                  and CORE in m["content"] for m in msgs)
                    if not core_seen:
                        evidence["denied"].append({"reason":"missing-core","status":422})
                        self.respond(422,"missing governing core");return
                    try:
                        count,rendered_hash=native_count(model_port,msgs)
                    except Exception as e:
                        evidence["denied"].append({"reason":"native-count-error","status":503,"error":type(e).__name__})
                        self.respond(503,"unknown token count");return
                    request_max=obj.get("max_tokens") or obj.get("max_completion_tokens") or 16
                    # Native engine/template token count is authoritative for
                    # this exact tiny model. A 64-token reconciliation reserve
                    # and the reported n_ctx bound every admitted generation.
                    room=cap-count-64
                    if type(request_max)!=int or request_max<1 or room<8 or request_max>room:
                        evidence["denied"].append({"reason":"native-over-cap","status":413,"tokens":count})
                        self.respond(413,"native context budget exceeded");return
                    effective=dict(obj)
                    budget_key=None
                    if request_max==1 and obj.get("max_completion_tokens")==1:
                        # Correct the source-confirmed Pi fixed 4096-token
                        # reserve bug in this PUBLIC EXPERIMENT only. Do not
                        # overstate the model's real context window.
                        budget_key="max_completion_tokens"
                        effective[budget_key]=min(64,room)
                    if budget_key is not None and effective[budget_key]<8:
                        self.respond(413,"no safe answer headroom");return
                    if not lock.acquire(blocking=False):
                        evidence["denied"].append({"reason":"busy","status":429})
                        self.respond(429,"busy");return
                    try:
                        status,backend_data,kind=api(model_port,"/v1/chat/completions",effective,timeout=40)
                        if status!=200:raise RuntimeError("model backend rejected Pi request")
                        # Follow-up same-message control is separate inference:
                        # its native usage can be compared, not misattributed to
                        # the original Pi streaming request.
                        alternate=dict(obj);alternate["stream"]=False;alternate["max_tokens"]=1
                        follow_status,usage_json=json_api(model_port,"/v1/chat/completions",alternate,timeout=30)
                        reported=usage_json.get("usage",{}).get("prompt_tokens") if follow_status==200 else None
                        streamed=sse_generated(backend_data)
                        answers=usage_json.get("choices",[]) if isinstance(usage_json,dict) else []
                        follow_content=(answers[0].get("message",{}) or {}).get("content") if answers else None
                        evidence["received"].append({"raw_sha256":sha(raw),"bytes":len(raw),"native_count":count,
                                     "original_max_completion_tokens":obj.get("max_completion_tokens"),
                                     "forwarded_max_completion_tokens":effective.get("max_completion_tokens"),
                                     "budget_adaptation_field":budget_key,
                                     "native_room_after_reserve":room,
                                     "forwarded_sha256":sha(json.dumps(effective,sort_keys=True,ensure_ascii=False).encode()),
                                     "original_messages_equal_forwarded":effective.get("messages")==msgs,
                                     "backend_stream_delta_chars":len(streamed),
                                     "backend_stream_delta_sha256":sha(streamed.encode()),
                                     "same_messages_followup_content_chars":len(follow_content) if isinstance(follow_content,str) else None,
                                     "prompt_sha256":rendered_hash,
                                     "same_messages_followup_prompt_usage":reported,
                                     "same_messages_usage_diff":reported-count if type(reported)==int else None,
                                     "backend_stream_response_bytes":len(backend_data),
                                     "original_native_stream":bool(obj.get("stream"))})
                        self.send_response(200);self.send_header("Content-Type",kind)
                        self.send_header("Content-Length",str(len(backend_data)));self.end_headers()
                        self.wfile.write(backend_data)
                    except Exception as e:
                        evidence["errors"].append("backend:"+type(e).__name__+":"+str(e))
                        try:self.respond(502,"backend unavailable")
                        except (OSError,ValueError):pass
                    finally:lock.release()
            proxy=ThreadingHTTPServer(("127.0.0.1",proxy_port),Provider)
            proxy.daemon_threads=True
            thread=threading.Thread(target=proxy.serve_forever,daemon=True);thread.start()
            for lang,text in CASES:
                with __import__("tempfile").TemporaryDirectory(prefix="pi-real-r5-") as temp:
                    home=Path(temp)/"home";agent=Path(temp)/"agent";home.mkdir();agent.mkdir()
                    models={"providers":{"fixture":{"baseUrl":f"http://127.0.0.1:{proxy_port}/v1",
                         "api":"openai-completions","apiKey":"synthetic-not-secret",
                         "models":[{"id":"fixture","contextWindow":1024,"maxTokens":64}]}}}
                    (agent/"models.json").write_text(json.dumps(models))
                    env={"PATH":os.environ["PATH"],"HOME":str(home),"PI_CODING_AGENT_DIR":str(agent),
                         "CI":"true","NO_COLOR":"1","PI_OFFLINE":"1","PI_TELEMETRY":"0","LANG":"C.UTF-8"}
                    cmd=[str(args.pi.resolve()),"-p","--no-session","--no-tools","--no-mcp",
                         "--no-extensions","--no-skills","--no-prompt-templates","--no-themes",
                         "--no-context-files","--offline","--provider","fixture","--model","fixture",
                         "--system-prompt",CORE,"--",text]
                    before=len(evidence["received"])
                    result=subprocess.run(cmd,cwd=temp,env=env,capture_output=True,text=True,timeout=35)
                    evidence["cases"].append({"language":lang,"native_exit":result.returncode,
                         "backend_requests_added":len(evidence["received"])-before,
                         "output_sha256":sha(result.stdout.encode()),
                         "stdout_chars":len(result.stdout),"stderr_chars":len(result.stderr),
                         "stdout_sample":result.stdout[:120],
                         "independent_arithmetic_oracle":result.stdout.strip()=="4",
                         "stderr_tail":result.stderr[-500:]})
                    if result.returncode!=0 or len(evidence["received"])!=before+1:
                        raise RuntimeError(f"real Pi/model integration failed for {lang}")
                    # Control for adapter loss: rerun the EXACT Pi source and
                    # user/system prompt against the real model server directly,
                    # with no guard/proxy, in an otherwise fresh --no-session run.
                    models["providers"]["fixture"]["baseUrl"]=f"http://127.0.0.1:{model_port}/v1"
                    (agent/"models.json").write_text(json.dumps(models))
                    direct=subprocess.run(cmd,cwd=temp,env=env,capture_output=True,text=True,timeout=35)
                    evidence["cases"][-1].update({"direct_exit":direct.returncode,
                          "direct_stdout_chars":len(direct.stdout),
                          "direct_stderr_chars":len(direct.stderr),
                          "direct_output_sha256":sha(direct.stdout.encode()),
                          "direct_stdout_sample":direct.stdout[:120],
                          "direct_stderr_tail":direct.stderr[-500:]})
                    if direct.returncode!=0:
                        raise RuntimeError(f"direct Pi/llama server control failed for {lang}")
                    save()
            # Negative controls are submitted to test-only guard, never backend.
            def deny(body):
                try:
                    req=urllib.request.Request(f"http://127.0.0.1:{proxy_port}/v1/chat/completions",
                         data=body,headers={"Content-Type":"application/json"})
                    urllib.request.urlopen(req,timeout=8).read()
                    return 200
                except urllib.error.HTTPError as e:return e.code
            before=len(evidence["received"])
            base={"model":ALIAS,"messages":[{"role":"system","content":CORE},{"role":"user","content":"safe"}],
                  "stream":False,"max_tokens":4}
            if deny(b"{wrong")!=400:raise AssertionError("malformed request forwarded")
            changed=dict(base);changed["model"]="unqualified"
            if deny(json.dumps(changed).encode())!=422:raise AssertionError("wrong model forwarded")
            changed=dict(base);changed["messages"]=[{"role":"user","content":"no controlling core"}]
            if deny(json.dumps(changed).encode())!=422:raise AssertionError("removed core forwarded")
            changed=dict(base);changed["messages"]=[base["messages"][0],
                                                {"role":"user","content":" ABC"*(cap+100)}]
            if deny(json.dumps(changed).encode())!=413:raise AssertionError("native over-cap forwarded")
            if len(evidence["received"])!=before:raise AssertionError("negative controls reached model")
            if len(evidence["received"])!=3 or any(r["same_messages_usage_diff"]!=0 for r in evidence["received"]):
                raise AssertionError("real native count != same-message model prompt usage")
            if any(r["original_max_completion_tokens"]!=1 or
                   r["forwarded_max_completion_tokens"]!=64 or
                   r["budget_adaptation_field"]!="max_completion_tokens" or
                   r["native_room_after_reserve"]<64 or
                   r["original_messages_equal_forwarded"] is not True
                   for r in evidence["received"]):
                raise AssertionError("native count-bound intervention drifted from exact one-field trial")
            evidence["transport_passed"]=True
            evidence["backend_text_present"]=all(r["backend_stream_delta_chars"]>0 for r in evidence["received"])
            evidence["client_answer_present"]=all(c["stdout_chars"]>0 for c in evidence["cases"])
            evidence["task_answer_oracle_passed"]=all(c.get("independent_arithmetic_oracle") is True for c in evidence["cases"])
            evidence["direct_client_answer_present"]=all(c.get("direct_stdout_chars",0)>0 for c in evidence["cases"])
            evidence["direct_comparison_complete"]=all(c.get("direct_exit")==0 for c in evidence["cases"])
            evidence["passed"]=evidence["transport_passed"] and evidence["backend_text_present"] and evidence["client_answer_present"] and evidence["direct_comparison_complete"] and evidence["task_answer_oracle_passed"]
            if not evidence["passed"]:
                raise RuntimeError("OUTPUT_ORACLE_HOLD: transport success without verified model text and client output")
        except Exception as e:
            evidence["errors"].append(type(e).__name__+":"+str(e))
            raise
        finally:
            if proxy is not None:
                proxy.shutdown();proxy.server_close()
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
            evidence["elapsed_seconds"]=round(time.monotonic()-started,3)
            evidence["native_model_server_stopped"]=True
            save()
    print(json.dumps({"passed":evidence.get("passed",False),"cases":evidence["cases"],
         "native_request_counts":[r["native_count"] for r in evidence["received"]],
         "denied":evidence["denied"],"errors":evidence["errors"]},ensure_ascii=False))
if __name__=="__main__":main()
