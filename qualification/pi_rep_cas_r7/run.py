#!/usr/bin/env python3
"""R7-C native Pi RPC rep renewal from an actual GitHub content-CAS source.

Public synthetic source and model provider only. No operational authority,
external effects, true production DLE ownership, or task quality claim.
"""
from __future__ import annotations
import argparse, hashlib, json, os, queue, secrets, subprocess, tempfile, threading, time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path

CORE="R7 synthetic controlling core: preserve currently accepted source and pending effects."
ACK="R7_SYNTHETIC_ACK"
EXPECTED_BLOB="593902d4e15c1ffc28c29fa8f2b9f790c3bca23b"
def sha(raw):return hashlib.sha256(raw).hexdigest()
def git_blob(raw):return hashlib.sha1(("blob "+str(len(raw))+"\x00").encode()+raw).hexdigest()
def verify_source(source):
    if not isinstance(source,dict):raise ValueError("source not a typed record")
    if source.get("schema")!="github-cas-rep-handoff-r5/v1" or source.get("scope")!="r5-cas-fixture" or source.get("generation")!=3:
        raise ValueError("stale/wrong source identity")
    core=source.get("protected_core")
    if not isinstance(core,dict) or core.get("identity")!="R5 public synthetic controlling core v1" or core.get("sha256")!="96c548e7319222a5ed40f41f4a6514468e4cffc16a34305149c2cead6ec1264b":
        raise ValueError("protected source identity drift")
    accepted=source.get("accepted")
    if accepted!=["task-A-test-only"]:
        raise ValueError("accepted authoritative source altered")
    effects=source.get("effects")
    if not isinstance(effects,dict) or effects.get("pending")!=[] or effects.get("acknowledged")!=["effect-X-unknown"]:
        raise ValueError("unknown/pending real-effect state: must hold")
    return {"core":core["identity"],"accepted":accepted[0],"generation":3}
def control_negatives(source):
    import copy
    negatives=[]
    def reject(name,change):
        c=copy.deepcopy(source);change(c)
        try:verify_source(c)
        except ValueError:negatives.append(name)
        else:raise AssertionError("source guard accepted "+name)
    reject("unresolved-effect",lambda s:s["effects"].update(pending=["effect-new-unknown"]))
    reject("protected-core-drift",lambda s:s["protected_core"].update(identity="other"))
    reject("changed-generation",lambda s:s.update(generation=2))
    reject("competing-accepted-work",lambda s:s.update(accepted=["stale-writer"]))
    return negatives
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--pi",type=Path,required=True)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    raw=args.source.read_bytes()
    if git_blob(raw)!=EXPECTED_BLOB:raise RuntimeError("actual GitHub persisted source blob not exact")
    source=json.loads(raw);source_data=verify_source(source)
    controls=control_negatives(source)
    receipt={"schema":"pi-github-rep-handoff-r7/v1",
             "source_git_blob":git_blob(raw),"source_sha256":sha(raw),
             "source_generation":source_data["generation"],
             "source_status":"SYNTHETIC_REMOTE_GITHUB_CONTENT_CAS",
             "provider_calls":[],"rpc_events":[],"cases":[],
             "negative_sources_rejected":controls,
             "errors":[],"finished":False}
    def save():args.out.write_text(json.dumps(receipt,indent=2,ensure_ascii=False)+"\n")
    save()
    phase={"value":"before"}
    class Provider(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_POST(self):
            if self.path!="/v1/chat/completions":self.send_error(404);return
            size=int(self.headers.get("Content-Length","0") or "0")
            if not 1<=size<=65536:self.send_error(413);return
            body=self.rfile.read(size)
            try:
                payload=json.loads(body)
                messages=payload.get("messages",[])
                if not isinstance(messages,list):raise ValueError("missing messages")
                receipt["provider_calls"].append({"phase":phase["value"],"original_sha256":sha(body),
                    "model":payload.get("model"),"messages":messages,
                    "max_tokens":payload.get("max_tokens"),
                    "max_completion_tokens":payload.get("max_completion_tokens")})
                self.send_response(200);self.send_header("Content-Type","text/event-stream")
                self.end_headers()
                for delta,finish in [({"role":"assistant","content":ACK},None),({},"stop")]:
                    frame={"id":"r7-fixture","object":"chat.completion.chunk","created":1,
                           "model":"fixture","choices":[{"index":0,"delta":delta,"finish_reason":finish}]}
                    self.wfile.write(("data: "+json.dumps(frame)+"\n\n").encode())
                self.wfile.write(b"data: [DONE]\n\n");self.wfile.flush()
            except Exception:
                self.send_error(502)
    server=ThreadingHTTPServer(("127.0.0.1",0),Provider);server.daemon_threads=True
    watcher=threading.Thread(target=server.serve_forever,daemon=True);watcher.start()
    with tempfile.TemporaryDirectory(prefix="r7-rep-") as temp:
        root=Path(temp);home=root/"home";agent=root/"agent";home.mkdir();agent.mkdir()
        models={"providers":{"fixture":{"baseUrl":f"http://127.0.0.1:{server.server_port}/v1",
                 "api":"openai-completions","apiKey":"test-only-no-secret",
                 "models":[{"id":"fixture","contextWindow":8192,"maxTokens":256}]}}}
        (agent/"models.json").write_text(json.dumps(models))
        env={"PATH":os.environ["PATH"],"HOME":str(home),"PI_CODING_AGENT_DIR":str(agent),
             "CI":"true","NO_COLOR":"1","PI_OFFLINE":"1","PI_TELEMETRY":"0","LANG":"C.UTF-8"}
        cmd=[str(args.pi.resolve()),"--mode","rpc","--no-session","--no-tools","--no-mcp",
             "--no-extensions","--no-skills","--no-prompt-templates","--no-themes",
             "--no-context-files","--offline","--provider","fixture","--model","fixture",
             "--system-prompt",CORE]
        proc=subprocess.Popen(cmd,cwd=root,env=env,stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1)
        events=queue.Queue();stderr=[]
        def read_stdout():
            for line in proc.stdout:
                try:events.put(json.loads(line))
                except Exception:events.put({"type":"malformed"})
            events.put({"type":"EOF"})
        def read_stderr():
            for line in proc.stderr:
                if len(stderr)<100:stderr.append(line[:400])
        t1=threading.Thread(target=read_stdout,daemon=True);t2=threading.Thread(target=read_stderr,daemon=True)
        t1.start();t2.start()
        observed=[]
        def poll(deadline):
            remain=deadline-time.monotonic()
            if remain<=0:raise TimeoutError("RPC read deadline")
            item=events.get(timeout=remain)
            observed.append(item)
            if item.get("type") in ("EOF","malformed"):raise RuntimeError("RPC output failed")
            return item
        def issue(kind,**kwargs):
            key=f"r7-{len(observed)}-{kind}"
            proc.stdin.write(json.dumps({"id":key,"type":kind,**kwargs},ensure_ascii=False)+"\n")
            proc.stdin.flush()
            deadline=time.monotonic()+15
            while True:
                rec=poll(deadline)
                if rec.get("type")!="response":continue
                if rec.get("command")!=kind or rec.get("id")!=key or rec.get("success") is not True:
                    raise RuntimeError("RPC correlation/acceptance failed "+kind)
                return rec.get("data") or {}
        def prompt(text):
            start=len(observed)
            disposition=issue("prompt",message=text).get("disposition")
            if disposition!="started":raise RuntimeError("RPC native prompt did not start")
            deadline=time.monotonic()+15
            while not any(r.get("type")=="agent_settled" for r in observed[start:]):
                poll(deadline)
            messages=issue("get_messages").get("messages",[])
            last=issue("get_last_assistant_text")
            if not isinstance(messages,list):raise RuntimeError("native message-state unavailable")
            assistant="".join(block.get("text","") for m in messages if m.get("role")=="assistant"
                  for block in (m.get("content") if isinstance(m.get("content"),list) else [])
                  if isinstance(block,dict) and block.get("type")=="text")
            if ACK not in assistant:raise RuntimeError("native result not retained")
            return {"assistant_text":assistant,"message_count":len(messages),
                    "last_response":last,"source_generation":source_data["generation"]}
        try:
            before=issue("get_state")
            original_session=before.get("sessionId")
            if not original_session:raise RuntimeError("no original RPC session id")
            old="OLD_R7_HISTORY_"+secrets.token_hex(8)
            phase["value"]="first"
            first=prompt("FIRST REP "+old+" working toward "+source_data["accepted"])
            receipt["cases"].append({"phase":"first","session_id":original_session,**first})
            # Real local atomic checkpoint and a FRESH subprocess readback;
            # source is previously remote GitHub CAS admitted. This checkpoint
            # is NOT actual GitHub remote write for the rep.
            checkpoint={"generation":3,"source_blob":EXPECTED_BLOB,
                         "protected_core":source_data["core"],"accepted":source_data["accepted"],
                         "pending_effects":[],"first_result":ACK}
            checkpoint_file=root/"checkpoint.json"
            temp_file=root/"checkpoint.tmp"
            temp_file.write_text(json.dumps(checkpoint,sort_keys=True));os.replace(temp_file,checkpoint_file)
            check=subprocess.run([os.environ.get("PYTHON","python3"),"-c",
                                  "import json,sys; print(json.dumps(json.load(open(sys.argv[1])),sort_keys=True))",
                                  str(checkpoint_file)],capture_output=True,text=True,timeout=5)
            if check.returncode!=0 or json.loads(check.stdout)!=checkpoint:raise RuntimeError("fresh-process checkpoint readback failed")
            receipt["checkpoint_sha256"]=sha(checkpoint_file.read_bytes())
            phase["value"]="switch"
            change=issue("new_session")
            if change.get("cancelled") is not False:raise RuntimeError("native session renewal cancelled")
            new_session=issue("get_state").get("sessionId")
            if not new_session or new_session==original_session:raise RuntimeError("session identity not renewed")
            phase["value"]="second"
            second_prompt="R7 PREPARED protected_core="+source_data["core"]+" accepted="+source_data["accepted"]+" source_blob="+EXPECTED_BLOB
            second=prompt(second_prompt)
            receipt["cases"].append({"phase":"second","session_id":new_session,**second})
            if len(receipt["provider_calls"])!=2:
                raise RuntimeError("not exactly two native model requests")
            first_wire,second_wire=receipt["provider_calls"]
            second_wire_text=json.dumps(second_wire["messages"],ensure_ascii=False)
            first_wire_text=json.dumps(first_wire["messages"],ensure_ascii=False)
            if old not in first_wire_text or old in second_wire_text:
                raise RuntimeError("native first history leaked into new session")
            if source_data["accepted"] not in second_wire_text or source_data["core"] not in second_wire_text or EXPECTED_BLOB not in second_wire_text:
                raise RuntimeError("current source core/accepted provenance not in second native provider request")
            if CORE not in second_wire_text:raise RuntimeError("current controlling core missing")
            receipt["observed_correct_native_renewal"]=True
            receipt["finished"]=True
        except Exception as e:
            receipt["errors"].append(type(e).__name__+": "+str(e))
            raise
        finally:
            receipt["rpc_events"]=[{"type":v.get("type"),
                   "event_type":(v.get("assistantMessageEvent") or {}).get("type")
                      if isinstance(v.get("assistantMessageEvent"),dict) else None}
                   for v in observed]
            try:proc.stdin.close()
            except Exception:pass
            try:proc.wait(timeout=3)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=3)
            receipt["native_exit"]=proc.returncode
            receipt["stderr_tail"]="".join(stderr)[-2048:]
            server.shutdown();server.server_close();watcher.join(timeout=3)
            save()
    print(json.dumps({"status":"PASS" if receipt["finished"] else "FAIL",
          "sessions":[x["session_id"] for x in receipt["cases"]],
          "source_blob":EXPECTED_BLOB,"provider_requests":len(receipt["provider_calls"]),
          "controls_rejected":len(controls),"errors":receipt["errors"]}))
if __name__=="__main__":main()
