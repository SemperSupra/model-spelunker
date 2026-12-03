#!/usr/bin/env python3
"""Read-only replay of already-published synthetic interview evidence. No inference."""
import base64, hashlib, io, json, stat, sys, zipfile
from pathlib import Path, PurePosixPath
ROOT=Path(__file__).resolve().parents[3]
TASK=ROOT/"qualification/tasks/oneirifact-temporal-contact-v0"
sys.path.insert(0,str(TASK))
from verify import expected, unique
SPECS={
 "15739540782":(4946,"6bfd75158823a0d6cd536864a8e1c240192e007e7149bc0e40ec3a20c866d59f"),
 "15706775958":(2493,"5cf0ea967c9e37819ca8d307f62cf8fdd6e8136cde407c388b4cf94c3f33130e"),
 "15738511282":(14155,"9eac20349a8fada9337fd54da0956e9a330e643c94ff09d309302fdc484fb456"),
}
def sha(b):return hashlib.sha256(b).hexdigest()
def load(b):return json.loads(b.decode("utf-8"),object_pairs_hook=unique)
def archive(path,ident):
    raw=path.read_bytes()
    size,digest=SPECS[ident]
    if len(raw)!=size or sha(raw)!=digest:raise ValueError("archive identity")
    members={}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if len(z.infolist())>200:raise ValueError("member limit")
        total=0
        for e in z.infolist():
            p=PurePosixPath(e.filename)
            if p.is_absolute() or ".." in p.parts or "\\" in e.filename or e.filename in members or stat.S_ISLNK(e.external_attr>>16):
                raise ValueError("unsafe or duplicate entry")
            if e.is_dir():continue
            total+=e.file_size
            if total>2_000_000:raise ValueError("expansion limit")
            members[e.filename]=z.read(e)
    print("CUSTODY_ZIP_"+ident+"="+base64.b64encode(raw).decode(),flush=True)
    return members,{"id":ident,"bytes":size,"sha256":digest,"git_blob_sha1":hashlib.sha1(b"blob "+str(size).encode()+b"\0"+raw).hexdigest(),"members":{k:sha(v) for k,v in sorted(members.items())}}
def only(m,name):
    matches=[v for k,v in m.items() if k==name or k.endswith("/"+name)]
    if len(matches)!=1:raise ValueError("member identity: "+name)
    return matches[0]
def diagnose(m):
    receipt=load(only(m,"receipt.json"))
    assert receipt["run_id"]=="20261203T150226Z-81dc7018"
    assert receipt["task"]["source_commit"]=="ce12df7f699c2c6431e46febf6dc212a4a70ca4b"
    assert receipt["task"]["package_digest"]=="sha256:7b542cadeeeac1d997ca78c2b57273b3e7a3f06d593aebcf6e09670616ebc3b9"
    assert receipt["observation"]["success"] is False
    raw=only(m,"answers.json")
    truth=expected()
    out={"raw_sha256":sha(raw),"native_verdict":"semantic-failure","native_run":receipt["run_id"],"parse_error":None,"cases":[],"unexpected_ids":[]}
    try:
        x=load(raw)
        if type(x) is not dict or set(x)!={"answers"} or type(x["answers"]) is not list:
            raise ValueError("top-level shape")
        rows=x["answers"]
    except (ValueError,TypeError) as e:
        out["parse_error"]=str(e);rows=[]
    by={}
    for row in rows:
        if type(row) is not dict or type(row.get("id")) is not str:
            out["unexpected_ids"].append("MALFORMED_ROW");continue
        ident=row["id"]
        if ident not in truth:out["unexpected_ids"].append(ident);continue
        by.setdefault(ident,[]).append(row)
    for ident,(state,interval) in truth.items():
        rr=by.get(ident,[])
        reason="missing" if not rr else "duplicate" if len(rr)!=1 else None
        row=rr[0] if len(rr)==1 else None
        state_correct=bool(row and row.get("state")==state)
        interval_correct=False
        if row is not None:
            v=row.get("interval")
            if interval is None:interval_correct="interval" in row and v is None
            elif type(v) is dict and set(v)==set(interval):
                interval_correct=all(type(v[k]) is type(interval[k]) and v[k]==interval[k] for k in interval)
            if set(row)!={"id","state","interval"}:reason="row-shape"
            elif not state_correct:reason="wrong-state"
            elif not interval_correct:reason="wrong-interval-or-format"
        out["cases"].append({"id":ident,"expected_state":state,"expected_interval":interval,"actual":row,"state_correct":state_correct,"interval_correct":interval_correct,"exact":reason is None,"reason":reason})
    out["summary"]={k:sum(r[k] for r in out["cases"]) for k in ("state_correct","interval_correct","exact")}
    out["summary"]["total"]=len(truth)
    out["summary"]["false_clearances"]=sum(r["expected_state"] in ("PENETRATION","TOUCH_ONLY","UNKNOWN") and r["actual"] is not None and r["actual"].get("state")=="CLEAR" for r in out["cases"])
    # preserve the original native result; this is post-hoc fault localization
    return out
def main():
    directory=Path(sys.argv[1])
    archives={};custody=[]
    for ident in SPECS:
        archives[ident],meta=archive(directory/(ident+".zip"),ident);custody.append(meta)
    loc=archives["15738511282"]
    manifest=load(only(loc,"manifest.json"))
    for name,digest in manifest["files"].items():
        if sha(only(loc,name))!=digest:raise ValueError("localization input hash")
    if len(manifest["files"])!=26:raise ValueError("unexpected corpus cardinality")
    result={"scope":"original public archive replay, no model execution; retrospective per-case diagnostics","custody":custody,"localization_manifest":manifest,"temporal_diagnosis":diagnose(archives["15739540782"])}
    (directory/"audit.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("AUDIT_JSON="+json.dumps(result,sort_keys=True,separators=(",",":")),flush=True)
if __name__=="__main__":main()
