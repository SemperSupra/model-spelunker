"""R1: two larger/cross-family candidates on the immutable R0 workload.
No model admission. The selected upstream commit prefix is resolved to the full
commit before any download; model files and inputs are independently bound.
"""
import argparse, importlib.util, json, os, pathlib, re, resource, time
from PIL import Image

spec=importlib.util.spec_from_file_location("r0",pathlib.Path(__file__).with_name("evoforge-matched-screen-r0.py"))
r0=importlib.util.module_from_spec(spec);spec.loader.exec_module(r0)
CANDIDATES={
    "smol-full":("HuggingFaceTB/SmolVLM-Instruct","bb436dc"),
    "qwen2-vl":("Qwen/Qwen2-VL-2B-Instruct","1860c46"),
}
def infer(root,key):
    import torch, transformers
    from transformers import AutoProcessor,AutoModelForVision2Seq,Qwen2VLForConditionalGeneration
    from huggingface_hub import HfApi,snapshot_download
    stim=root/"stimuli";out=root/("observations-"+key);out.mkdir(parents=True,exist_ok=True)
    manifest=r0.load(stim/"manifest.json")
    assert len(manifest["cases"])==18 and len({c["id"] for c in manifest["cases"]})==18
    assert not (root/"oracle").exists()
    for c in manifest["cases"]:assert r0.sha(stim/c["file"])==c["sha256"]
    name,prefix=CANDIDATES[key]
    info=HfApi().model_info(name,revision=prefix,files_metadata=True)
    revision=info.sha
    assert re.fullmatch(r"[a-f0-9]{40}",revision) and revision.startswith(prefix)
    allowed=[s.rfilename for s in info.siblings if "/" not in s.rfilename and (s.rfilename.endswith((".json",".safetensors",".txt",".model")) or s.rfilename=="README.md")]
    assert any(p.endswith(".safetensors") for p in allowed)
    r0.dump(out/"upstream.json",{"model":name,"requested_prefix":prefix,"resolved_revision":revision,"allowed_files":allowed})
    local=pathlib.Path(snapshot_download(name,revision=revision,allow_patterns=allowed))
    files={str(f.relative_to(local)):r0.sha(f) for f in sorted(local.rglob("*")) if f.is_file()}
    assert set(files)==set(allowed)
    r0.dump(out/"model-files.json",{"model":name,"revision":revision,"files":files})
    torch.set_num_threads(min(4,os.cpu_count() or 2));torch.set_num_interop_threads(1);torch.manual_seed(0)
    start=time.monotonic()
    if key=="qwen2-vl":
        processor=AutoProcessor.from_pretrained(local,trust_remote_code=False,min_pixels=56*56,max_pixels=768*768)
        cls=Qwen2VLForConditionalGeneration
        processor_policy={"min_pixels":56*56,"max_pixels":768*768,"native_model_processor":True}
    else:
        processor=AutoProcessor.from_pretrained(local,trust_remote_code=False,size={"longest_edge":768})
        cls=AutoModelForVision2Seq
        processor_policy={"longest_edge":768,"native_model_processor":True}
    model=cls.from_pretrained(local,torch_dtype=torch.float32,attn_implementation="eager",trust_remote_code=False,use_safetensors=True,low_cpu_mem_usage=True).to("cpu").eval()
    meta={"model":name,"revision":revision,"model_files_manifest_sha256":r0.sha(out/"model-files.json"),
          "stimulus_manifest_sha256":r0.sha(stim/"manifest.json"),
          "runtime":{"torch":torch.__version__,"transformers":transformers.__version__,"device":"cpu","dtype":"float32","processor":processor_policy,"max_new_tokens":32,"seed":0,"greedy":True,"load_seconds":time.monotonic()-start}}
    rows=[]
    for c in manifest["cases"]:
        with Image.open(stim/c["file"]) as image:
            for task,prompt in c["prompts"].items():
                messages=[{"role":"user","content":[{"type":"image"},{"type":"text","text":prompt}]}]
                template=processor.apply_chat_template(messages,add_generation_prompt=True)
                inputs=processor(text=[template],images=[image.convert("RGB")],return_tensors="pt")
                t=time.monotonic()
                with torch.inference_mode():result=model.generate(**inputs,max_new_tokens=32,do_sample=False)
                elapsed=time.monotonic()-t
                raw=processor.decode(result[0][inputs["input_ids"].shape[-1]:],skip_special_tokens=True).strip()
                rows.append({"id":c["id"],"language":c["language"],"task":task,"image_sha256":c["sha256"],"prompt_sha256":r0.digest(prompt.encode()),"raw":raw,"seconds":elapsed})
                r0.dump(out/"receipt.json",{**meta,"rows":rows,"peak_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
                print(key,c["id"],task,repr(raw),flush=True)
    assert len(rows)==36

def score(root):
    selected={}
    for k,(name,prefix) in CANDIDATES.items():
        out=root/("observations-"+k)
        r=r0.load(out/"receipt.json");up=r0.load(out/"upstream.json");files=r0.load(out/"model-files.json")
        rev=r["revision"]
        assert r["model"]==name==up["model"]==files["model"]
        assert rev==up["resolved_revision"]==files["revision"] and re.fullmatch(r"[a-f0-9]{40}",rev) and rev.startswith(prefix)
        assert set(files["files"])==set(up["allowed_files"]) and all(re.fullmatch(r"[a-f0-9]{64}",v) for v in files["files"].values())
        selected[k]=(name,rev)
    r0.MODELS=selected;r0.score(root)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("stage",choices=["infer","score"]);p.add_argument("--root",default="r1-evidence");p.add_argument("--model",choices=CANDIDATES);a=p.parse_args()
    root=pathlib.Path(a.root)
    if a.stage=="infer":
        assert a.model is not None;infer(root,a.model)
    else:score(root)
