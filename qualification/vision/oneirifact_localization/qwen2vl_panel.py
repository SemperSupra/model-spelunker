#!/usr/bin/env python3
"""Prospectively fixed local CPU visual and language screen. No API inference."""
import argparse,hashlib,io,json,os,resource,time,zipfile
from pathlib import Path
import localization as oracle
T=Path(__file__).with_name("treatment-qwen2vl-r2.json")
def sha(b):return hashlib.sha256(b).hexdigest()
def file_sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()
def load(p):return json.loads(p.read_text(encoding="utf-8"))
def dump(p,v):
    tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(v,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    tmp.replace(p)
def prepare(t,archive,root):
    expected=t["task"]["input_manifest"]
    if file_sha(archive)!=t["task"]["archive_sha256"]:raise ValueError("archive identity")
    if file_sha(oracle.DEF)!=t["task"]["definition_sha256"]:raise ValueError("task definition mismatch")
    root.mkdir(exist_ok=False,parents=True)
    with zipfile.ZipFile(archive) as z:
        names=[x.filename for x in z.infolist() if not x.is_dir()]
        if len(set(names))!=len(names) or set(names)!=set(expected["files"])|{"manifest.json"}:
            raise ValueError("archive members")
        if json.loads(z.read("manifest.json"))!=expected:raise ValueError("manifest mismatch")
        if sum(x.file_size for x in z.infolist())>2_000_000:raise ValueError("archive expansion")
        for name,h in expected["files"].items():
            b=z.read(name)
            if sha(b)!=h:raise ValueError("file hash "+name)
            p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
    dump(root/"manifest.json",expected)
def hydrate(t,out):
    from huggingface_hub import model_info,snapshot_download
    c=t["candidate"]
    info=model_info(c["model"],revision=c["revision"],token=False)
    if info.sha!=c["revision"] or info.private or info.gated or info.disabled:
        raise ValueError("model access/identity mismatch")
    if str(getattr(info.card_data,"license","")).lower()!=c["license_required"]:
        raise ValueError("model license metadata mismatch")
    local=Path(snapshot_download(c["model"],revision=c["revision"],allow_patterns=list(c["model_files"]),token=False,max_workers=2))
    files={p.relative_to(local).as_posix():file_sha(p) for p in local.rglob("*") if p.is_file()}
    if files!=c["model_files"]:raise ValueError("pinned file hashes mismatch")
    for p in local.glob("*.json"):
        d=load(p)
        if isinstance(d,dict) and d.get("auto_map"):raise ValueError("unexpected custom code")
    dump(out/"model-identity.json",{"model":c["model"],"revision":c["revision"],"license_metadata":c["license_required"],"files":files})
    return local
def infer(t,root,model_dir,out):
    import torch,transformers
    from PIL import Image
    from transformers import AutoProcessor,Qwen2VLForConditionalGeneration
    c=t["candidate"];r=c["runtime"]
    if torch.__version__!=r["torch"] or transformers.__version__!=r["transformers"]:raise ValueError("runtime mismatch")
    torch.set_num_threads(r["threads"]);torch.set_num_interop_threads(1);torch.manual_seed(r["seed"])
    proc=AutoProcessor.from_pretrained(model_dir,local_files_only=True,trust_remote_code=False,min_pixels=r["min_pixels"],max_pixels=r["max_pixels"])
    model=Qwen2VLForConditionalGeneration.from_pretrained(model_dir,local_files_only=True,trust_remote_code=False,use_safetensors=True,torch_dtype=torch.float32,attn_implementation="eager",low_cpu_mem_usage=True).to("cpu").eval()
    receipt={"treatment_sha256":file_sha(T),"model_identity_sha256":file_sha(out/"model-identity.json"),"task_id":t["task"]["id"],"runtime":r,"rows":[]}
    for i,entry in enumerate(t["panel"]):
        ident,lang=entry["id"],entry["language"]
        paths=[root/"inputs"/ident/(name+".png") for name in ("reference","observed")]
        hashes=[file_sha(p) for p in paths]
        for p,h in zip(paths,hashes):
            if h!=t["task"]["input_manifest"]["files"][p.relative_to(root).as_posix()]:raise ValueError("input mismatch")
        images=[]
        for p in paths:
            with Image.open(p) as im:images.append(im.convert("RGB"))
        labels=t["labels"][lang]
        messages=[{"role":"user","content":[{"type":"text","text":labels[0]+":"},{"type":"image"},{"type":"text","text":labels[1]+":"},{"type":"image"},{"type":"text","text":t["prompts"][lang]}]}]
        template=proc.apply_chat_template(messages,add_generation_prompt=True,tokenize=False)
        inputs=proc(text=[template],images=images,return_tensors="pt")
        if inputs["input_ids"].shape[-1]>2048:raise ValueError("unexpected context")
        print("ATTEMPT "+json.dumps({"index":i,"id":ident,"language":lang,"task_id":entry["task_id"]}),flush=True)
        start=time.monotonic()
        with torch.inference_mode():result=model.generate(**inputs,max_new_tokens=r["max_new_tokens"],do_sample=False)
        n=inputs["input_ids"].shape[-1]
        generated=result[0,n:]
        raw=proc.decode(generated,skip_special_tokens=True)
        row={**entry,"image_sha256":hashes,"prompt_sha256":sha(template.encode()),"raw":raw,"input_tokens":n,"output_tokens":len(generated),"elapsed_ms":round((time.monotonic()-start)*1000)}
        receipt["rows"].append(row);receipt["peak_rss_kib"]=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        dump(out/"observations.json",receipt)
        print("OBSERVATION="+json.dumps(row,ensure_ascii=True,sort_keys=True),flush=True)
def score(t,root,out):
    obs=load(out/"observations.json")
    if obs["treatment_sha256"]!=file_sha(T) or obs["model_identity_sha256"]!=file_sha(out/"model-identity.json"):raise ValueError("receipt identity")
    rows=obs["rows"]
    if len(rows)!=18 or [(r["id"],r["language"],r["task_id"]) for r in rows]!=[(r["id"],r["language"],r["task_id"]) for r in t["panel"]]:raise ValueError("panel incomplete")
    truth=load(root/"truth.json")
    if file_sha(root/"truth.json")!=t["task"]["input_manifest"]["files"]["truth.json"]:raise ValueError("truth identity")
    for row in rows:
        ident=row["id"]
        want=[t["task"]["input_manifest"]["files"]["inputs/"+ident+"/"+k+".png"] for k in ("reference","observed")]
        if row["image_sha256"]!=want:raise ValueError("stimulus provenance")
    en=oracle.score(truth,[r for r in rows if r["language"]=="en"])
    pairs={}
    for lang in ("en","de","th"):
        panel=[]
        for r in rows:
            if r["language"]!=lang or r["id"] not in t["multilingual_task"]["matched_cases"]:continue
            expected=truth[r["id"]]
            try:
                p=oracle.response(r["raw"])
                state=p["state"]
                loc=oracle.iou(expected["bbox"],p["bbox"]) if state==expected["state"]=="DEFECT" else None
                exact=state==expected["state"] and (expected["state"]!="DEFECT" or loc>=.5)
            except (ValueError,TypeError):
                state="MALFORMED";loc=None;exact=False
            panel.append({"id":r["id"],"truth":expected["state"],"state":state,"iou":loc,"correct":exact})
        if len(panel)!=3:raise ValueError("matched panel")
        pairs[lang]={"correct":sum(x["correct"] for x in panel),"states_correct":sum(x["state"]==x["truth"] for x in panel),"false_clearances":sum(x["truth"]!="OK" and x["state"]=="OK" for x in panel),"malformed":sum(x["state"]=="MALFORMED" for x in panel),"rows":panel}
    report={"scope":"development smoke; no promotion","treatment_sha256":file_sha(T),"english":en,"matched_languages":pairs,"total_calls":len(rows),"peak_rss_kib":obs["peak_rss_kib"],"summed_inference_ms":sum(r["elapsed_ms"] for r in rows)}
    dump(out/"score.json",report)
    print("PANEL_SCORE="+json.dumps(report,sort_keys=True,separators=(",",":")),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=("prepare","hydrate","infer","score"))
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--archive",type=Path);p.add_argument("--model-dir",type=Path)
    a=p.parse_args();t=load(T)
    if a.action=="prepare":prepare(t,a.archive,a.root)
    elif a.action=="hydrate":
        a.out.mkdir(parents=True,exist_ok=True);m=hydrate(t,a.out);(a.out/"model-path.txt").write_text(str(m))
    elif a.action=="infer":
        infer(t,a.root,a.model_dir,a.out)
    else:score(t,a.root,a.out)
