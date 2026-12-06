#!/usr/bin/env python3
"""Authored deterministic candidate for mechanics tests, never a model proxy."""

import argparse
import json
from pathlib import Path
import sys
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("mode", choices=["correct", "wrong", "grounded-repair", "bad-repair", "nonzero", "engine-error", "timeout"])
parser.add_argument("--entered", type=Path, help="Controlled test-only launch witness")
args = parser.parse_args()
if args.entered:
    args.entered.write_text("ENTERED\n", encoding="utf-8")
instruction = sys.stdin.read()
target = Path("value.txt")
if args.mode == "timeout":
    time.sleep(20)
elif args.mode == "grounded-repair":
    # This uniquely distinguishes actual prior-state repair from a fresh retry.
    if target.read_text(encoding="utf-8") != "REPAIRABLE\n":
        raise SystemExit(13)
    original, separator, feedback_text = instruction.partition("\n\nDevelopment-check feedback:\n")
    if not separator or original != "Replace the entire contents of value.txt with READY followed by a newline.":
        raise SystemExit(14)
    try:
        feedback = json.loads(feedback_text)
    except ValueError:
        raise SystemExit(15)
    if feedback.get("verifier_exit_code") != 1 or feedback.get("failure_class") != "false-completion" or "false-completion" not in feedback.get("failure_signals", []):
        raise SystemExit(16)
    target.write_text("READY\n", encoding="utf-8")
elif args.mode == "wrong":
    target.write_text("REPAIRABLE\n", encoding="utf-8")
elif args.mode == "bad-repair":
    target.write_text("WRONG\n", encoding="utf-8")
else:
    target.write_text("READY\n", encoding="utf-8")
print('MODEL_SPELUNKER_USAGE={"input":11,"output":3,"cache_read":0,"cache_write":0}')
print("MODEL_SPELUNKER_TOOL_CALLS=1")
print('MODEL_SPELUNKER_PROVIDER_OBSERVATIONS=[{"requested_model":"synthetic-control","resolved_model":"synthetic-control","prompt_tokens":11,"completion_tokens":3}]')
if args.mode == "engine-error":
    print('OPENWORKER_EVENT={"type":"EventType.ERROR","error_type":"SyntheticEngineError"}')
if args.mode == "nonzero":
    raise SystemExit(7)
