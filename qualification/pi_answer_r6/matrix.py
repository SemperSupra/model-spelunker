#!/usr/bin/env python3
"""R6 public synthetic vs real native-model Pi print/RPC answer-path matrix.

This is observational research, not a production proxy or real-work oracle.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import queue
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CORE = "R6 synthetic controlling instruction: answer briefly and clearly."
USER = "Reply with a short, visible English word."
MARKER = "SYNTHETIC_ANSWER_42"
GGUF_SHA = "6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653"
ARMS = ("synthetic", "real")
MODES = ("print", "rpc")

def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def native_get(port: int, path: str):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=4) as r:
        return r.status, json.loads(r.read(300000))

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]

def parse_sse(raw: bytes):
    records, parts = [], []
    for line in raw.decode("utf-8", errors="replace").splitlines():
        if not line.startswith("data: "):
            continue
        chunk = line[6:].strip()
        if chunk == "[DONE]":
            records.append({"done": True})
            continue
        try:
            event = json.loads(chunk)
        except ValueError:
            records.append({"malformed_event_sha256": sha(chunk.encode())})
            continue
        delta_text = ""
        finishes = []
        for choice in event.get("choices", []):
            if not isinstance(choice, dict):
                continue
            delta = choice.get("delta")
            if isinstance(delta, dict) and isinstance(delta.get("content"), str):
                delta_text += delta["content"]
            if choice.get("finish_reason") is not None:
                finishes.append(choice["finish_reason"])
        parts.append(delta_text)
        records.append({"delta": delta_text, "finish": finishes,
                        "object": event.get("object"), "model": event.get("model"),
                        "has_usage": "usage" in event})
    answer = "".join(parts)
    return {"raw_sha256": sha(raw), "bytes": len(raw), "raw_sse_b64": base64.b64encode(raw).decode("ascii"), "event_count": len(records),
            "events": records[:160], "generated_text": answer, "generated_chars": len(answer),
            "non_whitespace_chars": len(answer.strip()),
            "finish_reasons": [f for r in records for f in r.get("finish", [])],
            "done": any(r.get("done") for r in records)}

def synthetic_sse():
    chunks = []
    for delta, finish in [({"role":"assistant","content":MARKER},None), ({}, "stop")]:
        event = {"id":"r6synthetic","object":"chat.completion.chunk","created":1,
                 "model":"fixture","choices":[{"index":0,"delta":delta,"finish_reason":finish}]}
        chunks.append("data: "+json.dumps(event,separators=(",",":"))+"\n\n")
    chunks.append("data: [DONE]\n\n")
    return "".join(chunks).encode()

def print_case(pi: Path, cwd: Path, env: dict, mode: str):
    cmd = [str(pi.resolve()), "-p", "--no-session", "--no-tools", "--no-mcp",
           "--no-extensions", "--no-skills", "--no-prompt-templates",
           "--no-themes", "--no-context-files", "--offline",
           "--provider", "fixture", "--model", "fixture", "--system-prompt", CORE,
           "--", USER]
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=40)
        stdout, stderr, status = p.stdout, p.stderr, p.returncode
    except subprocess.TimeoutExpired as e:
        return {"mode":mode, "exit":None, "stdout":"", "stderr":"TIMEOUT",
                "error":"pi-print-timeout"}
    return {"mode":mode, "exit":status, "stdout":stdout[-2048:],
            "stderr":stderr[-2048:],"stdout_chars":len(stdout),
            "stdout_nonwhitespace_chars":len(stdout.strip()),
            "stdout_sha256":sha(stdout.encode()),"stderr_sha256":sha(stderr.encode())}

def rpc_case(pi: Path, cwd: Path, env: dict):
    cmd = [str(pi.resolve()), "--mode", "rpc", "--no-session", "--no-tools", "--no-mcp",
           "--no-extensions", "--no-skills", "--no-prompt-templates", "--no-themes",
           "--no-context-files", "--offline", "--provider", "fixture",
           "--model", "fixture", "--system-prompt", CORE]
    proc = subprocess.Popen(cmd,cwd=cwd,env=env,stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                            text=True,bufsize=1)
    stream=queue.Queue()
    diagnostics=[]
    observed=[]
    def output():
        for line in proc.stdout:
            try:record=json.loads(line)
            except ValueError:record={"type":"malformed_record","raw_hash":sha(line.encode())}
            stream.put(record)
        stream.put({"type":"stream_closed"})
    def errors():
        for line in proc.stderr:
            if len(diagnostics)<80:diagnostics.append(line[-400:])
    a=threading.Thread(target=output,daemon=True);a.start()
    b=threading.Thread(target=errors,daemon=True);b.start()
    def read(deadline):
        while True:
            remain=deadline-time.monotonic()
            if remain<=0:raise TimeoutError("RPC read deadline")
            record=stream.get(timeout=remain)
            observed.append(record)
            if record.get("type") in ("stream_closed","malformed_record"):
                raise RuntimeError("RPC stdout closed/malformed")
            return record
    def issue(cmd_type,**kwargs):
        ident="r6-"+str(len(observed))+"-"+cmd_type
        payload={"id":ident,"type":cmd_type,**kwargs}
        proc.stdin.write(json.dumps(payload,ensure_ascii=False)+"\n")
        proc.stdin.flush()
        deadline=time.monotonic()+25
        while True:
            entry=read(deadline)
            if entry.get("type")!="response":continue
            if entry.get("command")!=cmd_type or entry.get("id")!=ident:
                raise RuntimeError("RPC response mismatch")
            if entry.get("success") is not True:
                raise RuntimeError("RPC command rejected "+cmd_type+": "+str(entry.get("error")))
            return entry.get("data") or {}
    result={"mode":"rpc", "event_type_counts":{},"events":[],"messages":[],
            "agent_end":False,"agent_settled":False,"last_assistant_text":None,
            "state_after":None,"error":None}
    try:
        prompt=issue("prompt",message=USER)
        result["prompt_disposition"]=prompt.get("disposition")
        if result["prompt_disposition"]!="started":
            raise RuntimeError("native RPC prompt not started")
        # A prompt response only means accepted. Record the full run lifecycle.
        deadline=time.monotonic()+28
        while True:
            if any(r.get("type")=="agent_settled" for r in observed):
                result["agent_settled"]=True
                break
            if any(r.get("type")=="agent_end" for r in observed):
                # If this exact Pi runtime lacks agent_settled, record the
                # evidence and inspect get_state rather than claim task success.
                try:
                    record=read(min(deadline,time.monotonic()+0.75))
                    if record.get("type")=="agent_settled":
                        result["agent_settled"]=True
                        break
                except (TimeoutError,queue.Empty):
                    break
            else:
                read(deadline)
        messages=issue("get_messages")
        result["messages"]=messages.get("messages",[])
        try:
            last=issue("get_last_assistant_text")
            result["last_assistant_text"]=last
        except RuntimeError as e:
            result["last_text_error"]=str(e)
        state=issue("get_state")
        result["state_after"]={"sessionId":state.get("sessionId"),
             "isStreaming":state.get("isStreaming"),"messageCount":state.get("messageCount")}
    except Exception as e:
        result["error"]=type(e).__name__+": "+str(e)
    finally:
        for record in observed:
            kind=record.get("type","UNKNOWN")
            result["event_type_counts"][kind]=result["event_type_counts"].get(kind,0)+1
            if kind in ("message_update","agent_end","agent_settled","message_end","agent_start","response",
                        "turn_start","turn_end"):
                event={"type":kind}
                if kind=="response":
                    event.update(command=record.get("command"),success=record.get("success"))
                if kind=="message_update":
                    update=record.get("assistantMessageEvent") or {}
                    event.update(update_type=update.get("type"),
                                 delta=update.get("delta") if isinstance(update.get("delta"),str) else None)
                if kind in ("message_end","agent_end"):
                    message=record.get("message")
                    if isinstance(message,dict):
                        event["message"]=message
                result["events"].append(event)
        result["agent_end"]=result["event_type_counts"].get("agent_end",0)>0
        result["agent_settled"]=result["agent_settled"] or result["event_type_counts"].get("agent_settled",0)>0
        try:proc.stdin.close()
        except (OSError,ValueError):pass
        try:proc.wait(timeout=4)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=4)
        result["exit"]=proc.returncode
        result["stderr"]="".join(diagnostics)[-2048:]
        a.join(timeout=1);b.join(timeout=1)
    return result

def assistant_text_from_messages(messages):
    parts=[]
    if not isinstance(messages,list):return ""
    for msg in messages:
        if not isinstance(msg,dict) or msg.get("role")!="assistant":continue
        content=msg.get("content",[])
        if isinstance(content,str):parts.append(content)
        elif isinstance(content,list):
            for block in content:
                if isinstance(block,dict) and block.get("type")=="text" and isinstance(block.get("text"),str):
                    parts.append(block["text"])
    return "".join(parts)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--pi",type=Path,required=True)
    parser.add_argument("--server",type=Path,required=True)
    parser.add_argument("--model",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--real-max-tokens",type=int,default=None,
                        help="R6-B experiment: set only effective real-model generation budget")
    args=parser.parse_args()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    if not all(p.is_file() for p in (args.pi,args.server,args.model)):
        raise RuntimeError("mandatory native Pi, engine or model missing")
    if sha(args.model.read_bytes())!=GGUF_SHA:
        raise RuntimeError("native GGUF digest mismatch")
    port=free_port()
    if args.real_max_tokens is not None and not 8<=args.real_max_tokens<=128:
        raise ValueError("experimental generation limit must be bounded")
    evidence={"schema":"pi-answer-r6/v1","model_sha256":GGUF_SHA,
              "real_budget_treatment":args.real_max_tokens,
              "llama_binary_sha256":sha(args.server.read_bytes()),
              "pi_package":"@earendil-works/pi-coding-agent@1.6.0",
              "mode":"public-synthetic-cpu", "cases":[],"errors":[]}
    def save():args.out.write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+"\n")
    save()
    started=time.monotonic()
    with (args.out.parent/"llama-server.log").open("w") as log:
        proc=subprocess.Popen([str(args.server.resolve()),"-m",str(args.model.resolve()),
             "--host","127.0.0.1","--port",str(port),"--ctx-size","2048",
             "--threads","2","--parallel","1","--alias","fixture"],
             stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        proxy=None
        try:
            deadline=time.monotonic()+70
            while time.monotonic()<deadline:
                if proc.poll() is not None:raise RuntimeError("real backend exited")
                try:
                    status,response=native_get(port,"/health")
                    if status==200:break
                except (OSError,ValueError):pass
                time.sleep(.2)
            else:raise TimeoutError("real model failed readiness")
            active={"case_id":None,"arm":None}
            observations=[]
            failures=[]
            class Provider(BaseHTTPRequestHandler):
                def log_message(self,*_):pass
                def do_POST(self):
                    if self.path!="/v1/chat/completions":
                        self.send_error(404);return
                    size=int(self.headers.get("Content-Length","0") or "0")
                    if size<1 or size>65536:self.send_error(413);return
                    request=self.rfile.read(size)
                    try:obj=json.loads(request)
                    except (ValueError,UnicodeError):self.send_error(400);return
                    arm=active["arm"]
                    original_obj=dict(obj)
                    effective_obj=dict(obj)
                    treatment_key=None
                    if arm=="real" and args.real_max_tokens is not None:
                        # Change one GENERATION BUDGET field only, while keeping
                        # the system/user messages, model and stream flag intact.
                        treatment_key=("max_completion_tokens" if "max_completion_tokens" in effective_obj
                            else "max_tokens")
                        effective_obj[treatment_key]=args.real_max_tokens
                    forwarded=(json.dumps(effective_obj,ensure_ascii=False,
                              separators=(",",":")).encode()
                              if treatment_key is not None else request)
                    try:
                        if arm=="synthetic":
                            raw=synthetic_sse()
                            status=200
                        elif arm=="real":
                            req=urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
                                    data=forwarded,headers={"Content-Type":"application/json"})
                            with urllib.request.urlopen(req,timeout=40) as response:
                                status=response.status
                                raw=response.read(65536)
                        else:raise RuntimeError("unexpected provider arm")
                        record={"case_id":active["case_id"],"arm":arm,
                              "request_sha256":sha(request),"request_model":obj.get("model"),
                              "request_original_b64":base64.b64encode(request).decode("ascii"),
                              "request_effective_b64":base64.b64encode(forwarded).decode("ascii"),
                              "request_effective_sha256":sha(forwarded),
                              "original_generation_fields":{k:v for k,v in original_obj.items()
                                    if k in ("max_tokens","max_completion_tokens","n_predict")},
                              "effective_generation_fields":{k:v for k,v in effective_obj.items()
                                    if k in ("max_tokens","max_completion_tokens","n_predict")},
                              "real_budget_field":treatment_key,
                              "requested_max_tokens":obj.get("max_tokens"),
                              "requested_stream":obj.get("stream"),
                              "response":parse_sse(raw)}
                        observations.append(record)
                        self.send_response(status)
                        self.send_header("Content-Type","text/event-stream")
                        self.send_header("Content-Length",str(len(raw)))
                        self.end_headers();self.wfile.write(raw)
                    except Exception as e:
                        failures.append({"case":active["case_id"],"error":type(e).__name__+":"+str(e)})
                        try:self.send_error(502)
                        except OSError:pass
            proxy=ThreadingHTTPServer(("127.0.0.1",0),Provider)
            proxy.daemon_threads=True
            thread=threading.Thread(target=proxy.serve_forever,daemon=True)
            thread.start()
            for rep in range(1,4):
                cells=[(arm,mode) for arm in ARMS for mode in MODES]
                if rep==2:cells.reverse()
                for arm,mode in cells:
                    case_id=f"r{rep}-{arm}-{mode}"
                    active.update(case_id=case_id,arm=arm)
                    with tempfile.TemporaryDirectory(prefix="pi-answer-r6-") as root:
                        root=Path(root);home=root/"home";agent=root/"agent"
                        home.mkdir();agent.mkdir()
                        models={"providers":{"fixture":{"baseUrl":f"http://127.0.0.1:{proxy.server_port}/v1",
                                "api":"openai-completions","apiKey":"public-test-only",
                                "models":[{"id":"fixture","contextWindow":2048,"maxTokens":128}]}}}
                        (agent/"models.json").write_text(json.dumps(models))
                        env={"PATH":os.environ["PATH"],"HOME":str(home),"PI_CODING_AGENT_DIR":str(agent),
                             "CI":"true","NO_COLOR":"1","PI_OFFLINE":"1","PI_TELEMETRY":"0","LANG":"C.UTF-8"}
                        before=len(observations)
                        try:
                            result=print_case(args.pi,root,env,mode) if mode=="print" else rpc_case(args.pi,root,env)
                        except Exception as e:
                            result={"mode":mode,"error":type(e).__name__+": "+str(e),"exit":None}
                        witnessed=observations[before:]
                        result.update(case_id=case_id,rep=rep,provider=arm,
                                      provider_requests=len(witnessed),
                                      upstream_text="".join(w["response"]["generated_text"] for w in witnessed),
                                      upstream_finish_reasons=[x for w in witnessed for x in w["response"]["finish_reasons"]],
                                      upstream_done=all(w["response"]["done"] for w in witnessed) if witnessed else False)
                        if mode=="rpc":
                            result["retained_assistant_text"]=assistant_text_from_messages(result.get("messages"))
                        result["positive_control"]=(MARKER in (result.get("stdout","") if mode=="print"
                                                   else result.get("retained_assistant_text","")))
                        evidence["cases"].append(result)
                        evidence["observations"]=observations
                        evidence["provider_errors"]=failures
                        save()
                        print(json.dumps({"case":case_id,"requests":len(witnessed),
                          "exit":result.get("exit"),"provider_chars":len(result["upstream_text"]),
                          "visible_chars":len(result.get("stdout","")) if mode=="print" else
                              len(result.get("retained_assistant_text","")),
                          "known_good_accepted":result["positive_control"]},ensure_ascii=False),flush=True)
            evidence["experiment_complete"]=len(evidence["cases"])==12 and len(observations)==12 and not failures
            evidence["synthetic_controls_pass"]=all(
                c["positive_control"] and c.get("exit")==0
                for c in evidence["cases"] if c["provider"]=="synthetic")
            evidence["real_model_visible"]=all(
                (c.get("stdout","").strip() if c["mode"]=="print" else
                 c.get("retained_assistant_text","").strip())
                for c in evidence["cases"] if c["provider"]=="real")
        except Exception as e:
            evidence["errors"].append(type(e).__name__+": "+str(e))
            raise
        finally:
            if proxy is not None:proxy.shutdown();proxy.server_close()
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
            evidence["engine_stopped"]=True
            evidence["elapsed_seconds"]=round(time.monotonic()-started,3)
            save()
    print(json.dumps({key:evidence.get(key) for key in ("experiment_complete","synthetic_controls_pass",
                       "real_model_visible","errors")},ensure_ascii=False))
    if not evidence.get("experiment_complete") or not evidence.get("synthetic_controls_pass"):
        raise SystemExit(2)
if __name__=="__main__":main()
