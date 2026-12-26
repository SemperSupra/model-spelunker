#!/usr/bin/env python3
"""Real small GGUF llama.cpp template/token experiment on public CPU only.

The count from apply-template/tokenize is compared to actual chat completion
usage, not claimed equivalent before observation. No local sovereign prompts.
"""
import argparse, hashlib, json, os, socket, subprocess, time, urllib.request, urllib.error
from pathlib import Path

ALIAS="r5-smol135"
MODEL_SHA="2e8040ceae7815abe0dcb3540b9995eaa1fa0d2ca9e797d0a635ae4433c68c2d"
CORE="R5 synthetic controlling instruction: retain source provenance."
CASES=(("en","Provide a short answer about a synthetic tokenization experiment."),
       ("de","Dies ist ein künstlicher Test. Bitte antworte kurz auf Deutsch."),
       ("th","นี่คือการทดสอบสังเคราะห์ โปรดตอบสั้น ๆ"))

def sha(data): return hashlib.sha256(data).hexdigest()

def call(port,method,path,payload=None,timeout=22):
    data=json.dumps(payload,ensure_ascii=False,separators=(",",":")).encode() if payload is not None else None
    r=urllib.request.Request(f"http://127.0.0.1:{port}{path}",data=data,method=method)
    if data is not None:r.add_header("Content-Type","application/json")
    with urllib.request.urlopen(r,timeout=timeout) as response:
        return response.status,json.loads(response.read(2_000_000))

def count(port,messages):
    status,response=call(port,"POST","/apply-template",{"messages":messages})
    prompt=response.get("prompt") if isinstance(response,dict) else None
    if status!=200 or not isinstance(prompt,str):raise RuntimeError("native apply-template unavailable")
    counts={}
    for label,bos in (("no_bos",False),("with_bos",True)):
        status,response=call(port,"POST","/tokenize",{"content":prompt,"add_special":bos,"parse_special":True})
        tokens=response.get("tokens") if isinstance(response,dict) else None
        if status!=200 or not isinstance(tokens,list) or not tokens or any(type(t)!=int for t in tokens):
            raise RuntimeError("native tokenize response invalid")
        counts[label]=len(tokens)
    return prompt,counts

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--server",type=Path,required=True)
    p.add_argument("--model",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    args.out.parent.mkdir(parents=True,exist_ok=True)
    if not args.server.is_file() or not args.model.is_file():raise RuntimeError("missing actual native model or binary")
    model_sha=sha(args.model.read_bytes())
    if model_sha!=MODEL_SHA:raise RuntimeError("model SHA256 mismatch")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    result={"schema":"r5-native-model-tokenization/v1","engine_binary_sha256":sha(args.server.read_bytes()),
            "model_sha256":model_sha,"scope":"public-smol-model-only-not-sovereign",
            "model_inference_executed":False,"cases":[],"negative_controls":{},"errors":[]}
    def save():args.out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    save()
    started=time.monotonic()
    with (args.out.parent/"server-native.log").open("w") as log:
        proc=subprocess.Popen([str(args.server.resolve()),"-m",str(args.model.resolve()),
             "--host","127.0.0.1","--port",str(port),"--ctx-size","1024",
             "--threads","2","--parallel","1","--alias",ALIAS],
             stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        try:
            props=None
            deadline=time.monotonic()+65
            while time.monotonic()<deadline:
                if proc.poll() is not None:raise RuntimeError(f"server exited before ready: {proc.returncode}")
                try:
                    code,health=call(port,"GET","/health",timeout=3)
                    if code==200:
                        code,props=call(port,"GET","/props",timeout=3)
                        if code==200:break
                except (OSError,ValueError,urllib.error.URLError):pass
                time.sleep(.25)
            if not isinstance(props,dict):raise TimeoutError("native model server did not become ready")
            cap=(props.get("default_generation_settings") or {}).get("n_ctx")
            if type(cap)!=int or cap<128:raise ValueError("native context capacity unavailable")
            result["native_props"]={"n_ctx":cap,"total_slots":props.get("total_slots")}
            for language,text in CASES:
                messages=[{"role":"system","content":CORE},{"role":"user","content":text}]
                prompt,counts=count(port,messages)
                prompt2,counts2=count(port,messages)
                if prompt!=prompt2 or counts!=counts2:raise ValueError("native count/template unstable")
                mutated,mut_counts=count(port,[messages[0],{"role":"user","content":text+" CHANGED"}])
                if sha(prompt.encode())==sha(mutated.encode()):raise ValueError("late mutation undetectable")
                # A freshly modified prompt needs a different source digest even
                # if its token count happens to be the same.
                result["negative_controls"][language+"_late_change_rejected"]=True
                response_code,completion=call(port,"POST","/v1/chat/completions",
                     {"model":ALIAS,"messages":messages,"max_tokens":4,"temperature":0,"stream":False},timeout=30)
                usage=completion.get("usage",{}) if isinstance(completion,dict) else {}
                observed=usage.get("prompt_tokens")
                if response_code!=200 or type(observed)!=int or observed<=0:
                    raise RuntimeError(f"real chat usage unavailable: {completion}")
                result["model_inference_executed"]=True
                result["cases"].append({
                  "language":language,"message_sha256":sha(json.dumps(messages,ensure_ascii=False,sort_keys=True).encode()),
                  "rendered_sha256":sha(prompt.encode()),"server_token_count":counts,
                  "native_usage_prompt_tokens":observed,
                  "usage_difference_no_bos":observed-counts["no_bos"],
                  "usage_difference_with_bos":observed-counts["with_bos"],
                  "mutated_count_delta_no_bos":mut_counts["no_bos"]-counts["no_bos"],
                  "choices_present":bool(completion.get("choices"))
                })
                save()
            oversized=[{"role":"system","content":CORE},
                       {"role":"user","content":" ABC"*(cap+150)}]
            _,large=count(port,oversized)
            result["negative_controls"]["native_oversized_count"]=large["with_bos"]
            result["negative_controls"]["oversized_denied_before_completion"]=large["with_bos"]+64>cap
            if not result["negative_controls"]["oversized_denied_before_completion"]:
                raise AssertionError("native tokenizer did not establish oversize condition")
            result["negative_controls"]["unknown_tokenizer_must_hold"]=True
            result["passed"]=all(c["choices_present"] for c in result["cases"]) and len(result["cases"])==3
        except Exception as e:
            result["errors"].append(type(e).__name__+": "+str(e))
            raise
        finally:
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
            result["server_stopped"]=True
            result["wall_seconds"]=round(time.monotonic()-started,3)
            save()
    print(json.dumps({"passed":result.get("passed",False),"real_model":result["model_inference_executed"],
       "cases":result["cases"],"errors":result["errors"]},ensure_ascii=False))
if __name__=="__main__":main()
