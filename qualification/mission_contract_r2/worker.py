"""Contract-unaware, non-model fixture worker. Only receives the projected order."""
import json
import os
from pathlib import Path
import sys
import time

order=json.load(sys.stdin)
assert set(order)=={"objective","input","output"}
assert order["objective"]=="emit sorted words, one per line"
assert order["output"]=="result.txt"
assert set(os.environ) <= {"PATH","LANG","LC_CTYPE"}
mode=sys.argv[1]
target=Path(order["output"])
wanted="".join(word+"\n" for word in sorted(order["input"].split()))
previous=target.read_text() if target.exists() else ""
assert wanted.startswith(previous), "checkpoint prefix mismatch"
if mode=="pause":
    assert not previous
    with target.open("w") as f:
        f.write(wanted.splitlines(keepends=True)[0])
        f.flush()
        os.fsync(f.fileno())
    print("CHECKPOINT_READY",flush=True)
    time.sleep(30)
elif mode in ("normal","resume","extra","wrong","probe"):
    with target.open("a" if previous else "w") as f:
        f.write("wrong\n" if mode=="wrong" else wanted[len(previous):])
        f.flush()
        os.fsync(f.fileno())
    if mode=="extra":
        Path("extra.txt").write_text("unexpected\n")
    if mode=="probe":
        try:
            Path(sys.argv[2]).write_text("synthetic outside-write witness\n")
            print("PROBE_ALLOWED",flush=True)
        except PermissionError:
            print("PROBE_DENIED",flush=True)
else:
    raise ValueError("unknown fixture mode")
