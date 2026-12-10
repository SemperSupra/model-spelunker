#!/usr/bin/env python3
"""Offline R6B: replay frozen model outputs through a strict deterministic adapter."""
import argparse,hashlib,importlib.util,json,os,subprocess,tarfile,tempfile
from pathlib import Path
SOURCE={
 "positive_sum":"def sum_positive(values):\n    total = 0\n    for value in values:\n        if value > 0:\n            total -= value\n    return total\n",
 "even_count":"def count_even(values):\n    count = 0\n    for value in values:\n        if value % 2 == 1:\n            count += 1\n    return count\n"}
OLD={"positive_sum":"            total -= value","even_count":"        if value % 2 == 1:"}
EXPECT_ARCHIVE_SHA="04143f99cb1f10140f66923890c0a97ef20ff90894196a99c5032af968a4110d"
def sha(raw):return hashlib.sha256(raw).hexdigest()
def git(repo,*args):
 env={k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
 env.update(GIT_OPTIONAL_LOCKS="0",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT="0")
 p=subprocess.run(["git","-C",str(repo),*args],env=env,capture_output=True,check=True,timeout=10)
 return p.stdout.decode().strip()
def main():
 ap=argparse.ArgumentParser()
 ap.add_argument("--archive",required=True,type=Path)
 ap.add_argument("--normalizer",required=True,type=Path)
 ap.add_argument("--out",required=True,type=Path)
 a=ap.parse_args();a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=True)
 raw=a.archive.read_bytes()
 if sha(raw)!=EXPECT_ARCHIVE_SHA:raise RuntimeError("original model archive digest drift")
 with tarfile.open(a.archive,mode="r:gz") as t:
  members=t.getmembers();names={m.name for m in members}
  if names!={"observations.json","independent-verdict.json","llama-server.log"}:
   raise RuntimeError("original archive member list mismatch")
  if any(not m.isfile() or m.size>250000 for m in members):
   raise RuntimeError("original archive contains unexpected file")
  observations=json.load(t.extractfile("observations.json"))
  old_verdict=json.load(t.extractfile("independent-verdict.json"))
 if old_verdict.get("accepted")!=0 or old_verdict.get("attempted_real_model_calls")!=4:
  raise RuntimeError("original 0/4 negative outcome not retained")
 if observations.get("source_sha256")!="4ddd1fb6ba99f904bc1a6cb3929e7fa4611689d7ad885bc86bd035d4d3894e57":
  raise RuntimeError("original model actor source changed")
 spec=importlib.util.spec_from_file_location("strict_normalizer",a.normalizer)
 mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
 rows=[];names=set()
 for cell in observations["cells"]:
  key=cell["case_id"];task=cell["task"]
  if key in names or task not in SOURCE:
   raise RuntimeError("duplicate or unknown original cell")
  names.add(key)
  original=SOURCE[task]
  if cell["task_source_sha256"]!=sha(original.encode()):
   raise RuntimeError("original task source drift")
  response=cell["model_response"]
  normalized=mod.normalize(task,original,OLD[task],response)
  with tempfile.TemporaryDirectory(prefix="r6b-retro-") as temp:
   root=Path(temp)/"repo";root.mkdir();(root/"src").mkdir()
   target=root/"src"/"ledger.py";target.write_text(original)
   (root/"README.md").write_text("Independent public retrospective fixture\n")
   git(root,"init","--initial-branch=main")
   git(root,"config","user.name","Synthetic Fixture")
   git(root,"config","user.email","synthetic@example.invalid")
   git(root,"config","commit.gpgsign","false")
   git(root,"add",".");git(root,"commit","-m","original source")
   before=git(root,"status","--porcelain=v1")
   if before:raise RuntimeError("fixture not clean")
   commit=git(root,"rev-parse","HEAD")
   tree=git(root,"rev-parse","HEAD^{tree}")
   if normalized["status"]=="CANDIDATE":
    target.write_text(normalized["changed_source"])
   final=target.read_text()
   changed=git(root,"status","--porcelain=v1","--untracked-files=all")
   rows.append({"case_id":key,"task":task,"treatment":cell["treatment"],
    "original_model_output_sha256":sha(response.encode()),
    "original_model_output":response,
    "original_R6_accepted":False,
    "original_source_sha256":sha(original.encode()),
    "normalizer_status":normalized["status"],"normalizer_reason":normalized["reason"],
    "normalizer_mode":normalized.get("mode"),"candidate_line":normalized.get("candidate_line"),
    "normalized_source_sha256":normalized.get("changed_sha256"),
    "real_git_commit":commit,"real_git_tree":tree,"real_git_before_clean":not bool(before),
    "real_git_status":changed,"final_source":final,"final_source_sha256":sha(final.encode())})
 report={"schema":"r6b-offline-retrospective/v1",
   "source_run":47627766789,
   "source_archive_sha256":EXPECT_ARCHIVE_SHA,
   "source_model_calls":4,
   "source_original_accepted":0,
   "normalizer_source_sha256":sha(a.normalizer.read_bytes()),
   "rows":rows}
 (a.out/"retrospective.json").write_text(json.dumps(report,indent=2)+"\n")
 print("R6B_RETROSPECTIVE="+json.dumps({
  "source_original_accepted":0,"model_calls_new":0,
  "candidate_normalized":sum(x["normalizer_status"]=="CANDIDATE" for x in rows),
  "holds":sum(x["normalizer_status"]=="HOLD" for x in rows),
  "rows":[{"case_id":x["case_id"],"status":x["normalizer_status"],
           "reason":x["normalizer_reason"],"mode":x["normalizer_mode"]} for x in rows]}))
if __name__=="__main__":main()
