#!/usr/bin/env python3
"""R7-A: bounded direct-native Pi package source intervention on free public CPU.

No proxy for model inference. This mutates ONLY ephemeral npm package bytes
after exact original SHA verification. Never install adapted package in prod.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time
import urllib.request
import urllib.error

MODEL_SHA="6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653"
MODULE_SHA="7e80e985f50d968dfd4422ed501d87280236470bff996c8f05f18d220dce1e53"
CORE="Public synthetic arithmetic test: answer with only the final numeral, no prose."
CASES=(("en","What is two plus two? Return only the numeral."),
       ("de","Was ist zwei plus zwei? Antworte nur mit der Zahl."),
       ("th","สองบวกสองเท่ากับเท่าไร? ตอบเป็นตัวเลขเท่านั้น"))
def sha(b:bytes)->str:return hashlib.sha256(b).hexdigest()
def api(port:int,path:str,payload=None,timeout=10):
    data=json.dumps(payload,ensure_ascii=False,separators=(",",":")).encode() if payload is not None else None
    r=urllib.request.Request(f"http://127.0.0.1:{port}{path}",data=data,
                             method="POST" if data is not None else "GET")
    if data:r.add_header("Content-Type","application/json")
    with urllib.request.urlopen(r,timeout=timeout) as f:return f.status,json.loads(f.read(500000))
def count(port:int,messages):
    status,result=api(port,"/apply-template",{"messages":messages})
    prompt=result.get("prompt")
    if status!=200 or not isinstance(prompt,str):raise RuntimeError("native chat template unavailable")
    status,data=api(port,"/tokenize",{"content":prompt,"add_special":True,"parse_special":True})
    ids=data.get("tokens")
    if status!=200 or not isinstance(ids,list) or not ids or any(type(i)!=int for i in ids):
        raise RuntimeError("native model token witness absent")
    return len(ids),sha(prompt.encode())
def port():
    with socket.socket() as s:s.bind(("127.0.0.1",0));return s.getsockname()[1]
def main():
    p=argparse.ArgumentParser()
    for name in ("pi","module","model","server","out"):p.add_argument("--"+name,required=True,type=Path)
    args=p.parse_args()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    for name in ("pi","module","model","server"):
        if not getattr(args,name).is_file():raise RuntimeError("mandatory actual native artifact absent: "+name)
    if sha(args.model.read_bytes())!=MODEL_SHA:raise RuntimeError("GGUF identity mismatch")
    original=args.module.read_bytes()
    if sha(original)!=MODULE_SHA:raise RuntimeError("installed native Pi source SHA mismatch")
    source=original.decode()
    match=re.findall(r"\bCONTEXT_SAFETY_TOKENS\s*=\s*4096\b",source)
    if len(match)!=1:raise RuntimeError("unapproved source change or multiple patch seams")
    alternative=re.sub(r"\bCONTEXT_SAFETY_TOKENS\s*=\s*4096\b",
                       "CONTEXT_SAFETY_TOKENS = 256",source,count=1).encode()
    if alternative==original:raise RuntimeError("patch was not applied")
    findings={"schema":"r7-native-pi-source-adaptation/v1",
              "scope":"test-only isolated npm package, actual direct Pi and GGUF",
              "model_sha256":MODEL_SHA,"pi_original_compiled_sha256":MODULE_SHA,
              "pi_adapted_compiled_sha256":sha(alternative),"model_inference":True,
              "controls":[],"cases":[],"errors":[]}
    def save():args.out.write_text(json.dumps(findings,ensure_ascii=False,indent=2)+"\n")
    save()
    pp=port()
    with (args.out.parent/"real-model-server.log").open("w") as log:
        proc=subprocess.Popen([str(args.server.resolve()),"-m",str(args.model.resolve()),
             "--host","127.0.0.1","--port",str(pp),"--ctx-size","1024",
             "--threads","2","--parallel","1","--alias","fixture"],
             stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        try:
            until=time.monotonic()+70
            props=None
            while time.monotonic()<until:
                if proc.poll() is not None:raise RuntimeError("llama model exited before ready")
                try:
                    code,data=api(pp,"/health",timeout=3)
                    if code==200:
                        code,props=api(pp,"/props",timeout=3)
                        if code==200:break
                except (OSError,ValueError,urllib.error.URLError):pass
                time.sleep(.25)
            cap=(props.get("default_generation_settings") or {}).get("n_ctx") if isinstance(props,dict) else None
            if type(cap)!=int or cap!=1024:raise RuntimeError("actual backend effective capacity unexpected")
            findings["native_n_ctx"]=cap
            # This prescreen ensures only the declared text-only small requests
            # are considered; no tool/media/native inference without preflight.
            for lang,text in CASES:
                messages=[{"role":"system","content":CORE},{"role":"user","content":text}]
                tokens,digest=count(pp,messages)
                if tokens+64+64>cap:raise RuntimeError("actual native prompt over capacity")
                findings["controls"].append({"language":lang,"native_prompt_tokens":tokens,
                                            "rendered_sha256":digest,"admission":"admitted"})
            too_large=[{"role":"system","content":CORE},
                       {"role":"user","content":" XYZ"*(cap+100)}]
            bad_count,_=count(pp,too_large)
            if bad_count+64+64<=cap:raise RuntimeError("oversized prompt was not held before direct Pi")
            findings["negative_oversized"]={"tokens":bad_count,"preflight":"HOLD_NO_DISPATCH"}
            def run(arm,lang,text):
                with tempfile.TemporaryDirectory(prefix="r7-pi-direct-") as root:
                    home=Path(root)/"home";agent=Path(root)/"agent"
                    home.mkdir();agent.mkdir()
                    models={"providers":{"fixture":{"baseUrl":f"http://127.0.0.1:{pp}/v1",
                             "api":"openai-completions","apiKey":"test-only-not-secret",
                             "models":[{"id":"fixture","contextWindow":1024,"maxTokens":64}]}}}
                    (agent/"models.json").write_text(json.dumps(models))
                    env={"PATH":os.environ["PATH"],"HOME":str(home),"PI_CODING_AGENT_DIR":str(agent),
                         "CI":"true","NO_COLOR":"1","PI_OFFLINE":"1","PI_TELEMETRY":"0","LANG":"C.UTF-8"}
                    cmd=[str(args.pi.resolve()),"-p","--no-session","--no-tools","--no-mcp",
                          "--no-extensions","--no-skills","--no-prompt-templates",
                          "--no-themes","--no-context-files","--offline",
                          "--provider","fixture","--model","fixture","--system-prompt",CORE,"--",text]
                    t=time.monotonic()
                    result=subprocess.run(cmd,cwd=root,env=env,capture_output=True,text=True,timeout=30)
                    item={"arm":arm,"language":lang,"exit":result.returncode,
                          "stdout":result.stdout[-300:],"stdout_chars":len(result.stdout),
                          "stderr_tail":result.stderr[-500:],"elapsed_seconds":round(time.monotonic()-t,3),
                          "independent_arithmetic_accept":result.stdout.strip()=="4" and result.returncode==0}
                    findings["cases"].append(item)
                    save()
                    print(json.dumps({k:item[k] for k in ("arm","language","exit","stdout_chars","independent_arithmetic_accept")}),flush=True)
            # Original baseline has the one-token defect and is never
            # represented as an accepted task, even if a prompt transiently works.
            for lang,text in CASES:run("original",lang,text)
            if sha(args.module.read_bytes())!=MODULE_SHA:raise RuntimeError("baseline changed package source")
            args.module.write_bytes(alternative)
            if sha(args.module.read_bytes())!=sha(alternative):raise RuntimeError("adapted source readback failed")
            for lang,text in CASES:run("adapted",lang,text)
            findings["baseline_accepted"]=sum(x["independent_arithmetic_accept"] for x in findings["cases"] if x["arm"]=="original")
            findings["adapted_accepted"]=sum(x["independent_arithmetic_accept"] for x in findings["cases"] if x["arm"]=="adapted")
            findings["status"]="PASS_BOUNDED" if findings["adapted_accepted"]==3 else "HOLD"
        except Exception as e:
            findings["errors"].append(type(e).__name__+": "+str(e))
            raise
        finally:
            # Put original upstream source bytes back even though this job's
            # ephemeral package is discarded. Proves no silent persist-through.
            args.module.write_bytes(original)
            findings["original_source_restored"]=sha(args.module.read_bytes())==MODULE_SHA
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
            findings["server_stopped"]=True
            save()
    print(json.dumps({"status":findings.get("status"),"baseline_accepted":findings.get("baseline_accepted"),
         "adapted_accepted":findings.get("adapted_accepted"),"errors":findings["errors"]}))
    if findings.get("status")!="PASS_BOUNDED":raise SystemExit(2)
if __name__=="__main__":main()
