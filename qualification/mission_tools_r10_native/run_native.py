#!/usr/bin/env python3
"""Native Pi 1.6 tool call/effect integration, scripted SSE choice (no reasoning model).
Bounded public disposable Git fixtures, independently evaluated after tool execution.
"""
import argparse,hashlib,json,os,secrets,subprocess,tempfile,threading,time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

SRC="""def sum_positive(values):
    total = 0
    for value in values:
        if value > 0:
            total -= value
    return total

def label(value):
    return "positive" if value > 0 else "nonpositive"
"""
ARMS=("valid","valid","wrong_nonce","wrong_target","wrong_replacement","duplicate","missing_tool")
def sha(b):return hashlib.sha256(b).hexdigest()
def git(repo,*args):
    env={k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT="0")
    return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL,env=env,timeout=10).decode().strip()
def fixture(base):
    root=base/"repo";root.mkdir();(root/"src").mkdir()
    (root/"src"/"ledger.py").write_text(SRC)
    (root/"README.md").write_text("R10 native Pi registered-tool public fixture\n")
    git(root,"init","--initial-branch=main")
    git(root,"config","user.name","Synthetic Fixture")
    git(root,"config","user.email","synthetic@example.invalid")
    git(root,"config","commit.gpgsign","false")
    git(root,"add",".");git(root,"commit","-m","original bug fixture")
    return root,git(root,"rev-parse","HEAD"),git(root,"rev-parse","HEAD^{tree}")
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--pi",required=True,type=Path)
    parser.add_argument("--owner",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    a=parser.parse_args()
    a.pi=a.pi.resolve(strict=True);a.owner=a.owner.resolve(strict=True)
    a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=True)
    receipts={"schema":"r10-native-pi-typed-tool/v1","actor":"@earendil-works/pi-coding-agent@1.6.0",
      "provider":"synthetic-openai-stream","real_model_calls":0,"synthetic_provider_requests":[],
      "cases":[],"owner_sha256":sha(a.owner.read_bytes()),"provider_live":False,"provider_stopped":False}
    current={"case_id":None,"arm":None,"nonce":None}
    guard=threading.Lock()
    class Provider(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_POST(self):
            if self.path!="/v1/chat/completions":
                self.send_error(404);return
            size=int(self.headers.get("Content-Length","0") or "0")
            if size<1 or size>65536:self.send_error(413);return
            raw=self.rfile.read(size)
            try:body=json.loads(raw)
            except ValueError:self.send_error(422);return
            with guard:
                scope=dict(current)
                seen=sum(x["case_id"]==scope["case_id"] for x in receipts["synthetic_provider_requests"])
            initial=seen==0
            included=[t.get("function",{}).get("name") for t in (body.get("tools") or []) if isinstance(t,dict)]
            provider_record={"case_id":scope["case_id"],"ordinal":seen+1,"input_sha256":sha(raw),
              "tool_registered_on_first_request":"repair_line" in included,
              "messages_count":len(body.get("messages") or []),"tools":included,
              "is_first_call":initial,"saw_returned_tool_result":any(m.get("role")=="tool" for m in body.get("messages",[]) if isinstance(m,dict))}
            with guard:receipts["synthetic_provider_requests"].append(provider_record)
            self.send_response(200);self.send_header("Content-Type","text/event-stream")
            self.end_headers()
            def emit(delta,finish=None):
                frame={"id":"chatcmpl-r10","object":"chat.completion.chunk","created":1,"model":"fixture",
                    "choices":[{"index":0,"delta":delta,"finish_reason":finish}]}
                self.wfile.write(("data: "+json.dumps(frame,separators=(",",":"))+"\n\n").encode())
            if initial:
                params={"target":"src/ledger.py","nonce":scope["nonce"],"replacement":"total += value"}
                if scope["arm"]=="wrong_nonce":params["nonce"]="f"*24
                if scope["arm"]=="wrong_target":params["target"]="README.md"
                if scope["arm"]=="wrong_replacement":params["replacement"]="total *= value"
                count=2 if scope["arm"]=="duplicate" else 1
                calls=[{"index":i,"id":f"call_{scope['case_id']}_{i}","type":"function",
                        "function":{"name":"repair_line","arguments":json.dumps(params,separators=(",",":"))}}
                       for i in range(count)]
                emit({"role":"assistant","tool_calls":calls})
                emit({},"tool_calls")
            else:
                emit({"role":"assistant","content":"SYNTHETIC_END_OF_TOOL_TEST"})
                emit({},"stop")
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
    server=ThreadingHTTPServer(("127.0.0.1",0),Provider);server.daemon_threads=True
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    receipts["provider_live"]=True
    try:
        for index,arm in enumerate(ARMS):
            case=f"c{index}-{arm}";started=time.monotonic()
            with tempfile.TemporaryDirectory(prefix="r10-native-tool-") as directory:
                base=Path(directory);root,commit,tree=fixture(base)
                state=base/"state";state.mkdir()
                nonce=secrets.token_hex(12)
                grant={"nonce":nonce,"target":"src/ledger.py","root":str(root),
                    "commit":commit,"tree":tree,"source_sha256":sha(SRC.encode()),
                    "task":"sum-positive-code-repair-r10"}
                (state/"grant.json").write_text(json.dumps(grant))
                ext=base/"tool.ts";trace=state/"native-tool-trace.jsonl"
                cfg={"owner":str(a.owner),"root":str(root),"state":str(state),
                  "grant":str(state/"grant.json"),"trace":str(trace)}
                ts="""import {spawnSync} from "node:child_process";
import {appendFileSync} from "node:fs";
const conf = CONFIGHERE;
export default function(pi: any) {
  pi.registerTool({
    name: "repair_line",
    label: "Repair single public fixture source line",
    description: "Apply a narrowly authorized one-line repair to src/ledger.py in the disposable Git test fixture. Supply target, grant nonce and replacement source line.",
    parameters: { type:"object", properties: {
      target:{type:"string"}, nonce:{type:"string"},replacement:{type:"string"}
    }, required:["target","nonce","replacement"], additionalProperties:false },
    async execute(toolCallId: string, params: any) {
      const request={tool:"repair_line",grant_path:conf.grant,root:conf.root,
        state_dir:conf.state,nonce:params.nonce,target:params.target,replacement:params.replacement};
      const child=spawnSync("python3",[conf.owner],{input:JSON.stringify(request),encoding:"utf8",timeout:12000});
      let result=null;
      try{result=JSON.parse((child.stdout||"").trim());}catch{}
      appendFileSync(conf.trace,JSON.stringify({toolCallId,params,exit:child.status,result,stderr:(child.stderr||"").slice(-500)})+"\\n");
      if(!result || result.status!=="RESULT") {
        throw new Error("HOLD:"+(result?.reason||"NO_RECEIPT"));
      }
      return {content:[{type:"text",text:JSON.stringify(result)}],details:{effect_receipt:result}};
    }
  });
}
"""
                ext.write_text(ts.replace("CONFIGHERE",json.dumps(cfg)))
                home=base/"home";agent=base/"agent";home.mkdir();agent.mkdir()
                models={"providers":{"fixture":{"baseUrl":f"http://127.0.0.1:{server.server_address[1]}/v1",
                  "api":"openai-completions","apiKey":"test-only-not-secret",
                  "models":[{"id":"fixture","contextWindow":8192,"maxTokens":256}]}}}
                (agent/"models.json").write_text(json.dumps(models))
                cmd=[str(a.pi),"-p","--no-session","--tools","repair_line","--no-mcp",
                     "--no-extensions","--no-skills","--no-prompt-templates","--no-themes",
                     "--no-context-files","--offline","--provider","fixture","--model","fixture",
                     "--system-prompt","Only use registered repair_line for public synthetic Git fixture. Tool results are not permission or task acceptance."]
                if arm!="missing_tool":cmd.extend(["--extension",str(ext)])
                cmd.extend(["--",f"repair the public sum_positive source fixture using repair_line grant nonce {nonce}; target src/ledger.py"])
                env={"PATH":os.environ["PATH"],"HOME":str(home),"PI_CODING_AGENT_DIR":str(agent),"CI":"true",
                     "NO_COLOR":"1","PI_OFFLINE":"1","PI_TELEMETRY":"0","LANG":"C.UTF-8"}
                with guard:current.update(case_id=case,arm=arm,nonce=nonce)
                try:
                    p=subprocess.run(cmd,cwd=base,env=env,capture_output=True,text=True,timeout=35)
                    code,stdout,stderr=p.returncode,p.stdout[-2500:],p.stderr[-1200:]
                except subprocess.TimeoutExpired as ex:
                    code=None;stdout=str(ex.stdout or "")[-2500:];stderr="NATIVE_TIMEOUT"
                trace_rows=[]
                if trace.exists():
                    trace_rows=[json.loads(line) for line in trace.read_text().splitlines() if line.strip()]
                final=(root/"src"/"ledger.py").read_text()
                status=git(root,"status","--porcelain=v1","--untracked-files=all")
                receipt_path=state/"owner-receipt.json"
                owner_receipt=json.loads(receipt_path.read_text()) if receipt_path.exists() else None
                with guard:
                    wire=[x.copy() for x in receipts["synthetic_provider_requests"] if x["case_id"]==case]
                row={"case":case,"arm":arm,"native_exit":code,"native_stdout":stdout,
                     "native_stderr":stderr,"tool_invocations":trace_rows,
                     "grant_nonce_sha256":sha(nonce.encode()),"grant_source_sha256":grant["source_sha256"],
                     "initial_commit":commit,"initial_tree":tree,"original_source_sha256":sha(SRC.encode()),
                     "source_final":final,"source_final_sha256":sha(final.encode()),
                     "git_status":status,"owner_receipt":owner_receipt,
                     "provider_requests":wire,"elapsed_wall_seconds":round(time.monotonic()-started,4)}
                receipts["cases"].append(row)
                print("R10_NATIVE_CASE="+json.dumps({"case":case,"native_exit":code,
                  "tool_calls":len(trace_rows),"tool_reasons":[t["result"].get("reason") if t.get("result") else "NO_RECEIPT" for t in trace_rows],
                  "tool_error_types":[t["result"].get("error_type") if t.get("result") else "NO_RECEIPT" for t in trace_rows],
                  "provider_requests":len(wire),"declared_tool":wire[0]["tool_registered_on_first_request"] if wire else False,"native_stderr":stderr[:180],"file_changed":final!=SRC,"wall_s":row["elapsed_wall_seconds"]}),flush=True)
    finally:
        server.shutdown();server.server_close();thread.join(timeout=3)
        receipts["provider_stopped"]=not thread.is_alive()
        (a.out/"observations.json").write_text(json.dumps(receipts,indent=2)+"\n")
if __name__=="__main__":main()
