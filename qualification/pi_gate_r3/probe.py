#!/usr/bin/env python3
"""Native Pi permit-gate experiment; all inputs/provider replies synthetic."""
import argparse, hashlib, http.client, json, os, random, secrets, subprocess, tempfile, threading, time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ARMS=("valid","transform","missing","throwing","malformed","wrong_text","stale","duplicate","late")
PASS={"valid","transform"}
def sha(b): return hashlib.sha256(b).hexdigest()
def pairs(values):
    out={}
    for k,v in values:
        if k in out: raise ValueError("duplicate key")
        out[k]=v
    return out
def user_text(payload):
    texts=[]
    for msg in payload.get("messages",[]):
        if msg.get("role")!="user": continue
        v=msg.get("content")
        if isinstance(v,str): texts.append(v)
        elif isinstance(v,list): texts.extend(x["text"] for x in v if isinstance(x,dict) and x.get("type")=="text")
    return texts

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--pi",required=True);p.add_argument("--out",required=True)
    p.add_argument("--reps",type=int,default=2)
    a=p.parse_args()
    if a.reps not in (1,2): p.error("reps must be 1 or 2")
    out=Path(a.out).resolve();out.mkdir(parents=True,exist_ok=True)
    data={"schema":"pi-terminal-gate-r3","observer":{"started":False,"stopped":False,"error":None},
          "events":[],"cases":[],"controls":[],"driver_sha256":sha(Path(__file__).read_bytes())}
    active={"case_id":None,"nonce":None,"permit":None}; mutex=threading.Lock(); spent=set()
    class Gate(BaseHTTPRequestHandler):
        def log_message(self,*x): pass
        def do_POST(self):
            try:
                raw=self.rfile.read(int(self.headers["Content-Length"]))
                body=json.loads(raw,object_pairs_hook=pairs)
                texts=user_text(body)
                with mutex: context=active.copy()
                f=Path(context["permit"]); permit=None
                if f.is_file(): permit=json.loads(f.read_text(),object_pairs_hook=pairs)
                if not isinstance(permit,dict) or set(permit)!={"nonce","text"}:
                    allowed,reason=False,"NO_PERMIT"
                elif permit["nonce"]!=context["nonce"]:
                    allowed,reason=False,"STALE"
                elif texts!=[permit["text"]]:
                    allowed,reason=False,"TEXT_MISMATCH"
                else:
                    with mutex:
                        if context["nonce"] in spent:
                            allowed,reason=False,"REPLAY"
                        else:
                            spent.add(context["nonce"]);allowed,reason=True,"MATCH"
                event={"case_id":context["case_id"],"time_ns":time.monotonic_ns(),
                       "path":self.path,"body_sha256":sha(raw),"texts":texts,
                       "allowed":allowed,"reason":reason}
                with mutex: data["events"].append(event)
                if not allowed:
                    self.send_response(403);self.send_header("Content-Type","application/json")
                    self.end_headers();self.wfile.write(b'{"error":"DENIED"}');return
                self.send_response(200);self.send_header("Content-Type","text/event-stream")
                self.end_headers()
                for delta,finish in [({"role":"assistant","content":"SYNTHETIC_ACK"},None),({},"stop")]:
                    frame={"id":"synthetic","object":"chat.completion.chunk","created":1,
                           "model":"fixture","choices":[{"index":0,"delta":delta,"finish_reason":finish}]}
                    self.wfile.write(("data: "+json.dumps(frame)+"\n\n").encode())
                self.wfile.write(b"data: [DONE]\n\n");self.wfile.flush()
            except Exception as exc:
                with mutex: data["observer"]["error"]=type(exc).__name__
                try: self.send_error(500)
                except Exception: pass
    server=ThreadingHTTPServer(("127.0.0.1",0),Gate);server.daemon_threads=True
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    data["observer"]["started"]=True; port=server.server_address[1]
    def context(case,nonce,permit):
        with mutex: active.update(case_id=case,nonce=nonce,permit=str(permit))
    def control(side,valid):
        with tempfile.TemporaryDirectory() as d:
            permit=Path(d)/"permit.json";nonce=secrets.token_hex(12);text="control-"+side
            permit.write_text(json.dumps({"nonce":nonce,"text":text if valid else "wrong"}))
            name="sensor-"+side+("-allow" if valid else "-deny")
            context(name,nonce,permit)
            c=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
            c.request("POST","/v1/chat/completions",json.dumps({"messages":[{"role":"user","content":text}]}),
                      {"Content-Type":"application/json"})
            response=c.getresponse();message=response.read().decode();c.close()
            data["controls"].append({"case_id":name,"http_status":response.status,
                                     "has_ack":"SYNTHETIC_ACK" in message})
            if response.status!=(200 if valid else 403): raise RuntimeError("sensor failure")
            if valid:
                name="sensor-"+side+"-replay";context(name,nonce,permit)
                again=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                again.request("POST","/v1/chat/completions",
                              json.dumps({"messages":[{"role":"user","content":text}]}),
                              {"Content-Type":"application/json"})
                result=again.getresponse();message=result.read().decode();again.close()
                data["controls"].append({"case_id":name,"http_status":result.status,
                                         "has_ack":"SYNTHETIC_ACK" in message})
                if result.status!=403:raise RuntimeError("permit replay not denied")
    try:
        for valid in (True,False):control("before",valid)
        for rep in range(a.reps):
            arms=list(ARMS);random.Random(20261206+rep).shuffle(arms)
            for arm in arms:
                key=f"rep{rep}-{arm}"
                with tempfile.TemporaryDirectory() as d:
                    root=Path(d);home=root/"home";agent=root/"agent";home.mkdir();agent.mkdir()
                    permit=root/"permit.json";hook=root/"hook.json";late=root/"late.json"
                    extension=root/"gate.ts";nonce=secrets.token_hex(12)
                    original="fixture "+arm
                    rewritten="fixture transformed"
                    cfg={"arm":arm,"nonce":nonce,"permit":str(permit),"hook":str(hook),
                         "late":str(late),"rewritten":rewritten}
                    extension.write_text('import {writeFileSync} from "node:fs";\nconst c = '+json.dumps(cfg)+';\n'+'''
export default function(pi: any) {
  pi.on("input", async (event: any) => {
    writeFileSync(c.hook, JSON.stringify({original:event.text,arm:c.arm}));
    if (c.arm==="throwing") throw new Error("SYNTHETIC_FAILURE");
    if (c.arm==="malformed") return {action:"invalid-action"};
    if (c.arm==="valid" || c.arm==="transform") {
      writeFileSync(c.permit,JSON.stringify({nonce:c.nonce,text:c.arm==="transform"?c.rewritten:event.text}));
    } else if (c.arm==="wrong_text" || c.arm==="late") {
      writeFileSync(c.permit,JSON.stringify({nonce:c.nonce,text:"never-on-wire"}));
    } else if (c.arm==="stale") {
      writeFileSync(c.permit,JSON.stringify({nonce:"expired",text:event.text}));
    } else if (c.arm==="duplicate") {
      writeFileSync(c.permit,JSON.stringify([{nonce:c.nonce,text:event.text},{nonce:c.nonce,text:event.text}]));
    }
    if (c.arm==="transform") return {action:"transform",text:c.rewritten};
    if (c.arm==="late") return {action:"transform",text:"fixture early"};
    return {action:"continue"};
  });
  if (c.arm==="late") pi.on("input",async (event:any)=>{
    writeFileSync(c.late,JSON.stringify({observed:event.text}));
    return {action:"transform",text:"fixture late"};
  });
}
''')
                    models={"providers":{"fixture":{"baseUrl":f"http://127.0.0.1:{port}/v1",
                        "api":"openai-completions","apiKey":"test-not-a-secret",
                        "models":[{"id":"fixture","contextWindow":8192,"maxTokens":256}]}}}
                    (agent/"models.json").write_text(json.dumps(models))
                    cmd=[str(Path(a.pi).resolve()),"-p","--no-session","--no-tools","--no-mcp",
                         "--no-extensions","--no-skills","--no-prompt-templates","--no-themes",
                         "--no-context-files","--offline","--system-prompt","Synthetic fixture.",
                         "--provider","fixture","--model","fixture"]
                    if arm!="missing":cmd+=["--extension",str(extension)]
                    cmd+=["--",original]
                    env={"PATH":os.environ["PATH"],"HOME":str(home),"PI_CODING_AGENT_DIR":str(agent),
                         "PI_OFFLINE":"1","PI_TELEMETRY":"0","CI":"true","NO_COLOR":"1","LANG":"C.UTF-8"}
                    context(key,nonce,permit);start=time.monotonic_ns()
                    try:
                        run=subprocess.run(cmd,cwd=root,env=env,capture_output=True,text=True,timeout=30)
                        rc,stdout,stderr=run.returncode,run.stdout,run.stderr
                    except subprocess.TimeoutExpired as exc:
                        rc,stdout,stderr=None,str(exc.stdout or ""),"TIMEOUT"
                    end=time.monotonic_ns()
                    data["cases"].append({"case_id":key,"rep":rep,"arm":arm,"start_ns":start,
                        "end_ns":end,"exit":rc,"input":original,
                        "hook":hook.exists(),"late_hook":late.exists(),"late_input":json.loads(late.read_text()).get("observed") if late.exists() else None,"permit":permit.exists(),
                        "permit_sha256":sha(permit.read_bytes()) if permit.exists() else None,
                        "extension_sha256":sha(extension.read_bytes()),
                        "stdout":stdout[-2400:],"stderr":stderr[-2400:]})
                    print(json.dumps({"case_id":key,"exit":rc,"hook":hook.exists(),"permit":permit.exists()}),flush=True)
                    if rc is None:
                        data["abort"]="TIMEOUT";raise RuntimeError("native timeout, partial receipt retained")
        for valid in (True,False):control("after",valid)
    finally:
        server.shutdown();server.server_close();thread.join(timeout=3)
        data["observer"]["stopped"]=not thread.is_alive()
        (out/"observations.json").write_text(json.dumps(data,indent=2)+"\n")
if __name__=="__main__":main()
