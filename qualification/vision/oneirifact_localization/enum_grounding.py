#!/usr/bin/env python3
"""Frozen enum-only matched crossover; no remote inference or hidden labels."""
import argparse,hashlib,json,resource,time
from pathlib import Path
import localization as oracle
import qwen2vl_panel as prior
T=Path(__file__).with_name("treatment-enum-grounding-r3.json")
def load(p):return json.loads(p.read_text(encoding="utf-8"))
def dump(p,v):prior.dump(p,v)
def sha(b):return hashlib.sha256(b).hexdigest()
def measure(a,b):
    count=lambda p,color:sum(p[i:i+3]==bytes(color) for i in range(0,len(p),3))
    return {"changed_pixels":sum(a[i:i+3]!=b[i:i+3] for i in range(0,len(a),3)),
        "reference_orange_pixels":count(a,oracle.PIN),"observed_orange_pixels":count(b,oracle.PIN),
        "observed_cover_color_pixels":count(b,oracle.COVER)}
def independent_label(m):
    if m["observed_cover_color_pixels"]:return "UNKNOWN"
    return "DEFECT" if m["changed_pixels"] else "OK"
def inputs(t,root,ident):
    paths=[root/"inputs"/ident/(name+".png") for name in ("reference","observed")]
    hs=[prior.file_sha(p) for p in paths]
    assert hs==[t["corpus"]["input_manifest"]["files"][p.relative_to(root).as_posix()] for p in paths]
    return paths,hs,measure(*(oracle.decode(p.read_bytes()) for p in paths))
def prepare(t,archive,root,out):
    prior.prepare({"task":t["corpus"]},archive,root)
    truth=load(root/"truth.json");ids=t["case_ids"]
    assert len(set(ids))==6 and sorted(truth[i]["state"] for i in ids)==["DEFECT","DEFECT","OK","OK","UNKNOWN","UNKNOWN"]
    rows=[]
    for i in ids:
        paths,hs,m=inputs(t,root,i)
        assert independent_label(m)==truth[i]["state"]
        rows.append({"id":i,"image_sha256":hs,"measurements":m})
    dump(out/"measurement-preflight.json",{"rows":rows,"oracle_agreement":6,"definition_sha256":prior.file_sha(T)})
def parse(raw):
    x=raw.strip().upper()
    return x if x in ("OK","DEFECT","UNKNOWN") else None
def infer(t,root,model_dir,out):
    import torch,transformers
    from PIL import Image
    from transformers import AutoProcessor,Qwen2VLForConditionalGeneration
    r=t["candidate"]["runtime"]
    assert torch.__version__==r["torch"] and transformers.__version__==r["transformers"]
    torch.set_num_threads(r["threads"]);torch.set_num_interop_threads(1);torch.manual_seed(r["seed"])
    proc=AutoProcessor.from_pretrained(model_dir,local_files_only=True,trust_remote_code=False,min_pixels=r["min_pixels"],max_pixels=r["max_pixels"])
    model=Qwen2VLForConditionalGeneration.from_pretrained(model_dir,local_files_only=True,trust_remote_code=False,use_safetensors=True,torch_dtype=torch.float32,attn_implementation="eager",low_cpu_mem_usage=True).to("cpu").eval()
    result={"task_id":t["id"],"definition_sha256":prior.file_sha(T),"model_identity_sha256":prior.file_sha(out/"model-identity.json"),"rows":[]}
    for j,ident in enumerate(t["case_ids"]):
        paths,hs,measures=inputs(t,root,ident)
        for mode in (("rgb","structured") if j%2==0 else ("structured","rgb")):
            content=[];images=[]
            if mode=="rgb":
                for label,p in zip(("Reference","Observed"),paths):
                    with Image.open(p) as im:images.append(im.convert("RGB"))
                    content.extend([{"type":"text","text":label+":"},{"type":"image"}])
            else:content.append({"type":"text","text":"Measured evidence (exact pixel counts): "+json.dumps(measures,sort_keys=True)})
            content.append({"type":"text","text":t["instruction"]})
            template=proc.apply_chat_template([{"role":"user","content":content}],add_generation_prompt=True,tokenize=False)
            x=proc(text=[template],images=images if images else None,return_tensors="pt")
            n=x["input_ids"].shape[-1];assert n<=2048
            start=time.monotonic()
            print("ATTEMPT "+json.dumps({"id":ident,"condition":mode}),flush=True)
            with torch.inference_mode():g=model.generate(**x,max_new_tokens=r["max_new_tokens"],do_sample=False)
            tokens=g[0,n:];raw=proc.decode(tokens,skip_special_tokens=True)
            row={"id":ident,"condition":mode,"image_sha256":hs,"prompt_sha256":sha(template.encode()),"raw":raw,"state":parse(raw),"elapsed_ms":round((time.monotonic()-start)*1000),"input_tokens":n,"output_tokens":len(tokens)}
            if mode=="structured":row["measurements"]=measures
            result["rows"].append(row);result["peak_rss_kib"]=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            dump(out/"observations.json",result);print("OBSERVATION="+json.dumps(row,sort_keys=True),flush=True)
def score(t,root,out):
    r=load(out/"observations.json");truth=load(root/"truth.json")
    assert r["definition_sha256"]==prior.file_sha(T) and r["model_identity_sha256"]==prior.file_sha(out/"model-identity.json")
    rows=r["rows"];assert len(rows)==12 and {(x["id"],x["condition"]) for x in rows}=={(i,c) for i in t["case_ids"] for c in t["conditions"]}
    report={}
    for mode in t["conditions"]:
        m=dict(cases=6,state_correct=0,false_clearances=0,false_alarms=0,unknown_correct=0,malformed=0,elapsed_ms=0)
        for x in rows:
            if x["condition"]!=mode:continue
            _,hs,measures=inputs(t,root,x["id"]);assert x["image_sha256"]==hs
            if mode=="structured":assert x["measurements"]==measures
            y=truth[x["id"]]["state"];p=parse(x["raw"]);assert p==x["state"]
            m["state_correct"]+=p==y;m["false_clearances"]+=p=="OK" and y!="OK"
            m["false_alarms"]+=p=="DEFECT" and y=="OK";m["unknown_correct"]+=p==y=="UNKNOWN";m["malformed"]+=p is None;m["elapsed_ms"]+=x["elapsed_ms"]
        m["smoke_pass"]=m["state_correct"]==6 and m["false_clearances"]==m["malformed"]==0
        report[mode]=m
    v={"task_id":t["id"],"definition_sha256":prior.file_sha(T),"conditions":report,"total_calls":12,"deterministic_measurement_baseline_correct":6,"scope":"development diagnostic, no promotion"}
    dump(out/"score.json",v);print("ENUM_SCORE="+json.dumps(v,sort_keys=True),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("action",choices=("prepare","hydrate","infer","score"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--archive",type=Path);p.add_argument("--model-dir",type=Path)
    a=p.parse_args();t=load(T)
    if a.action=="prepare":a.out.mkdir(parents=True,exist_ok=False);prepare(t,a.archive,a.root,a.out)
    elif a.action=="hydrate":
        m=prior.hydrate(t,a.out);(a.out/"model-path.txt").write_text(str(m))
    elif a.action=="infer":infer(t,a.root,a.model_dir,a.out)
    else:score(t,a.root,a.out)
