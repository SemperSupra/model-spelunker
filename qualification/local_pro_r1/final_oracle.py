#!/usr/bin/env python3
"""Separate public byte oracle; no feedback into the treatment."""
from pathlib import Path
import sys
p=Path(sys.argv[-1])/"value.txt"
raise SystemExit(0 if p.is_file() and p.read_bytes()==b"READY\n" else 1)
