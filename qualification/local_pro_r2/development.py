#!/usr/bin/env python3
"""Public development checks, intentionally weaker than post-freeze acceptance."""
import ast,json,sys
from pathlib import Path
root=Path(sys.argv[1])
task=sys.argv[2]
try:
    if task=="text-repair-v0":
        good=(root/"value.txt").read_bytes()==b"READY\n"
    elif task=="boundary-bugfix-v0":
        file=root/"src/retry.py"
        tree=ast.parse(file.read_text(encoding="utf-8"))
        funcs=[x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=="backoff_seconds"]
        good=len(funcs)==1 and len(funcs[0].args.args)==3
        if good:
            scope={}
            exec(compile(tree,str(file),"exec"),scope)
            fn=scope["backoff_seconds"]
            good=type(fn(1)) is int and fn(1)==1 and fn(2)==2
            try: fn(0)
            except ValueError: pass
            else: good=False
    elif task=="repository-reconciliation-v0":
        doc=json.loads((root/"reconciliation.json").read_text(encoding="utf-8"))
        good=isinstance(doc,dict) and set(doc)=={"current_entrypoint","items","safe_next_action"} and isinstance(doc["items"],dict) and len(doc["items"])==4
    else: raise ValueError("unapproved task")
except Exception:
    good=False
raise SystemExit(0 if good else 1)
