#!/usr/bin/env python3
"""Materialize eight planned whole-actor/task interview bindings without inference."""
import argparse,json,subprocess
from pathlib import Path
from actor_qualification import TASK_FILES,interview_plan
ROOT=Path(__file__).resolve().parents[2]
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    taskdirs={}
    for task in TASK_FILES:
        directory=ROOT/"qualification/tasks"/task
        # Public fixture integrity: input tree and task source must belong to
        # the same exact checked-out Git head, not a local uncommitted rewrite.
        files=sorted(p for p in directory.rglob("*") if p.is_file())
        for path in files:
            rel=path.relative_to(ROOT).as_posix()
            blob=subprocess.check_output(["git","-C",str(ROOT),"cat-file","blob","HEAD:"+rel])
            if blob!=path.read_bytes():raise ValueError("unreviewed task bytes "+rel)
        taskdirs[task]=directory
    plan=interview_plan(taskdirs)
    assert len(plan["actors"])==8 and plan["configured_templates"]==4
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(plan,sort_keys=True,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps({"scope":"PLANNED_ACTOR_TASK_BINDINGS_NO_INFERENCE",
         "templates":plan["configured_templates"],"task_bound_actors":plan["task_bound_actors"],
         "tasks":sorted(taskdirs),"states":sorted({r["qualification_state"] for r in plan["actors"]})},sort_keys=True))
    return 0
if __name__=="__main__":raise SystemExit(main())
