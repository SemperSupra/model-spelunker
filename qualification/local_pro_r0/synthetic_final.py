#!/usr/bin/env python3
"""Independent final byte check for the authored public synthetic task only."""

from pathlib import Path
import sys

target = Path(sys.argv[-1]) / "value.txt"
try:
    accepted = target.read_bytes() == b"READY\n"
except OSError:
    accepted = False
print("ACCEPT" if accepted else "REJECT")
raise SystemExit(0 if accepted else 1)
