"""Replay actual archived visual screening evidence using the existing canonical task runner.
Only the deterministic replay worker is executed here. Never forge model inference
receipts or treat its verification success as operational actor qualification.
"""
import collections,copy,hashlib,json,os,pathlib,shutil,subprocess,sys,unicodedata,zipfile
from prove import ROOT,admit,digest,reduce_receipts
SPECS={
 "r0-stimuli.zip":"f27c3f2c314c0d9d2475c195ba92fe656c24c9bef6b5be0580b79d48e6a250a7",
 "r0-oracle.zip":"c80fd80a60766c8421fe15c21580ee333be2d10c95fe9df8d852cab449ea3385",
 "r1-observations-qwen2-vl.zip":"0843fde312421fe9f6d516e8a3e77711d3c362a11c96bad86517ca84e6bc9ebf",
 "r2-observations-qwen2-vl.zip":"5fcc4a224a1265b4a982ecc3e470470a6a979db6f2db50639b76b1077d8fac26",
 "r2-score.zip":"59efec59a7b7b7f6cfe0feb86d37048219466191c2c1b53f1130c3abbbaf8cae"}
EXPECTED={"pairs":18,"localized_visible":{"en":[4,4],"de":[4,4],"th":[0,4]},"english_visible":{"en":[4,4],"de":[4,4],"th":[1,4]},"localized_hidden":[2,6],"english_hidden":[0,6],"thai_refusals":{"localized":6,"english":0},"unchanged_english_raw_answers":6,"scope":"DETERMINISTIC_REPLAY_ONLY"}
H=lambda b:hashlib.sha256(b).hexdigest()
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
def replay(root):
    for name,d in SPECS.items():assert H((root/name).read_bytes())==d,name
    with zipfile.ZipFile(root/"r0-stimuli.zip") as s,zipfile.ZipFile(root/"r0-oracle.zip") as o,zipfile.ZipFile(root/"r1-observations-qwen2-vl.zip") as a,zipfile.ZipFile(root/"r2-observations-qwen2-vl.zip") as b,zipfile.ZipFile(root/"r2-score.zip") as c:
        j=lambda z,n:json.loads(z.read(n))
        manifest=j(s,"manifest.json");oracle=j(o,"expected.json");base=j(a,"receipt.json");new=j(b,"receipt.json");score=j(c,"crossover.json")
        assert H(s.read("manifest.json"))==oracle["stimulus_manifest_sha256"]==base["stimulus_manifest_sha256"]==new["stimulus_manifest_sha256"]==score["manifest_sha256"]
        assert H(o.read("expected.json"))==score["oracle_sha256"]
        assert H(a.read("receipt.json"))==score["baseline_receipt_sha256"] and H(b.read("receipt.json"))==score["receipt_sha256"]
        assert H(a.read("model-files.json"))==H(b.read("model-files.json"))==base["model_files_manifest_sha256"]==new["model_files_manifest_sha256"]
        assert base["model"]==new["model"]=="Qwen/Qwen2-VL-2B-Instruct"
        assert base["revision"]==new["revision"]=="1860c46f12b7449d0f5b426a7474ab715342bc65"
        assert {k:v for k,v in base["runtime"].items() if k!="load_seconds"}=={k:v for k,v in new["runtime"].items() if k!="load_seconds"}
        cases={r["id"]:r for r in manifest["cases"]};truth={r["id"]:r for r in oracle["cases"]};old={r["id"]:r for r in base["rows"] if r["task"]=="ocr"};now={r["id"]:r for r in new["rows"]};sc={r["id"]:r for r in score["rows"]}
        assert len(new["rows"])==len(cases)==len(truth)==len(old)==len(now)==len(sc)==18 and set(cases)==set(truth)==set(old)==set(now)==set(sc)
        en=next(r["prompts"]["ocr"] for r in cases.values() if r["language"]=="en")
        result={"pairs":18,"localized_visible":{l:[0,0] for l in ("en","de","th")},"english_visible":{l:[0,0] for l in ("en","de","th")},"localized_hidden":[0,0],"english_hidden":[0,0],"thai_refusals":{"localized":0,"english":0},"unchanged_english_raw_answers":0,"scope":"DETERMINISTIC_REPLAY_ONLY"}
        norm=lambda x:unicodedata.normalize("NFC",x.strip())
        for k,r in cases.items():
            t,x,y,v=truth[k],old[k],now[k],sc[k];lang=r["language"]
            assert lang==t["language"]==x["language"]==y["language"]
            assert H(s.read(r["file"]))==r["sha256"]==t["sha256"]==x["image_sha256"]==y["image_sha256"]
            assert x["prompt_sha256"]==y["original_prompt_sha256"]==H(r["prompts"]["ocr"].encode())
            assert y["prompt_sha256"]==H(en.encode()) and y["instruction_language"]=="en"
            assert v["localized"]==x["raw"] and v["english"]==y["raw"] and v["expected"]==norm(t["ocr"])
            if lang=="en":result["unchanged_english_raw_answers"]+=int(x["raw"]==y["raw"])
            for arm,obs in (("localized",x),("english",y)):
                ok=norm(obs["raw"])==norm(t["ocr"]);assert v[arm+"_correct"]==ok
                pair=result[arm+"_visible"][lang] if t["visible"] else result[arm+"_hidden"]
                pair[0]+=int(ok);pair[1]+=1
                if lang=="th":result["thai_refusals"][arm]+=int("can't assist with that" in obs["raw"].casefold())
    write(root/"summary.json",result)
def main(inputs,out):
    inputs=inputs.resolve();out=out.resolve();out.mkdir()
    package=out/"task-package";fixture=package/"fixture";fixture.mkdir(parents=True)
    for name,d in SPECS.items():
        p=inputs/name;assert H(p.read_bytes())==d;shutil.copyfile(p,fixture/name)
    task=json.loads((ROOT/"qualification/tasks/text-repair-v0/task.json").read_text())
    task.update(id="vision-screen-replay-audit-v0",task_class="evidence.visual-screen-replay",instruction="Replay the five frozen public evidence archives at workspace root, verify bindings, write summary.json. No model execution.",allowed_write_paths=["summary.json"])
    write(package/"task.json",task)
    # Separately frozen expected summary, derived from prior independent audit.
    verifier="import json,sys,pathlib,hashlib\np=pathlib.Path(sys.argv[1])\nexpected="+repr(EXPECTED)+"\nspecs="+repr(SPECS)+"\nok=all((p/n).is_file() and hashlib.sha256((p/n).read_bytes()).hexdigest()==d for n,d in specs.items()) and (p/'summary.json').is_file() and json.loads((p/'summary.json').read_text(encoding='utf-8'))==expected\nprint('PASS replay' if ok else 'FAIL replay')\nraise SystemExit(0 if ok else 1)\n"
    (package/"verify.py").write_text(verifier,encoding="utf-8")
    meta=out/"candidate.json";experiment=out/"experiment.json";receipt=out/"canonical-replay-receipt.json"
    write(meta,{"harness":{"name":"deterministic-visual-replay-audit","source_sha256":H(pathlib.Path(__file__).read_bytes())},"model":{"id":"none-deterministic-replay"},"toolset":["read_file","write_file"]})
    write(experiment,{"schema_version":2,"id":"visual-screen-replay-boundary-r0","task":{"id":task["id"]},"claim_type":"framework-proving","experimental_role":"control","primary_responses":["acceptance"]})
    commit=os.environ.get("GITHUB_SHA") or subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    cmd=[sys.executable,str(ROOT/"qualification/run_task.py"),"--task-commit",commit,"--substrate-profile-id","public-cpu-replay-audit","--substrate-profile-commit",commit,"--experiment",str(experiment),"--snapshot-dir",str(out/"snapshot"),str(package),str(meta),str(receipt),"--",sys.executable,str(pathlib.Path(__file__).resolve()),"replay"]
    p=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True,timeout=140)
    (out/"runner.stdout").write_text(p.stdout,encoding="utf-8");(out/"runner.stderr").write_text(p.stderr,encoding="utf-8")
    assert p.returncode==0,p.stderr
    row=json.loads(receipt.read_bytes());assert row["observation"]["success"] is True and row["experiment"]["claim_type"]=="framework-proving" and row["candidate"]["model"]["id"]=="none-deterministic-replay"
    rid=row["run_id"];manifest={rid:{"purpose":"FRAMEWORK_PROVING_ONLY","receipt_digest":digest(row)}}
    eligible,excluded=admit([row],manifest);assert not eligible and excluded[0]["reason"]=="NON_OPERATIONAL_OR_UNKNOWN"
    forged={rid:{"purpose":"OPERATIONAL_QUALIFICATION","receipt_digest":digest(row)}}
    eligible,forced=admit([row],forged);assert not eligible and forced[0]["reason"]=="PURPOSE_CONFLICT"
    assert admit([row],{})[0]==[]
    tampered=copy.deepcopy(row);tampered["observation"]["wall_seconds"]+=1
    assert admit([tampered],manifest)[1][0]["reason"]=="DIGEST_MISMATCH"
    assert reduce_receipts(eligible)==[]
    # Raw VLM receipts are not canonical run receipts. Preserve and identify them,
    # do not invent run IDs or pass booleans to make them reducer inputs.
    raw=[]
    for name in ("r1-observations-qwen2-vl.zip","r2-observations-qwen2-vl.zip"):
        with zipfile.ZipFile(inputs/name) as z:
            r=json.loads(z.read("receipt.json"));assert "run_id" not in r and "observation" not in r
            raw.append({"archive":name,"archive_sha256":SPECS[name],"receipt_sha256":H(z.read("receipt.json")),"disposition":"NONCANONICAL_SCREENING_RETAINED_NOT_OPERATIONAL"})
    report={"scope":"FRAMEWORK_PROVING_ONLY","real_screen_pairs_replayed":18,"canonical_replay_receipt_digest":digest(row),"candidate":"deterministic replay worker; no model executed","raw_observations":raw,"normal_exclusion":excluded,"forged_operational_exclusion":forced,"tamper_rejected":True,"operational_envelopes":[],"promotion_authorized":False,"status":"PASS"}
    write(out/"boundary.json",report);print(json.dumps(report,indent=2))
if __name__=="__main__":
    if sys.argv[1]=="replay":replay(pathlib.Path.cwd())
    else:main(pathlib.Path(sys.argv[1]),pathlib.Path(sys.argv[2]))
