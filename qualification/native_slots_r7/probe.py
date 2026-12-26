#!/usr/bin/env python3
"""R7-B actual llama.cpp slot observation under complete/cancelled public work.

Read-only /slots observer on localhost. No assertion that slot state is an
authenticated production terminal receipt. Backend identity scope is per server.
"""
from __future__ import annotations
import argparse, hashlib, http.client, json, os, socket, subprocess, threading, time, urllib.request, urllib.error
from pathlib import Path
GGUF_SHA="6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653"
CORE="R7 test-only model workload. No private information."
def sha(b):return hashlib.sha256(b).hexdigest()
def get(port,path,timeout=4):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}",timeout=timeout) as f:return f.status,f.read(750000)
def port():
    with socket.socket() as s:s.bind(("127.0.0.1",0));return s.getsockname()[1]
def main():
    ap=argparse.ArgumentParser()
    for arg in ("server","model","out"):ap.add_argument("--"+arg,required=True,type=Path)
    args=ap.parse_args()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    if sha(args.model.read_bytes())!=GGUF_SHA:raise RuntimeError("model bytes do not match selected GGUF")
    pp=port()
    observations={"schema":"r7-native-slots/v1","engine_binary_sha256":sha(args.server.read_bytes()),
                  "model_sha256":GGUF_SHA,"scope":"one public llama.cpp b13024 CPU process, untrusted slots observer",
                  "experiments":[],"errors":[]}
    def save():args.out.write_text(json.dumps(observations,ensure_ascii=False,indent=2)+"\n")
    save()
    with (args.out.parent/"server-native.log").open("w") as log:
        proc=subprocess.Popen([str(args.server.resolve()),"-m",str(args.model.resolve()),
             "--host","127.0.0.1","--port",str(pp),"--threads","1",
             "--ctx-size","2048","--parallel","1","--alias","fixture","--slots"],
             stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        try:
            deadline=time.monotonic()+70
            while time.monotonic()<deadline:
                if proc.poll() is not None:raise RuntimeError("model process exited before ready")
                try:
                    code,_=get(pp,"/health",timeout=2)
                    if code==200:break
                except (OSError,ValueError,urllib.error.URLError):pass
                time.sleep(.25)
            else:raise TimeoutError("llama model not ready")
            def slots():
                code,raw=get(pp,"/slots")
                data=json.loads(raw)
                if code!=200 or not isinstance(data,list) or len(data)!=1:
                    raise RuntimeError("slot API shape incompatible")
                slot=data[0]
                if not isinstance(slot,dict) or type(slot.get("is_processing"))!=bool:
                    raise RuntimeError("slot processing source unsupported")
                return {"id":slot.get("id"),"id_task":slot.get("id_task"),
                        "is_processing":slot["is_processing"],"n_ctx":slot.get("n_ctx")}
            initial=slots()
            if initial["is_processing"]:raise RuntimeError("engine was not idle at experiment start")
            observations["initial_slot"]=initial
            payload={"model":"fixture","messages":[{"role":"system","content":CORE},
                      {"role":"user","content":"Write a detailed fictional story in many paragraphs about a robot exploring a city."}],
                     "max_tokens":500,"temperature":0.8,"stream":True}
            request_body=json.dumps(payload,separators=(",",":")).encode()
            for rep,arm in [(1,"complete"),(2,"cancel"),(3,"complete"),(4,"cancel")]:
                trace=[]
                failures=[]
                stop=threading.Event()
                def observe():
                    while not stop.is_set():
                        try:
                            seen=slots()
                            trace.append({"ns":time.monotonic_ns(),**seen})
                        except Exception as e:
                            if len(failures)<5:failures.append(type(e).__name__+":"+str(e))
                        time.sleep(.008)
                watcher=threading.Thread(target=observe,daemon=True);watcher.start()
                start=time.monotonic_ns()
                conn=http.client.HTTPConnection("127.0.0.1",pp,timeout=30)
                status=None;first=""
                try:
                    conn.request("POST","/v1/chat/completions",request_body,
                                 {"Content-Type":"application/json"})
                    r=conn.getresponse();status=r.status
                    if status!=200:raise RuntimeError("native generation rejected")
                    if arm=="cancel":
                        # Close the client after the very first SSE data line.
                        # Backend may or may not terminate immediately; let
                        # native /slots establish observation, not HTTP closure.
                        first=r.readline().decode("utf8",errors="replace")[:500]
                        r.close()
                        conn.close()
                    else:
                        body=r.read(1500000)
                        first=body[:500].decode("utf8",errors="replace")
                        conn.close()
                finally:
                    try:conn.close()
                    except Exception:pass
                after_client_close=time.monotonic_ns()
                # Observe until the ACTUAL native server indicates idle again.
                idle=False
                until=time.monotonic()+12
                while time.monotonic()<until:
                    now=slots()
                    if not now["is_processing"]:
                        # A single idle poll may race before task launch.
                        if any(s["is_processing"] for s in trace):
                            idle=True;break
                    time.sleep(.015)
                stop.set();watcher.join(timeout=3)
                current=slots()
                if not trace or failures:
                    raise RuntimeError("slot sensor unavailable or failed: "+str(failures))
                had_busy=any(s["is_processing"] for s in trace)
                record={"rep":rep,"arm":arm,"status":status,"request_sha256":sha(request_body),
                        "first_response_sha256":sha(first.encode()),
                        "source_id_tasks":sorted(set(str(s["id_task"]) for s in trace if s["is_processing"])),
                        "native_slot_id":initial["id"],
                        "busy_observed":had_busy,"idle_after":idle,
                        "client_closed_ns":after_client_close,
                        "start_ns":start,
                        "native_slot_after_client_close":current,
                        "trace":trace[:1200],
                        "observer_errors":failures}
                observations["experiments"].append(record)
                save()
                print(json.dumps({k:record[k] for k in ("rep","arm","status","busy_observed","idle_after","source_id_tasks")}),flush=True)
                if not had_busy or not idle or current["is_processing"]:
                    raise RuntimeError("native slot processing->idle lifecycle not observed")
            observations["passed"]=len(observations["experiments"])==4
        except Exception as e:
            observations["errors"].append(type(e).__name__+": "+str(e))
            raise
        finally:
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
            observations["engine_stopped"]=True
            save()
    print(json.dumps({"passed":observations.get("passed"),"experiments":len(observations["experiments"]),
                      "errors":observations["errors"]}))
if __name__=="__main__":main()
