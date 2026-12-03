"""R2: same exact Qwen2-VL binding and image bytes; change OCR instruction language only. No admission."""
import argparse, importlib.util, json, os, pathlib, re, resource, time
from PIL import Image

spec=importlib.util.spec_from_file_location("r0",pathlib.Path(__file__).with_name("evoforge-matched-screen-r0.py"))
r0=importlib.util.module_from_spec(spec);spec.loader.exec_module(r0)
CANDIDATES={"qwen2-vl":("Qwen/Qwen2-VL-2B-Instruct","1860c46f12b7449d0f5b426a7474ab715342bc65")}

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
            for task,prompt in [("ocr",r0.PROMPTS["en"][1])]:
                messages=[{"role":"user","content":[{"type":"image"},{"type":"text","text":prompt}]}]
                template=processor.apply_chat_template(messages,add_generation_prompt=True)
                inputs=processor(text=[template],images=[image.convert("RGB")],return_tensors="pt")
                t=time.monotonic()
                with torch.inference_mode():result=model.generate(**inputs,max_new_tokens=32,do_sample=False)
                elapsed=time.monotonic()-t
                raw=processor.decode(result[0][inputs["input_ids"].shape[-1]:],skip_special_tokens=True).strip()
                rows.append({"id":c["id"],"language":c["language"],"task":task,"instruction_language":"en","original_prompt_sha256":r0.digest(c["prompts"]["ocr"].encode()),"image_sha256":c["sha256"],"prompt_sha256":r0.digest(prompt.encode()),"raw":raw,"seconds":elapsed})
                r0.dump(out/"receipt.json",{**meta,"rows":rows,"peak_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
                print(key,c["id"],task,repr(raw),flush=True)
    assert len(rows)==18

def score(root):
    import collections, unicodedata, math
    stim=root/"stimuli";oracle=r0.load(root/"oracle"/"expected.json");manifest=r0.load(stim/"manifest.json")
    assert r0.sha(stim/"manifest.json")==oracle["stimulus_manifest_sha256"]
    truth={c["id"]:c for c in oracle["cases"]};cases={c["id"]:c for c in manifest["cases"]}
    assert len(truth)==len(cases)==18 and set(truth)==set(cases)
    for k,c in cases.items(): assert r0.sha(stim/c["file"])==c["sha256"]==truth[k]["sha256"]
    base=root/"baseline";new=root/"observations-qwen2-vl";a=r0.load(base/"receipt.json");b=r0.load(new/"receipt.json")
    name,rev=CANDIDATES["qwen2-vl"]
    assert a["model"]==b["model"]==name and a["revision"]==b["revision"]==rev
    assert a["stimulus_manifest_sha256"]==b["stimulus_manifest_sha256"]==oracle["stimulus_manifest_sha256"]
    assert a["model_files_manifest_sha256"]==r0.sha(base/"model-files.json")==b["model_files_manifest_sha256"]==r0.sha(new/"model-files.json")
    for field in ("torch","transformers","device","dtype","processor","max_new_tokens","seed","greedy"):assert a["runtime"][field]==b["runtime"][field],field
    old={x["id"]:x for x in a["rows"] if x["task"]=="ocr"};now={x["id"]:x for x in b["rows"]}
    assert len(b["rows"])==len(old)==len(now)==18 and set(old)==set(now)==set(cases)
    out=[];counts=collections.Counter()
    norm=lambda x:unicodedata.normalize("NFC",x.strip())
    for k,c in cases.items():
        x,y=old[k],now[k];t=truth[k];lang=c["language"]
        assert x["language"]==y["language"]==t["language"]==lang
        assert x["image_sha256"]==y["image_sha256"]==c["sha256"]
        assert x["prompt_sha256"]==y["original_prompt_sha256"]==r0.digest(c["prompts"]["ocr"].encode())
        assert y["task"]=="ocr" and y["instruction_language"]=="en" and y["prompt_sha256"]==r0.digest(r0.PROMPTS["en"][1].encode())
        label=norm(t["ocr"]);visible="visible" if t["visible"] else "hidden"
        def refusal(z):return "can't assist with that" in z.casefold()
        for arm,z in [("localized",x),("english",y)]:
            k2=f"{lang}:{visible}:{arm}"
            counts[k2+":total"]+=1;counts[k2+":correct"]+=int(norm(z["raw"])==label)
            counts[f"{lang}:{arm}:refusals"]+=int(refusal(z["raw"]))
        out.append({"id":k,"language":lang,"visibility":visible,"expected":label,"localized":x["raw"],"english":y["raw"],"localized_correct":norm(x["raw"])==label,"english_correct":norm(y["raw"])==label,"localized_seconds":x["seconds"],"english_seconds":y["seconds"]})
    output=root/"score";output.mkdir(exist_ok=True)
    r0.dump(output/"crossover.json",{"status":"OBSERVED_PAIRED_LANGUAGE_CROSSOVER_ONLY_NO_ADMISSION","manifest_sha256":r0.sha(stim/"manifest.json"),"oracle_sha256":r0.sha(root/"oracle"/"expected.json"),"baseline_receipt_sha256":r0.sha(base/"receipt.json"),"receipt_sha256":r0.sha(new/"receipt.json"),"counts":dict(counts),"rows":out})
    print(json.dumps(dict(counts),ensure_ascii=False,indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("stage",choices=["infer","score"]);p.add_argument("--root",default="r2-evidence");p.add_argument("--model",choices=CANDIDATES);a=p.parse_args()
    root=pathlib.Path(a.root)
    if a.stage=="infer":
        assert a.model is not None;infer(root,a.model)
    else:score(root)
