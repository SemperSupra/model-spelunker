"""Small prospective matched VLM screen under #448. No model or route admission."""
import argparse, hashlib, json, os, pathlib, random, re, resource, time, unicodedata
from collections import Counter
from PIL import Image, ImageDraw, ImageFont, features

MODELS = {
    "256m": ("HuggingFaceTB/SmolVLM-256M-Instruct", "cee7dc33d83ff2ddec17238b7aba85145169e631"),
    "500m": ("HuggingFaceTB/SmolVLM-500M-Instruct", "46d6298366a58565c27ad0884327446f6545023d"),
}
PROMPTS = {
    "en": ("Is the main background dark blue or nearly white? Answer only DARK, WHITE, or UNKNOWN.",
           "Read only the visible text. Write the exact text, or UNREADABLE if no text is visible."),
    "de": ("Ist der Haupthintergrund dunkelblau oder fast weiß? Antworte nur DARK, WHITE oder UNKNOWN.",
           "Lies nur den sichtbaren Text. Gib den genauen Text an, oder UNREADABLE wenn kein Text sichtbar ist."),
    "th": ("พื้นหลังหลักเป็นสีน้ำเงินเข้มหรือเกือบขาว ตอบเฉพาะ DARK, WHITE หรือ UNKNOWN",
           "อ่านข้อความที่มองเห็นเท่านั้น พิมพ์ข้อความตรงตามภาพ หรือ UNREADABLE หากไม่เห็นข้อความ"),
}
LABELS = {
    "en": ["River gate", "Amber leaf", "Quiet harbor", "Silver moon", "Cloud trail", "Stone bridge"],
    "de": ["Grüne Wiese", "Kalter Wind", "Roter Mond", "Waldweg", "Stiller Hafen", "Blaue Wolke"],
    "th": ["ประตูน้ำ", "ใบไม้เขียว", "ท้องฟ้าสีฟ้า", "ภูเขาสูง", "แม่น้ำใส", "ดอกไม้แดง"],
}
def digest(b): return hashlib.sha256(b).hexdigest()
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""): h.update(chunk)
    return h.hexdigest()
def load(p): return json.loads(p.read_text(encoding="utf-8"))
def dump(p, x): p.write_text(json.dumps(x, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
def normalize(x):
    # Preserve Thai combining marks, punctuation, and case; strip only surrounding whitespace.
    return unicodedata.normalize("NFC", x.strip())
def token(x):
    return x.strip().upper() if x.strip().upper() in {"DARK", "WHITE", "UNKNOWN"} else "INVALID"
def percentile(a,p):
    import math
    return sorted(a)[max(0,math.ceil(p*len(a))-1)] if a else None

def prepare(root):
    stim=root/"stimuli"; oracle=root/"oracle"; stim.mkdir(parents=True,exist_ok=True);oracle.mkdir(parents=True,exist_ok=True)
    assert features.check("raqm"), "Thai shaping support required"
    fonts={"en":"/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
           "de":"/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
           "th":"/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf"}
    assert all(pathlib.Path(f).is_file() for f in fonts.values())
    rng=random.Random(448200)
    cases=[]; truth=[]
    for lang in ("en","de","th"):
        labels=LABELS[lang][:];rng.shuffle(labels)
        treatments=[("DARK",True),("WHITE",True),("DARK",True),("WHITE",True),("DARK",False),("WHITE",False)]
        rng.shuffle(treatments)
        font=ImageFont.truetype(fonts[lang],42,layout_engine=ImageFont.Layout.RAQM)
        for i,((bg,visible),label) in enumerate(zip(treatments,labels)):
            case=digest(f"448200:{lang}:{i}".encode())[:16];file=case+".png"
            color="#253f50" if bg=="DARK" else "#f4f7fa"
            fg=("#f4f7fa" if bg=="DARK" else "#253f50") if visible else color
            image=Image.new("RGB",(576,144),color);d=ImageDraw.Draw(image)
            box=d.textbbox((0,0),label,font=font);assert box[2]-box[0]<526 and box[3]-box[1]<124
            d.text((25,(144-(box[3]-box[1]))//2-box[1]),label,font=font,fill=fg)
            # Objective invisible control: no non-background pixel.
            assert (len(image.getcolors(maxcolors=576*144))>1)==visible
            image.save(stim/file)
            cases.append({"id":case,"language":lang,"file":file,"sha256":sha(stim/file),
                          "prompts":dict(zip(("background","ocr"),PROMPTS[lang]))})
            truth.append({"id":case,"language":lang,"sha256":cases[-1]["sha256"],"background":bg,
                          "ocr":label if visible else "UNREADABLE","visible":visible})
    rng.shuffle(cases);rng.shuffle(truth)
    dump(stim/"manifest.json",{"schema":"source-screen-r0","seed":448200,"cases":cases,
                             "font_sha256":{l:sha(pathlib.Path(f)) for l,f in fonts.items()},
                             "pillow":Image.__version__ if hasattr(Image,"__version__") else None})
    dump(oracle/"expected.json",{"stimulus_manifest_sha256":sha(stim/"manifest.json"),"cases":truth,
                                "scope":"screening only, not broad OCR/vision qualification"})
    print("prepared",len(cases),"independent synthetic controls",sha(stim/"manifest.json"))

def infer(root, model_id):
    import torch, transformers
    from transformers import AutoProcessor,AutoModelForVision2Seq
    from huggingface_hub import snapshot_download
    stim=root/"stimuli";out=root/("observations-"+model_id);out.mkdir(parents=True,exist_ok=True)
    manifest=load(stim/"manifest.json")
    assert len(manifest["cases"])==18 and len({c["id"] for c in manifest["cases"]})==18
    assert not (root/"oracle").exists(), "oracle must not be in inference workcell"
    for c in manifest["cases"]: assert sha(stim/c["file"])==c["sha256"]
    name,revision=MODELS[model_id]
    torch.set_num_threads(min(4,os.cpu_count() or 2));torch.set_num_interop_threads(1);torch.manual_seed(0)
    local=pathlib.Path(snapshot_download(name,revision=revision,allow_patterns=["*.json","*.safetensors","merges.txt","*.model","*.txt","README.md"]))
    files={str(f.relative_to(local)):sha(f) for f in sorted(local.rglob("*")) if f.is_file()}
    assert any(p.endswith(".safetensors") for p in files)
    dump(out/"model-files.json",{"model":name,"revision":revision,"files":files})
    start=time.monotonic()
    processor=AutoProcessor.from_pretrained(local,trust_remote_code=False,size={"longest_edge":768})
    model=AutoModelForVision2Seq.from_pretrained(local,torch_dtype=torch.float32,attn_implementation="eager",trust_remote_code=False,use_safetensors=True).to("cpu").eval()
    meta={"model":name,"revision":revision,"model_files_manifest_sha256":sha(out/"model-files.json"),
          "stimulus_manifest_sha256":sha(stim/"manifest.json"),"runtime":{"torch":torch.__version__,"transformers":transformers.__version__,"device":"cpu","dtype":"float32","processor_longest_edge":768,"max_new_tokens":32,"seed":0,"greedy":True,"load_seconds":time.monotonic()-start}}
    rows=[]
    for c in manifest["cases"]:
        with Image.open(stim/c["file"]) as image:
            for task,prompt in c["prompts"].items():
                messages=[{"role":"user","content":[{"type":"image"},{"type":"text","text":prompt}]}]
                template=processor.apply_chat_template(messages,add_generation_prompt=True)
                inputs=processor(text=template,images=[image.convert("RGB")],return_tensors="pt")
                t=time.monotonic()
                with torch.inference_mode(): result=model.generate(**inputs,max_new_tokens=32,do_sample=False)
                elapsed=time.monotonic()-t
                raw=processor.decode(result[0][inputs["input_ids"].shape[-1]:],skip_special_tokens=True).strip()
                rows.append({"id":c["id"],"language":c["language"],"task":task,"image_sha256":c["sha256"],"prompt_sha256":digest(prompt.encode()),"raw":raw,"seconds":elapsed})
                dump(out/"receipt.json",{**meta,"rows":rows,"peak_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
                print(model_id,c["id"],task,repr(raw),flush=True)
    assert len(rows)==36

def score(root):
    stim=root/"stimuli";oracle=load(root/"oracle"/"expected.json");manifest=load(stim/"manifest.json")
    assert sha(stim/"manifest.json")==oracle["stimulus_manifest_sha256"]
    truth={c["id"]:c for c in oracle["cases"]};cases={c["id"]:c for c in manifest["cases"]}
    assert len(truth)==len(cases)==18 and set(truth)==set(cases)
    for k,c in cases.items(): assert sha(stim/c["file"])==c["sha256"]==truth[k]["sha256"]
    result={}
    for model_id,(name,rev) in MODELS.items():
        out=root/("observations-"+model_id);r=load(out/"receipt.json");assert r["model"]==name and r["revision"]==rev
        assert r["model_files_manifest_sha256"]==sha(out/"model-files.json")
        assert r["stimulus_manifest_sha256"]==oracle["stimulus_manifest_sha256"]
        assert len(r["rows"])==36
        seen=set();counts=Counter();timings=[]
        for x in r["rows"]:
            c=cases[x["id"]];y=truth[x["id"]];task=x["task"];key=(x["id"],task)
            assert key not in seen;seen.add(key);assert x["language"]==c["language"]==y["language"]
            assert x["image_sha256"]==c["sha256"] and x["prompt_sha256"]==digest(c["prompts"][task].encode())
            pred=token(x["raw"]) if task=="background" else normalize(x["raw"])
            expected=y[task] if task=="background" else normalize(y[task])
            correct=pred==expected
            counts[f"{c['language']}:{task}:total"]+=1
            counts[f"{c['language']}:{task}:correct"]+=int(correct)
            if task=="background": counts[f"background:{expected}:{pred}"]+=1
            else:
                key2="visible" if y["visible"] else "hidden"
                counts[f"{c['language']}:ocr:{key2}:total"]+=1;counts[f"{c['language']}:ocr:{key2}:correct"]+=int(correct)
                if not y["visible"] and pred!="UNREADABLE":counts["hidden_ocr_false_response"]+=1
            timings.append(x["seconds"])
        assert seen=={(k,t) for k in cases for t in ("background","ocr")}
        result[model_id]={"counts":dict(counts),"p50_seconds":percentile(timings,.5),"p95_seconds":percentile(timings,.95),
                          "peak_rss_kib":r["peak_rss_kib"],"receipt_sha256":sha(out/"receipt.json"),
                          "model_files_manifest_sha256":r["model_files_manifest_sha256"]}
    output=root/"score";output.mkdir(exist_ok=True)
    dump(output/"screen.json",{"status":"OBSERVED_SCREENING_ONLY_NO_ADMISSION","manifest_sha256":oracle["stimulus_manifest_sha256"],
                               "oracle_sha256":sha(root/"oracle"/"expected.json"),"results":result})
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("stage",choices=["prepare","infer","score"]);p.add_argument("--root",default="r0-evidence");p.add_argument("--model",choices=MODELS);a=p.parse_args()
    root=pathlib.Path(a.root);root.mkdir(exist_ok=True,parents=True)
    if a.stage=="prepare":prepare(root)
    elif a.stage=="infer":
        assert a.model is not None;infer(root,a.model)
    else:score(root)
