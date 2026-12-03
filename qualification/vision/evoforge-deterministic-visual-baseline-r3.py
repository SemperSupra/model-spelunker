"""R3 deterministic OCR and pixel baseline on exact existing public R0 stimuli.
This is tool qualification screening, not a VLM or autonomous acceptance claim.
"""
import argparse, collections, hashlib, importlib.util, json, os, pathlib, re, statistics, subprocess, time, unicodedata
from PIL import Image
spec=importlib.util.spec_from_file_location("r0",pathlib.Path(__file__).with_name("evoforge-matched-screen-r0.py"))
r0=importlib.util.module_from_spec(spec);spec.loader.exec_module(r0)
LANG={"en":"eng","de":"deu","th":"tha"}
def norm(x):return unicodedata.normalize("NFC",x.strip())
def sha(b):return hashlib.sha256(b).hexdigest()
def infer(root):
    stim=root/"stimuli";out=root/"observations";out.mkdir(parents=True,exist_ok=True)
    assert not (root/"oracle").exists()
    manifest=r0.load(stim/"manifest.json");assert len(manifest["cases"])==18 and len({c["id"] for c in manifest["cases"]})==18
    version=subprocess.check_output(["tesseract","--version"],text=True)
    langs=subprocess.check_output(["tesseract","--list-langs"],stderr=subprocess.STDOUT,text=True)
    data_root=pathlib.Path("/usr/share/tesseract-ocr/5/tessdata")
    files={lang:r0.sha(data_root/(lang+".traineddata")) for lang in LANG.values()}
    pkgs=subprocess.check_output(["dpkg-query","-W","-f=${Package}=${Version}\n","tesseract-ocr","tesseract-ocr-eng","tesseract-ocr-deu","tesseract-ocr-tha"],text=True)
    runtime={"version":version,"packages":pkgs,"language_data_sha256":files,"command":["tesseract","INPUT","stdout","-l","LANG","--psm","7"],"omp_thread_limit":"1","background_rule":"median of grayscale pixels <128 DARK, otherwise WHITE; fixed before execution; intended only solid synthetic backgrounds","blank_rule":"exact uniform RGB image => UNREADABLE; no general unreadability inference"}
    rows=[]
    for c in manifest["cases"]:
        p=stim/c["file"];assert r0.sha(p)==c["sha256"]
        lang=LANG[c["language"]]
        t=time.monotonic()
        with Image.open(p) as im:
            rgb=im.convert("RGB");extrema=rgb.getextrema();blank=all(x==y for x,y in extrema);hist=rgb.convert("L").histogram()
            pixels=rgb.width*rgb.height;cum=0
            for value,count in enumerate(hist):
                cum+=count
                if cum*2>=pixels:break
            bg="DARK" if value<128 else "WHITE"
        px_seconds=time.monotonic()-t
        t=time.monotonic()
        p1=subprocess.run(["tesseract",str(p),"stdout","-l",lang,"--psm","7"],capture_output=True,timeout=30,env={**os.environ,"OMP_THREAD_LIMIT":"1"})
        elapsed=time.monotonic()-t
        raw=p1.stdout.decode("utf-8",errors="strict")
        assert p1.returncode==0,p1.stderr.decode(errors="replace")
        basic=norm(raw) or "UNREADABLE"
        rows.append({"id":c["id"],"language":c["language"],"image_sha256":c["sha256"],"ocr_raw":raw,"ocr":basic,"ocr_blank_guarded":"UNREADABLE" if blank else basic,"uniform_rgb":blank,"background":bg,"median_gray":value,"pixel_seconds":px_seconds,"ocr_seconds":elapsed,"stderr":p1.stderr.decode(errors="replace")})
        r0.dump(out/"receipt.json",{"status":"OBSERVED_TOOL_SCREEN_ONLY_NO_ADMISSION","manifest_sha256":r0.sha(stim/"manifest.json"),"runtime":runtime,"rows":rows})
    assert len(rows)==18
def score(root):
    stim=root/"stimuli";o=r0.load(root/"oracle"/"expected.json");m=r0.load(stim/"manifest.json");r=r0.load(root/"observations"/"receipt.json")
    assert r0.sha(stim/"manifest.json")==o["stimulus_manifest_sha256"]==r["manifest_sha256"]
    cases={c["id"]:c for c in m["cases"]};truth={c["id"]:c for c in o["cases"]};rows={c["id"]:c for c in r["rows"]}
    assert len(r["rows"])==len(rows)==len(truth)==len(cases)==18 and set(rows)==set(cases)==set(truth)
    counts=collections.Counter();details=[]
    for k,c in cases.items():
        t,x=truth[k],rows[k];assert r0.sha(stim/c["file"])==c["sha256"]==x["image_sha256"]==t["sha256"] and c["language"]==t["language"]==x["language"]
        lang=c["language"];vis="visible" if t["visible"] else "hidden"
        assert x["ocr"]==(norm(x["ocr_raw"]) or "UNREADABLE")
        assert x["ocr_blank_guarded"]==("UNREADABLE" if x["uniform_rgb"] else x["ocr"])
        for task,expected,actual in [("background",t["background"],x["background"]),("ocr",t["ocr"],x["ocr"]),("ocr_blank_guarded",t["ocr"],x["ocr_blank_guarded"])]:
            group=f"{lang}:{task}:{vis}"
            counts[group+":total"]+=1;counts[group+":correct"]+=int(norm(actual)==norm(expected))
        counts["uniform_control_match"]+=int(x["uniform_rgb"]== (not t["visible"]))
        details.append({"id":k,"language":lang,"visibility":vis,"expected":t["ocr"],"expected_background":t["background"],**{a:x[a] for a in ("ocr_raw","ocr","ocr_blank_guarded","background","uniform_rgb","median_gray","pixel_seconds","ocr_seconds")}})
    p=root/"score";p.mkdir(exist_ok=True)
    result={"status":"OBSERVED_TOOL_SCREEN_ONLY_NO_ADMISSION","manifest_sha256":r["manifest_sha256"],"oracle_sha256":r0.sha(root/"oracle"/"expected.json"),"receipt_sha256":r0.sha(root/"observations"/"receipt.json"),"counts":dict(counts),"latency":{"ocr_p50_seconds":statistics.median(x["ocr_seconds"] for x in rows.values()),"ocr_p95_seconds":r0.percentile([x["ocr_seconds"] for x in rows.values()],.95),"pixel_p50_seconds":statistics.median(x["pixel_seconds"] for x in rows.values())},"rows":details}
    r0.dump(p/"baseline.json",result);print(json.dumps({k:v for k,v in result.items() if k!="rows"},ensure_ascii=False))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("stage",choices=["infer","score"]);p.add_argument("--root",default="r3-evidence");a=p.parse_args()
    (infer if a.stage=="infer" else score)(pathlib.Path(a.root))
