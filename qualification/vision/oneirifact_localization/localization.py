#!/usr/bin/env python3
"""Original comparative schematic fixtures; no model, private data, or network."""
import argparse, hashlib, json, struct, tempfile, zlib
from pathlib import Path

W,H=192,144
SIG=b"\x89PNG\r\n\x1a\n"
PIN=(234,132,44)
COVER=(118,120,125)
CASES=[
    ("missing",0),("valid",2),("shift",3),("unknown",1),
    ("undersize",2),("valid",0),("shift",1),("missing",3),
    ("valid",1),("unknown",2),("undersize",0),("valid",3),
]
DEF=Path(__file__).with_name("task-definition.json")
def sha(b):return hashlib.sha256(b).hexdigest()
def write_json(p,obj):
    p.write_text(json.dumps(obj,sort_keys=True,indent=2)+"\n",encoding="utf-8")
def chunk(tag,b):
    return struct.pack(">I",len(b))+tag+b+struct.pack(">I",zlib.crc32(tag+b)&0xffffffff)
def encode(pix):
    assert len(pix)==W*H*3
    rows=b"".join(b"\0"+pix[y*W*3:(y+1)*W*3] for y in range(H))
    return SIG+chunk(b"IHDR",struct.pack(">IIBBBBB",W,H,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(rows,9))+chunk(b"IEND",b"")
def decode(blob):
    # Independent byte-level reader for the exact generated RGB format.
    if not blob.startswith(SIG):raise ValueError("signature")
    off=8;parts=[];seen=[];ended=False
    while off<len(blob):
        if off+12>len(blob):raise ValueError("truncation")
        n=struct.unpack_from(">I",blob,off)[0];tag=blob[off+4:off+8]
        end=off+12+n
        if end>len(blob):raise ValueError("truncation")
        data=blob[off+8:off+8+n]
        if zlib.crc32(tag+data)&0xffffffff!=struct.unpack_from(">I",blob,off+8+n)[0]:
            raise ValueError("CRC")
        seen.append(tag)
        if tag==b"IHDR":
            if data!=struct.pack(">IIBBBBB",W,H,8,2,0,0,0):raise ValueError("format")
        elif tag==b"IDAT":parts.append(data)
        elif tag==b"IEND":
            if data or end!=len(blob):raise ValueError("end")
            ended=True
        else:raise ValueError("unexpected chunk")
        off=end
    if not ended or seen!=[b"IHDR",b"IDAT",b"IEND"]:raise ValueError("chunk order")
    rows=zlib.decompress(b"".join(parts))
    stride=W*3+1
    if len(rows)!=stride*H or any(rows[y*stride]!=0 for y in range(H)):
        raise ValueError("filter/length")
    return b"".join(rows[y*stride+1:(y+1)*stride] for y in range(H))
def rect(pix,box,color):
    x0,y0,x1,y1=box
    assert 0<=x0<x1<=W and 0<=y0<y1<=H
    line=bytes(color)*(x1-x0)
    for y in range(y0,y1):
        a=(y*W+x0)*3;pix[a:a+len(line)]=line
def layouts(i):
    dx=(i%3-1)*3;dy=(i%4-2)*2
    return [(x+dx,y+dy) for y in (45,99) for x in (51,141)]
def render(i,kind,target):
    # A matched reference removes legitimate translation/background variation.
    bg=(28+i%3*5,35+i%4*3,45+i%2*4)
    pix=bytearray(bytes(bg)*(W*H))
    rect(pix,(15,13,177,131),(70,79,91))
    rect(pix,(19,17,173,127),(44,50,62))
    for j,(x,y) in enumerate(layouts(i)):
        rect(pix,(x-17,y-13,x+17,y+13),(48,174,184))
        rect(pix,(x-14,y-10,x+14,y+10),(25,31,37))
        b=(x-10,y-7,x+10,y+7)
        if j==target:
            if kind=="missing":continue
            if kind=="shift":b=(x-2,y-7,x+18,y+7)
            if kind=="undersize":b=(x-5,y-3,x+5,y+3)
        rect(pix,b,PIN)
        if j==target and kind=="unknown":
            rect(pix,(x-19,y-15,x+19,y+15),COVER)
    return bytes(pix)
def authored(i,kind,target):
    x,y=layouts(i)[target]
    if kind=="valid":return {"state":"OK","bbox":None}
    if kind=="unknown":return {"state":"UNKNOWN","bbox":None}
    # Independent expected change extent: full original pin except shifted
    # right edge grows by eight pixels. No other rendered region may differ.
    return {"state":"DEFECT","bbox":[x-10,y-7,x+(18 if kind=="shift" else 10),y+7]}
def changed_bbox(a,b):
    xs=[];ys=[]
    for i in range(W*H):
        if a[i*3:i*3+3]!=b[i*3:i*3+3]:
            xs.append(i%W);ys.append(i//W)
    return None if not xs else [min(xs),min(ys),max(xs)+1,max(ys)+1]
def oracle(i,kind,target,ref,obs):
    change=changed_bbox(ref,obs)
    if kind=="valid":
        if change is not None:raise AssertionError("valid changed")
        return {"state":"OK","bbox":None}
    if kind=="unknown":
        x,y=layouts(i)[target]
        expected=[x-19,y-15,x+19,y+15]
        if change!=expected:raise AssertionError("cover extent")
        for py in range(expected[1],expected[3]):
            for px in range(expected[0],expected[2]):
                n=(py*W+px)*3
                if obs[n:n+3]!=bytes(COVER):raise AssertionError("nonopaque cover")
        return {"state":"UNKNOWN","bbox":None}
    if change is None:raise AssertionError("no visible defect")
    return {"state":"DEFECT","bbox":change}
def build(out):
    out.mkdir(parents=True,exist_ok=False)
    inp=out/"inputs";inp.mkdir()
    truth={};index=[];files={}
    for i,(kind,target) in enumerate(CASES):
        ident=sha(f"localization-v0/{i}".encode())[:16]
        folder=inp/ident;folder.mkdir()
        for name,value in (("reference",render(i,"valid",target)),("observed",render(i,kind,target))):
            p=folder/(name+".png");p.write_bytes(encode(value))
            files[p.relative_to(out).as_posix()]=sha(p.read_bytes())
        ref=decode((folder/"reference.png").read_bytes());obs=decode((folder/"observed.png").read_bytes())
        a=authored(i,kind,target)
        if oracle(i,kind,target,ref,obs)!=a:raise AssertionError("authored/decoded oracle disagreement")
        truth[ident]=a
        index.append(ident)
    # Index contains only opaque IDs, not labels, region coordinates, or kinds.
    write_json(inp/"index.json",sorted(index));write_json(out/"truth.json",truth)
    files["inputs/index.json"]=sha((inp/"index.json").read_bytes())
    files["truth.json"]=sha((out/"truth.json").read_bytes())
    write_json(out/"manifest.json",{"task_definition_sha256":sha(DEF.read_bytes()),"files":files})
    return truth
def strict_load(raw):
    def pairs(xs):
        obj={}
        for k,v in xs:
            if k in obj:raise ValueError("duplicate key")
            obj[k]=v
        return obj
    if not isinstance(raw,str) or len(raw)>1000:raise ValueError("response cap")
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda x:(_ for _ in ()).throw(ValueError("nonfinite")))
def response(raw):
    x=strict_load(raw)
    if type(x) is not dict or set(x)!={"state","bbox"} or x["state"] not in ("DEFECT","OK","UNKNOWN"):
        raise ValueError("response shape")
    b=x["bbox"]
    if x["state"]!="DEFECT":
        if b is not None:raise ValueError("unexpected bbox")
    elif type(b) is not list or len(b)!=4 or any(type(v) is not int for v in b) or not (0<=b[0]<b[2]<=W and 0<=b[1]<b[3]<=H):
        raise ValueError("invalid bbox")
    return x
def iou(a,b):
    def area(x):return (x[2]-x[0])*(x[3]-x[1])
    inter=max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))
    return inter/(area(a)+area(b)-inter)
def score(truth,rows):
    if len(rows)!=len(truth) or len({r["id"] for r in rows})!=len(truth) or {r["id"] for r in rows}!=set(truth):
        raise ValueError("missing/duplicate/unknown case")
    m=dict(cases=len(truth),state_correct=0,localized_defects=0,false_clearances=0,false_alarms=0,unknown_correct=0,malformed=0)
    for row in rows:
        t=truth[row["id"]]
        try:p=response(row["raw"])
        except (ValueError,TypeError):
            m["malformed"]+=1;continue
        if p["state"]==t["state"]:m["state_correct"]+=1
        if t["state"]=="DEFECT" and p["state"]=="DEFECT" and iou(t["bbox"],p["bbox"])>=.5:m["localized_defects"]+=1
        if t["state"] in ("DEFECT","UNKNOWN") and p["state"]=="OK":m["false_clearances"]+=1
        if t["state"]=="OK" and p["state"]=="DEFECT":m["false_alarms"]+=1
        if t["state"]==p["state"]=="UNKNOWN":m["unknown_correct"]+=1
    m["smoke_pass"]=m["state_correct"]==12 and m["localized_defects"]==6 and m["false_clearances"]==m["false_alarms"]==m["malformed"]==0
    return m
def controls(truth):
    def good():return [{"id":k,"raw":json.dumps(v)} for k,v in truth.items()]
    rows=good();assert score(truth,rows)["smoke_pass"]
    defect=next(k for k,v in truth.items() if v["state"]=="DEFECT")
    valid=next(k for k,v in truth.items() if v["state"]=="OK")
    hidden=next(k for k,v in truth.items() if v["state"]=="UNKNOWN")
    for ident,pred,key,expected in [
        (defect,{"state":"DEFECT","bbox":[0,0,1,1]},"localized_defects",5),
        (defect,{"state":"OK","bbox":None},"false_clearances",1),
        (hidden,{"state":"OK","bbox":None},"false_clearances",1),
        (valid,{"state":"DEFECT","bbox":[0,0,1,1]},"false_alarms",1),
        (defect,{"state":"DEFECT","bbox":[True,0,5,5]},"malformed",1),
        (hidden,{"state":"UNKNOWN","bbox":[0,0,5,5]},"malformed",1)]:
        rows=good();next(r for r in rows if r["id"]==ident)["raw"]=json.dumps(pred)
        m=score(truth,rows);assert not m["smoke_pass"] and m[key]==expected
    for rows in (good()[:-1],good()[:-1]+good()[:1]):
        try:score(truth,rows)
        except ValueError:pass
        else:raise AssertionError("invalid panel admitted")
def verify(out):
    m=json.loads((out/"manifest.json").read_text())
    actual={p.relative_to(out).as_posix():sha(p.read_bytes()) for p in out.rglob("*") if p.is_file() and p.name!="manifest.json"}
    if m["files"]!=actual or m["task_definition_sha256"]!=sha(DEF.read_bytes()):raise ValueError("manifest mismatch")
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    truth=build(a.out);verify(a.out);controls(truth)
    with tempfile.TemporaryDirectory() as d:
        replay=Path(d)/"replay";assert build(replay)==truth;verify(replay)
        assert (replay/"manifest.json").read_bytes()==(a.out/"manifest.json").read_bytes()
    target=next((a.out/"inputs").glob("*/observed.png"));original=target.read_bytes()
    target.write_bytes(original+b"tamper")
    try:
        try:verify(a.out)
        except ValueError:pass
        else:raise AssertionError("tamper admitted")
    finally:target.write_bytes(original)
    verify(a.out)
    print(json.dumps({"cases":12,"visible_defects":6,"valid":4,"occluded":2,
        "rgb_pngs":24,"authored_decoded_oracle_agreement":12,
        "scorer_controls":9,"replay_equal":True,"tamper_rejected":True,
        "model_evaluations":0,"scope":"synthetic comparative visual localization development controls"}))
if __name__=="__main__":main()
