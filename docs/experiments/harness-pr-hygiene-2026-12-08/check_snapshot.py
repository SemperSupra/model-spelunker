#!/usr/bin/env python3
"""Independent static validation of live-read harness draft snapshot; no remote side effects."""
import hashlib,json,pathlib,re,sys
data=json.loads(pathlib.Path(sys.argv[1]).read_text())
assert data["schema"]=="model-spelunker-harness-draft-reconciliation/v1"
assert re.fullmatch(r"[a-f0-9]{40}",data["main_sha"])
rows=data["drafts"];ids=[r["number"] for r in rows]
assert len(rows)==len(set(ids))==8
assert all(r["draft"] is True and r["merged"] is False for r in rows)
assert all(re.fullmatch(r"[a-f0-9]{40}",r["sha"]) for r in rows)
assert all(r["paths"] and len(r["paths"])==len(set(r["paths"])) for r in rows)
assert all(r["base"] and not any(p.startswith("/") or ".." in p.split("/") for p in r["paths"]) for r in rows)
assert data["counts"]=={"selected_open_draft":8,"main_base":7,"nonmain_stacked":1,"exact_path_overlap_pairs":0}
pairs=[]
for i,a in enumerate(rows):
 for b in rows[i+1:]:
  both=sorted(set(a["paths"])&set(b["paths"]))
  if both:pairs.append({"prs":[a["number"],b["number"]],"files":both})
assert data["exact_path_overlap_pairs"]==pairs==[]
assert {r["number"] for r in rows}=={478,494,495,500,502,503,504,505}
assert next(x for x in rows if x["number"]==495)["base"]!="main"
assert "AD quota+credentials" in next(x for x in rows if x["number"]==478)["gate"]
print("HARN_HYGIENE_STATIC="+json.dumps({"rows":len(rows),"overlaps":len(pairs),
 "main":data["main_sha"],"sha256":hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest(),
 "scope":"remote GitHub snapshot only; no local-worktree or live CI assertion"},sort_keys=True))
