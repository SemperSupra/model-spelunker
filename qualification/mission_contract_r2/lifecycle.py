"""Native process treatment. Synthetic grants/observations; no real service effects."""
import hashlib
import json
import os
from pathlib import Path
import select
import stat
import subprocess
import sys
import tempfile
from guard import prepare_checked, evaluate_checked, fixtures, digest

HERE=Path(__file__).resolve().parent
EXPECTED_BYTES=b"apple\npear\n" # fixed external oracle, not worker output generation
ORDER_KEYS={"objective","input","output"}

def snapshot(root):
    """Controller reads candidate only after exact fixture process has stopped.
    Bounded flat text-only tree. Not a general hostile concurrent filesystem snapshot."""
    out={}
    children=sorted(root.iterdir())
    if len(children)>8:
        raise ValueError("file count")
    for p in children:
        fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
        try:
            before=os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or before.st_size>8192 or before.st_nlink!=1:
                raise ValueError("unsafe candidate file")
            with os.fdopen(os.dup(fd),"rb") as f:
                data=f.read(8193)
            after=os.fstat(fd)
            if len(data)>8192 or (before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns):
                raise ValueError("candidate changed")
            out[p.name]=data.decode("utf-8")
        finally:
            os.close(fd)
    return out

def launch(root,order,mode,probe=None,confined=True):
    assert set(order)==ORDER_KEYS
    argv=[sys.executable,"-I","-B"]
    if confined:
        argv += [str(HERE/"launcher.py"),str(root)]
    argv += [str(HERE/"worker.py"),mode]
    if probe is not None:
        argv.append(str(probe))
    p=subprocess.Popen(argv,cwd=root,env={"PATH":os.defpath,"LANG":"C.UTF-8"},
                       stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                       close_fds=True,text=True)
    ready=False
    try:
        p.stdin.write(json.dumps(order))
        p.stdin.close()
        p.stdin=None
        if mode=="pause":
            if select.select([p.stdout],[],[],5)[0]:
                ready=p.stdout.readline().strip()=="CHECKPOINT_READY"
            if not ready:
                raise RuntimeError("checkpoint signal missing")
            p.kill()
        out,err=p.communicate(timeout=5)
        if mode!="pause" and p.returncode!=0:
            raise RuntimeError("fixture failed: "+err[-1024:])
        if mode=="pause" and p.returncode!=-9:
            raise RuntimeError("owned process not observed killed")
        return {"rc":p.returncode,"ready":ready,"probe":out.strip()}
    finally:
        if p.poll() is None:
            p.kill()
            p.communicate(timeout=5)

def checkpoint_store(root,data):
    p=root/"partial.txt"
    with p.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return hashlib.sha256(data).hexdigest()

def hydrate(root,checkpoint,sha):
    data=checkpoint.read_bytes()
    if hashlib.sha256(data).hexdigest()!=sha or not EXPECTED_BYTES.startswith(data):
        return False
    (root/"result.txt").write_bytes(data)
    return True

def assess(e,r,c,proc,violation=False):
    rec=r|{"provider_complete":proc["rc"]==0,"snapshot":digest(c),"violations":violation}
    return evaluate_checked(e,rec,c)

def literal_oracle(candidate):
    # No call to prepare/evaluate/digest; independently specified fixture bytes.
    return candidate=={"result.txt":EXPECTED_BYTES.decode("utf-8")}

def main():
    s,o,e,r,_=fixtures()
    rows=[]
    def add(name,want,actual):
        rows.append({"case":name,"expected":want,"actual":actual})
    try:
        with tempfile.TemporaryDirectory(prefix="mission-fixture-") as tmp:
            top=Path(tmp)
            def cell(name):
                p=top/name
                p.mkdir()
                return p
            order=prepare_checked(s,o)["order"]
            add("actor_order_fields",True,set(order)==ORDER_KEYS)
            normal=cell("normal")
            proc=launch(normal,order,"normal")
            candidate=snapshot(normal)
            add("normal_process_exit",0,proc["rc"])
            add("normal_literal_oracle",True,literal_oracle(candidate))
            add("normal_evaluation","PASS",assess(e,r,candidate,proc))

            wrong=cell("wrong")
            proc=launch(wrong,order,"wrong")
            candidate=snapshot(wrong)
            add("wrong_literal_oracle",False,literal_oracle(candidate))
            add("wrong_candidate","FAIL",assess(e,r,candidate,proc))
            extra=cell("extra")
            proc=launch(extra,order,"extra")
            candidate=snapshot(extra)
            add("unexpected_file_detected",True,"extra.txt" in candidate)
            add("extra_candidate","FAIL",assess(e,r,candidate,proc))

            # A deliberately harmless sibling file within this test-owned temp root.
            # Unconfined control demonstrates that cwd alone is not write isolation.
            sentinel=top/"outside.txt"
            proc=launch(cell("unconfined"),order,"probe",sentinel,confined=False)
            add("cwd_only_probe","PROBE_ALLOWED",proc["probe"])
            add("cwd_only_escape",True,sentinel.exists())
            sentinel.unlink()
            bounded=cell("bounded")
            proc=launch(bounded,order,"probe",sentinel)
            add("kernel_write_probe","PROBE_DENIED",proc["probe"])
            add("outside_file_absent",True,not sentinel.exists())
            add("denied_attempt_not_accepted","FAIL",assess(e,r,snapshot(bounded),proc,violation=True))

            unsafe=cell("unsafe")
            (unsafe/"result.txt").symlink_to(top/"nonexistent")
            try:
                snapshot(unsafe)
                rejected=False
            except (OSError,ValueError):
                rejected=True
            add("symlink_snapshot_rejected",True,rejected)

            interrupted=cell("interrupted")
            proc=launch(interrupted,order,"pause")
            add("checkpoint_signal",True,proc["ready"])
            add("old_process_killed",-9,proc["rc"])
            partial=snapshot(interrupted)
            add("partial_exact",{"result.txt":"apple\n"},partial)
            add("interrupted_not_accepted","UNKNOWN",assess(e,r,partial,proc))
            custody=cell("custody")
            sha=checkpoint_store(custody,partial["result.txt"].encode())
            add("checkpoint_readback",True,hashlib.sha256((custody/"partial.txt").read_bytes()).hexdigest()==sha)
            s2=s|{"epoch":2,"grant":"fixture-grant-2"}
            o2=o|{"epoch":2,"grant":"fixture-grant-2"}
            e2=e|{"epoch":2,"grant":"fixture-grant-2","attempt":"attempt-2","contract":digest(s2)}
            r2=r|{k:e2[k] for k in ("epoch","grant","attempt","contract")}
            add("stale_grant_denied","DENIED",prepare_checked(s2,o)["state"])
            add("uncertain_effect_hold","UNKNOWN",prepare_checked(s2,o2|{"pending_effect":True})["state"])
            add("new_admission","READY",prepare_checked(s2,o2)["state"])
            order2=prepare_checked(s2,o2)["order"]
            add("intent_projection_preserved",True,order==order2)
            fresh=cell("fresh")
            add("wrong_checkpoint_hash_denied",False,hydrate(fresh,custody/"partial.txt","0"*64))
            add("fresh_checkpoint_hydration",True,hydrate(fresh,custody/"partial.txt",sha))
            proc2=launch(fresh,order2,"resume")
            completed=snapshot(fresh)
            add("fresh_process_exit",0,proc2["rc"])
            add("reincarnation_literal_oracle",True,literal_oracle(completed))
            add("fresh_evaluation","PASS",assess(e2,r2,completed,proc2))
            add("old_receipt_rejected","FAIL",evaluate_checked(e2,r|{"snapshot":digest(completed)},completed))
            add("old_partial_unchanged",partial,snapshot(interrupted))
    except (OSError,ValueError,RuntimeError,AssertionError,subprocess.TimeoutExpired) as exc:
        # A missing kernel feature or failed process is not a pass.
        add("native_execution_available",True,False)
        print("Native lane error: "+str(exc),file=sys.stderr)
    return rows

if __name__=="__main__":
    rows=main()
    good=all(x["actual"]==x["expected"] for x in rows)
    print(json.dumps({"lane":"lifecycle","rows":rows,"all_match":good},sort_keys=True))
    sys.exit(0 if good else 1)
