#!/usr/bin/env python3
"""One bounded loopback-only model call. No model-generated code or tool calls."""
import hashlib
import json
import sys
import time
import urllib.request
from pathlib import Path

T=Path(__file__).with_name("treatment-qwen17-r1.json")
def main():
    t=json.loads(T.read_text())
    c=t["candidate"]
    r=c["runtime"]
    instruction=sys.stdin.read()
    cases=json.loads(Path("cases.json").read_text())
    prompt=instruction+"\nCases JSON:\n"+json.dumps(cases,separators=(",",":"),sort_keys=True)
    data={"model":c["model"]["name"],"prompt":prompt,"stream":False,
          "think":r["think"],"format":r["format"],"options":{k:r[k] for k in ("num_ctx","num_predict","num_thread","temperature","seed")}}
    body=json.dumps(data).encode()
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request=urllib.request.Request("http://127.0.0.1:11434/api/generate",data=body,headers={"Content-Type":"application/json"})
    start=time.monotonic()
    print("SYNTHETIC_ATTEMPT="+json.dumps({"id":t["id"],"request_sha256":hashlib.sha256(body).hexdigest(),"request_bytes":len(body),"attempt":1}),flush=True)
    try:
        with opener.open(request,timeout=t["limits"]["http_timeout_seconds"]) as response:
            raw=response.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError("response cap")
        result=json.loads(raw)
        if result.get("done") is not True or not isinstance(result.get("response"),str):
            raise ValueError("incomplete response")
        if result.get("model")!=c["model"]["name"]:raise ValueError("model alias mismatch")
        if result.get("error"):raise ValueError("provider error")
        with Path("answers.json").open("x",encoding="utf-8") as f:f.write(result["response"])
        obs={k:result.get(k) for k in ("model","done_reason","prompt_eval_count","eval_count","total_duration","load_duration","prompt_eval_duration","eval_duration")}
        obs["elapsed_ms"]=round((time.monotonic()-start)*1000)
        obs["response_sha256"]=hashlib.sha256(raw).hexdigest()
        obs["model_output_sha256"]=hashlib.sha256(result["response"].encode()).hexdigest()
        print("SYNTHETIC_RESULT="+json.dumps(obs,sort_keys=True),flush=True)
        usage={k:result.get(v) for k,v in (("input","prompt_eval_count"),("output","eval_count"))}
        print("MODEL_SPELUNKER_USAGE="+json.dumps(usage),flush=True)
        print("MODEL_SPELUNKER_TOOL_CALLS=0",flush=True)
        print("MODEL_SPELUNKER_PROVIDER_OBSERVATIONS="+json.dumps([{"provider":"ollama-local","model":result["model"],"input_tokens":usage["input"],"output_tokens":usage["output"],"elapsed_ms":obs["elapsed_ms"]}]),flush=True)
    except Exception as e:
        print("SYNTHETIC_RUNTIME_ERROR="+type(e).__name__+": "+str(e)[:400],flush=True)
        return 2
    return 0
if __name__=="__main__":sys.exit(main())
