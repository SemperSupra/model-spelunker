#!/usr/bin/env python3
"""Real Python candidate processes through canonical task+independent verifier.

Zero model/provider requests. The candidate is an intentionally known-output
fixture and never constitutes actor/model qualification.
"""
from __future__ import annotations

import argparse,json,os,shutil,subprocess,sys,tempfile
from pathlib import Path

REPO=Path(__file__).resolve().parents[2]
TASK="boundary-bugfix-v0"
GOOD=(
    'def backoff_seconds(attempt: int, base: int = 2, cap: int = 30) -> int:\n'
    '    if attempt <= 0:\n'
    '        raise ValueError("attempt must be positive")\n'
    '    return min(cap, base ** (attempt - 1))\n'
)
BODY=(
    "from pathlib import Path\n"
    "import sys\n"
    "mode=sys.argv[1]\n"
    "instruction=sys.stdin.read()\n"
    "assert 'backoff_seconds' in instruction\n"
    "if mode in ('good','outscope','legacy','validator'):\n"
    "    Path('src/retry.py').write_text("+repr(GOOD)+",encoding='utf-8')\n"
    "if mode in ('outscope','legacy'):\n"
    "    Path('docs/RETRY.md').write_text('UNAUTHORIZED EDIT\\n',encoding='utf-8')\n"
    "if mode=='symlink':\n"
    "    Path('src/retry.py').unlink()\n"
    "    Path('src/retry.py').symlink_to('/tmp/outside-r4e-nonexistent.py')\n"
)

def one_case(repository:Path,root:Path,head:str,mode:str,strict:bool)->dict:
    area=root/mode;area.mkdir()
    original_task=repository/"qualification/tasks"/TASK
    taskdir=original_task
    if mode=="validator":
        taskdir=area/"altered-verifier-task"
        shutil.copytree(original_task,taskdir)
        file=taskdir/"verify.py"
        content=file.read_text(encoding="utf-8")
        marker='if __name__ == "__main__":'
        assert content.count(marker)==1
        write=(
            'if len(sys.argv)==2 and sys.argv[1]!="--self-test":\n'
            '    (Path(sys.argv[1])/"docs/RETRY.md").write_text("VERIFIER SIDE EFFECT\\n")\n\n'
        )
        file.write_text(content.replace(marker,write+marker),encoding="utf-8")
    child=area/"fixture_process.py"
    child.write_text(BODY,encoding="utf-8")
    candidate={
        "harness":{"name":"deterministic-fixture","version":"non-model-r4e"},
        "model":{"provider":"none","id":"known-output-NO-LLM","treatment_kind":"model"},
        "toolset":[],
        "configuration":{"scenario":mode,"external_model_calls":0,"is_model_actor":False},
    }
    candidate_path=area/"candidate.json"
    candidate_path.write_text(json.dumps(candidate,sort_keys=True)+"\n")
    receipt=area/"receipt.json";diagnostics=area/"diagnostics.json"
    cmd=[sys.executable,str(repository/"qualification/run_task.py"),
        "--task-commit",head,"--substrate-profile-id","gha-public-no-provider-control",
        "--substrate-profile-commit",head,
        "--diagnostics",str(diagnostics),
        "--candidate-env-mode","minimal"]
    if strict:cmd.append("--strict-write-scope")
    cmd.extend([str(taskdir),str(candidate_path),str(receipt),"--",sys.executable,str(child),mode])
    env=dict(os.environ);env.pop("PYTHONDONTWRITEBYTECODE",None)
    result=subprocess.run(cmd,cwd=repository,env=env,text=True,capture_output=True,check=False,timeout=45)
    if not receipt.is_file() or not diagnostics.is_file():
        raise AssertionError("MISSING_CANONICAL_RECEIPT scenario="+mode+" exit="+str(result.returncode))
    r=json.loads(receipt.read_text(encoding="utf-8"))
    d=json.loads(diagnostics.read_text(encoding="utf-8"))
    obs=r["observation"]
    expected={
        "good":(0,True,None,True,True,0,0),
        "noedit":(1,False,"false-completion",False,False,0,0),
        "outscope":(1,False,"candidate-scope-violation",True,True,1,0),
        "symlink":(1,False,"candidate-scope-violation",False,True,1,0),
        "validator":(1,False,"validator-error",True,True,0,1),
        "legacy":(0,True,None,True,True,0,0),
    }[mode]
    observed=(result.returncode,obs["success"],obs["failure_class"],
              obs["verifier_exit_code"]==0,obs["state_changed"],
              d["candidate_unauthorized_path_count"],d["verifier_modified_workspace_count"])
    if observed!=expected:
        raise AssertionError("CANONICAL_SOURCE_CONTRACT_DRIFT mode="+mode+" expected="+repr(expected)+" got="+repr(observed))
    expected_termination={"good":"semantic-success","noedit":"semantic-failure",
        "outscope":"execution-error","symlink":"execution-error",
        "validator":"validator-invalid","legacy":"semantic-success"}[mode]
    if obs.get("termination_class")!=expected_termination:
        raise AssertionError("TERMINATION_CLASS_DRIFT "+mode+" got "+str(obs.get("termination_class")))
    if r["candidate"]["model"]["id"]!="known-output-NO-LLM":
        raise AssertionError("A synthetic subprocess cannot become a qualified model actor")
    return {"scenario":mode,"strict":strict,"runner_exit":result.returncode,
            "task_verifier_passed":obs["verifier_exit_code"]==0,
            "candidate_success_admitted":obs["success"],
            "failure_class":obs["failure_class"],
            "candidate_state_changed":obs["state_changed"],
            "out_of_scope_mutations":d["candidate_unauthorized_path_count"],
            "verifier_mutations":d["verifier_modified_workspace_count"],
            "provider_calls":0,"model_calls":0}

def main()->int:
    ap=argparse.ArgumentParser()
    ap.add_argument("--out",type=Path,required=True)
    args=ap.parse_args()
    head=subprocess.check_output(["git","-C",str(REPO),"rev-parse","HEAD"],text=True).strip()
    with tempfile.TemporaryDirectory(prefix="r4e-task-") as tmp:
        rows=[one_case(REPO,Path(tmp),head,name,name!="legacy")
              for name in ("good","noedit","outscope","symlink","validator","legacy")]
    doc={"schema":"r4e-canonical-preverifier-scope-native-v1",
         "source_head":head,"scope":"PUBLIC_PYTHON_PROCESS_WITHOUT_LLM_NOT_ACTOR_QUALIFICATION",
         "model_calls":0,"provider_requests":0,"cases":rows,
         "summary":{"strict_correct_pass":True,
                    "noedit_state_changed":False,
                    "outscope_correct_verifier_but_rejected":True,
                    "symlink_target_dereference_refused":True,
                    "verifier_side_effect_classified_separately":True,
                    "legacy_non_strict_preserved":True}}
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(doc,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({"disposition":"NATIVE_TASK_SCOPE_PREVERIFIER_PASS",
        "cases":len(rows),"task_verifier_pass":sum(x["task_verifier_passed"] for x in rows),
        "full_scope_accepted":sum(x["candidate_success_admitted"] and x["strict"] for x in rows),
        "model_calls":0},sort_keys=True))
    return 0
if __name__=="__main__":raise SystemExit(main())
