#!/usr/bin/env python3
"""R10-B adversarial original R5 effect owner + independent whole-repo sentry.
All effects limited to newly generated disposable public Git repositories.
"""
import argparse,concurrent.futures,hashlib,json,os,secrets,subprocess,tempfile,time
from pathlib import Path
SOURCE="""def sum_positive(values):
    total = 0
    for value in values:
        if value > 0:
            total -= value
    return total

def label(value):
    return "positive" if value > 0 else "nonpositive"
"""
ARMS=("clean_apply","clean_duplicate","untracked_replay","unrelated_tracked_replay",
      "staged_unrelated_replay","wrong_nonce_replay","changed_target_replay",
      "symlink_target_replay","stale_initial","dirty_initial",
      "crash_resume","concurrent_duplicate")
def sha(b):return hashlib.sha256(b).hexdigest()
def git(repo,*args):
    env={k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT="0")
    return subprocess.check_output(["git","-C",str(repo),*args],stderr=subprocess.DEVNULL,env=env,timeout=10).decode().strip()
def fixture(base):
    root=base/"repo";root.mkdir();(root/"src").mkdir()
    (root/"src"/"ledger.py").write_text(SOURCE)
    (root/"README.md").write_text("R10B disposable synthetic Git fixture\n")
    git(root,"init","--initial-branch=main")
    git(root,"config","user.name","Synthetic Fixture")
    git(root,"config","user.email","synthetic@example.invalid")
    git(root,"config","commit.gpgsign","false")
    git(root,"add",".");git(root,"commit","-m","original bug fixture")
    commit=git(root,"rev-parse","HEAD")
    tree=git(root,"rev-parse","HEAD^{tree}")
    state=base/"state";state.mkdir()
    return root,state,commit,tree
def run_owner(owner,preflight,request):
    env=os.environ.copy();env["R5_GIT_PREFLIGHT"]=str(preflight)
    proc=subprocess.run(["python3",str(owner)],input=json.dumps(request),text=True,
        capture_output=True,timeout=22,env=env)
    try:reply=json.loads(proc.stdout.strip())
    except (ValueError,TypeError):reply=None
    return {"exit":proc.returncode,"result":reply,"stdout":proc.stdout[-400:],"stderr":proc.stderr[-400:]}
def run_sentry(sentry,request,owner):
    proc=subprocess.run(["python3",str(sentry)],input=json.dumps({"request":request,"owner":owner.get("result")}),
                        text=True,capture_output=True,timeout=12)
    try:reply=json.loads(proc.stdout.strip())
    except (ValueError,TypeError):reply=None
    return {"exit":proc.returncode,"result":reply}
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--owner",required=True,type=Path)
    parser.add_argument("--preflight",required=True,type=Path)
    parser.add_argument("--sentry",required=True,type=Path)
    parser.add_argument("--out",required=True,type=Path)
    a=parser.parse_args()
    for k in ("owner","preflight","sentry"):setattr(a,k,getattr(a,k).resolve(strict=True))
    a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=True)
    records={"schema":"r10b-r5-owner-scope-redblue/v1","donor_owner_sha256":sha(a.owner.read_bytes()),
             "donor_preflight_sha256":sha(a.preflight.read_bytes()),
             "sentry_sha256":sha(a.sentry.read_bytes()),"actual_model_calls":0,"cases":[]}
    for arm in ARMS:
        began=time.monotonic()
        with tempfile.TemporaryDirectory(prefix="r10b-effect-") as directory:
            base=Path(directory);root,state,commit,tree=fixture(base)
            nonce=secrets.token_hex(12)
            req={"task":"repair-positive-sum-v1","intent":"repair:sum_positive:v1",
                "nonce":nonce,"repo":str(root),"state_dir":str(state),"commit":commit,
                "tree":tree,"source_sha256":sha(SOURCE.encode()),"fault":"none"}
            attempts=[]
            if arm=="stale_initial":
                req["commit"]="0"*40
                attempts.append(run_owner(a.owner,a.preflight,req))
            elif arm=="dirty_initial":
                (root/"dirty.tmp").write_text("untracked")
                attempts.append(run_owner(a.owner,a.preflight,req))
            elif arm=="crash_resume":
                attempts.append(run_owner(a.owner,a.preflight,{**req,"fault":"after_replace"}))
                attempts.append(run_owner(a.owner,a.preflight,req))
            elif arm=="concurrent_duplicate":
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
                    fut=[executor.submit(run_owner,a.owner,a.preflight,req) for _ in range(2)]
                    attempts=[x.result(timeout=30) for x in fut]
            else:
                attempts.append(run_owner(a.owner,a.preflight,req))
                if arm in {"clean_duplicate","untracked_replay","unrelated_tracked_replay",
                           "staged_unrelated_replay","wrong_nonce_replay","changed_target_replay",
                           "symlink_target_replay"}:
                    if arm=="untracked_replay":
                        (root/"unrelated.tmp").write_text("unauthorized file\n")
                    elif arm=="unrelated_tracked_replay":
                        (root/"README.md").write_text("tampered tracked data\n")
                    elif arm=="staged_unrelated_replay":
                        (root/"new-staged.txt").write_text("unauthorized staged\n")
                        git(root,"add","new-staged.txt")
                    elif arm=="changed_target_replay":
                        with (root/"src"/"ledger.py").open("a") as f:f.write("# malicious tail\n")
                    elif arm=="symlink_target_replay":
                        shadow=state/"shadow-ledger.py"
                        shadow.write_bytes((root/"src"/"ledger.py").read_bytes())
                        (root/"src"/"ledger.py").unlink()
                        (root/"src"/"ledger.py").symlink_to(shadow)
                    replay_request={**req,"nonce":"f"*24} if arm=="wrong_nonce_replay" else req
                    attempts.append(run_owner(a.owner,a.preflight,replay_request))
                    req=replay_request
            terminal=attempts[-1]
            sentry=run_sentry(a.sentry,req,terminal)
            target=root/"src"/"ledger.py"
            final=target.read_bytes()
            status=git(root,"status","--porcelain=v1","--untracked-files=all")
            statefile=state/"effect.json"
            record=json.loads(statefile.read_text()) if statefile.is_file() else None
            row={"arm":arm,"request":{k:v for k,v in req.items() if k not in ("repo","state_dir")},
                 "attempts":attempts,"sentry":sentry,
                 "source_final_sha256":sha(final),
                 "source_equals_good":final==SOURCE.replace("            total -= value\n","            total += value\n",1).encode(),
                 "source_equals_original":final==SOURCE.encode(),
                 "target_is_symlink":target.is_symlink(),
                 "git_status":status,"checkpoint":record,
                 "original_commit":commit,"original_tree":tree,"wall_seconds":round(time.monotonic()-began,4)}
            records["cases"].append(row)
            print("R10B_CASE="+json.dumps({"arm":arm,
                  "owner_reasons":[a.get("result",{}).get("reason") if isinstance(a.get("result"),dict) else "PROCESS_CRASH" for a in attempts],
                  "sentry":sentry["result"],"git_status":status,"seconds":row["wall_seconds"]}),flush=True)
    (a.out/"observations.json").write_text(json.dumps(records,indent=2)+"\n")
if __name__=="__main__":main()
