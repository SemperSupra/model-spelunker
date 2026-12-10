#!/usr/bin/env python3
"""R7D offline original-output replay into disposable Git worktrees. No inference."""
import argparse,hashlib,importlib.util,json,os,subprocess,tarfile,tempfile
from pathlib import Path
FROZEN_ZIP_SHA="db5cda3d420e48350cc712f9afd95cd29852ce8a1853b8091672959f5593eecb"
GIT_BLOB="b3fcd0b25aa65543b8edea5f71094706f0d5731f"
MEDIAN=("def median_three(a, b, c):\n"
        "    ordered = sorted([a, b, c])\n"
        "    return ordered[0]\n")
def sha(b):return hashlib.sha256(b).hexdigest()
def git(repo,*args):
 env={k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
 env.update(GIT_OPTIONAL_LOCKS="0",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT="0")
 p=subprocess.run(["git","-C",str(repo),*args],env=env,capture_output=True,check=True,timeout=12)
 return p.stdout.decode().strip()
def load(path,name,blob=None):
 raw=path.read_bytes()
 if blob is not None:
  digest=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
  if digest!=blob:raise RuntimeError("pinned donor drift: "+name)
 spec=importlib.util.spec_from_file_location(name,path)
 module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 return module
def fixture(base,source):
 root=base/"repo";root.mkdir();(root/"src").mkdir()
 (root/"src"/"repair.py").write_text(source)
 (root/"README.md").write_text("R7D synthetic protected Git fixture; no real user source.\n")
 git(root,"init","--initial-branch=main")
 git(root,"config","user.name","Synthetic Fixture")
 git(root,"config","user.email","synthetic@example.invalid")
 git(root,"config","commit.gpgsign","false")
 git(root,"add",".");git(root,"commit","-m","original R7 synthetic fixture")
 return root,git(root,"rev-parse","HEAD"),git(root,"rev-parse","HEAD^{tree}")
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--archive",required=True,type=Path)
 ap.add_argument("--normalizer",required=True,type=Path)
 ap.add_argument("--git-donor",required=True,type=Path)
 ap.add_argument("--out",required=True,type=Path)
 a=ap.parse_args();a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=True)
 compressed=a.archive.read_bytes()
 if sha(compressed)!=FROZEN_ZIP_SHA:raise RuntimeError("original native evidence archive drift")
 with tarfile.open(a.archive,mode="r:gz") as t:
  members=t.getmembers()
  if {m.name for m in members}!={"observations.json","independent-verdict.json"} or any(not m.isfile() or m.size>250000 for m in members):
   raise RuntimeError("unexpected frozen evidence member")
  native=json.load(t.extractfile("observations.json"))
  old=json.load(t.extractfile("independent-verdict.json"))
 if old.get("evidence_complete") is not False or old.get("strict_accepted")!=2 or old.get("normalized_accepted")!=2:
  raise RuntimeError("frozen original historical failure/acceptance changed")
 if native.get("attempted_real_model_calls")!=4 or native.get("model",{}).get("name")!="qwen3:1.7b":
  raise RuntimeError("native original model call provenance drift")
 colon=load(a.normalizer,"r7d_colon")
 donor=load(a.git_donor,"r7d_git_donor",GIT_BLOB)
 rows=[]
 for case in native["cells"]:
  key=case["case_id"];task=case["task"]
  if task not in ("median_three","positive_triples"):
   raise RuntimeError("unapproved original model case")
  source=colon.ORIGINAL if task=="positive_triples" else MEDIAN
  if sha(source.encode())!=case["source_sha256"]:
   raise RuntimeError("original source hash mismatch")
  stdout=case["stdout"]
  result=colon.propose(task,source,stdout)
  with tempfile.TemporaryDirectory(prefix="r7d-git-") as directory:
   root,commit,tree=fixture(Path(directory),source)
   verified=donor.read_checkout(root,commit,tree)
   if verified.get("verdict")!="MATCH":raise RuntimeError("Git preflight HOLD")
   target=root/"src"/"repair.py"
   if result["status"]=="CANDIDATE":target.write_text(result["source"])
   final=target.read_text()
   scope=git(root,"status","--porcelain=v1","--untracked-files=all")
   rows.append({"case":key,"task":task,"rep":case["rep"],"original_stdout":stdout,
     "original_stdout_sha256":sha(stdout.encode()),"original_r7_strict_accepted":task=="median_three",
     "original_r7_normalized_accepted":task=="median_three",
     "original_heldout_source_sha256":sha(source.encode()),"syntax_adaptation_status":result["status"],
     "syntax_adaptation_reason":result["reason"],"candidate_line":result.get("candidate_line"),
     "original_git_commit":commit,"original_git_tree":tree,"preflight_verdict":verified["verdict"],
     "actual_git_status":scope,"resulting_source":final,"resulting_source_sha256":sha(final.encode()),
     "output_source_reference":"same frozen public Qwen3/Pi result; no new model call"})
 report={"schema":"r7d-seen-data-punctuation-replay/v1",
   "frozen_model_run":47652762722,"original_source_commit":"f0a7577e74172ae7fda943791f470946a7e33dce",
   "frozen_archive_sha256":FROZEN_ZIP_SHA,"frozen_model_calls":4,"new_model_calls":0,
   "original_strict_accepted":2,"original_normalized_accepted":2,
   "normalizer_source_sha256":sha(a.normalizer.read_bytes()),"git_donor_blob":GIT_BLOB,
   "rows":rows}
 (a.out/"retrospective.json").write_text(json.dumps(report,indent=2)+"\n")
 print("R7D_OFFLINE_REPLAY="+json.dumps({"rows":len(rows),"new_model_calls":0,
  "candidate_effects":sum(r["syntax_adaptation_status"]=="CANDIDATE" for r in rows),
  "holds":sum(r["syntax_adaptation_status"]=="HOLD" for r in rows),
  "cases":[{"case":r["case"],"status":r["syntax_adaptation_status"],
     "reason":r["syntax_adaptation_reason"]} for r in rows]},sort_keys=True))
if __name__=="__main__":main()
