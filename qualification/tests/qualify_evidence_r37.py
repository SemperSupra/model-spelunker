"""R37 finite consumer/CLI discrimination; public authored controls, no inference.

Run against an exact frozen checkout and the candidate checkout. Repetitions
change control order and create fresh native runner receipts; they are not
independent task/model evidence. Existing historical receipts are never edited.
"""
from __future__ import annotations

import argparse
import copy
import errno
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

from jsonschema.validators import validator_for

ROOT = Path(__file__).resolve().parents[2]
FROZEN = "4763567bdadf5a192b73f195e5a5d66185300de0"
RUNNER_BLOB = "d31c6258ac4ffd8da6075f311a6bd7705d5f345a"
REDUCER_BLOB = "9c20f3a21a093e13e1e8b5c8fabc2948616938b3"


def blob(path):
    raw = Path(path).read_bytes()
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def load_reducer(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def controls():
    # Expected outcomes are authored from terminal evidence semantics, rather
    # than generated from the implementation under test.
    clean = {"success": True, "candidate_exit_code": 0, "verifier_exit_code": 0,
             "timed_out": False, "failure_class": None,
             "failure_signals": [], "engine_error_types": [],
             "termination_class": "semantic-success"}
    cases = [
        ("legacy-success", {"success": True}, "pass", False),
        ("canonical-success", clean, "pass", False),
        ("deterministic-no-model", {**clean, "workload": {"model_rounds": 0}}, "pass", False),
        ("nonterminal-diagnostic", {**clean, "failure_signals": ["invalid-tool"]}, "pass", False),
        ("engine-type", {**clean, "engine_error_types": ["R37_ERROR"]}, "incomplete", True),
        ("engine-marker", {**clean, "failure_signals": ["engine-error-event"]}, "incomplete", True),
        ("validator-marker", {**clean, "failure_signals": ["validator-error"]}, "incomplete", True),
        ("validator-class", {**clean, "failure_class": "validator-error"}, "incomplete", True),
        ("verifier-error-exit", {**clean, "verifier_exit_code": 2}, "incomplete", True),
        ("verifier-rejection", {**clean, "verifier_exit_code": 1}, "incomplete", True),
        ("candidate-error-exit", {**clean, "candidate_exit_code": 7}, "incomplete", True),
        ("execution-error", {**clean, "termination_class": "execution-error"}, "incomplete", True),
        ("candidate-failure-class", {**clean, "failure_class": "candidate-error"}, "incomplete", True),
        ("timeout-flag", {**clean, "timed_out": True}, "censored", True),
        ("timeout-marker", {**clean, "failure_signals": ["timeout"]}, "censored", True),
        ("timeout-class", {**clean, "termination_class": "timeout-censored"}, "censored", True),
        ("boolean-candidate-exit", {**clean, "candidate_exit_code": False}, "incomplete", True),
        ("boolean-verifier-exit", {**clean, "verifier_exit_code": False}, "incomplete", True),
        ("truthy-string-success", {**clean, "success": "false"}, "incomplete", True),
        ("missing-success", {}, "incomplete", False),
        ("known-semantic-failure", {**clean, "success": False, "verifier_exit_code": 1,
                                     "termination_class": "semantic-failure"}, "fail", False),
        ("engine-incomplete", {**clean, "success": False,
                               "engine_error_types": ["R37_ERROR"]}, "incomplete", False),
    ]
    return cases


def cli_probe(root, direct):
    command = [str(root / "qualification/run_task.py"), "--help"]
    if not direct:
        command.insert(0, sys.executable)
    try:
        p = subprocess.run(command, cwd=root, capture_output=True, timeout=15)
        return {"returncode": p.returncode, "errno": None,
                "help_seen": b"--task-commit" in p.stdout,
                "stdout_sha256": hashlib.sha256(p.stdout).hexdigest()}
    except OSError as exc:
        return {"returncode": None, "errno": exc.errno, "help_seen": False}


def native_case(label, source, output_dir):
    output = "WRONG\n" if label == "wrong" else "READY\n"
    exit_code = 7 if label == "nonzero" else 0
    with tempfile.TemporaryDirectory(prefix="r37-native-") as temp:
        tmp = Path(temp)
        candidate = tmp / "candidate.py"
        lines = ["from pathlib import Path", f"Path('value.txt').write_text({output!r}, encoding='utf-8')"]
        if label == "error":
            lines.append("print('OPENWORKER_EVENT={\"type\":\"EventType.ERROR\",\"error_type\":\"R37_ERROR\"}')")
        lines.append(f"raise SystemExit({exit_code})")
        candidate.write_text("\n".join(lines) + "\n", encoding="utf-8")
        config = tmp / "config.json"
        config.write_text(json.dumps({"harness": {"name": "r37-synthetic", "version": "1"},
                                      "model": {"provider": "none", "id": "none"},
                                      "toolset": ["write_file"]}), encoding="utf-8")
        target = output_dir / (label + ".json")
        p = subprocess.run([
            str(ROOT / "qualification/run_task.py"),
            "--task-commit", source, "--substrate-profile-id", "public-r37-synthetic",
            "--substrate-profile-commit", source,
            str(ROOT / "qualification/tasks/text-repair-v0"), str(config), str(target),
            "--", sys.executable, str(candidate)
        ], cwd=ROOT, capture_output=True, text=True, timeout=20)
        assert target.exists(), (p.returncode, p.stderr)
        row = json.loads(target.read_bytes())
        obs = row["observation"]
        assert p.returncode == (0 if label == "clean" else 1), (label, p.stderr)
        assert obs["success"] is (label == "clean"), (label, obs)
        assert obs["verifier_exit_code"] == (1 if label == "wrong" else 0)
        assert obs["candidate_exit_code"] == exit_code
        return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--local-file-replay", action="store_true",
                        help="prepublication selected-file replay; makes no candidate-commit claim")
    parser.add_argument("--reps", type=int, default=3, choices=[3])
    args = parser.parse_args()
    assert len(args.source) == 40 and all(c in "0123456789abcdef" for c in args.source)
    args.baseline = args.baseline.resolve()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    assert blob(args.baseline / "qualification/run_task.py") == RUNNER_BLOB
    assert blob(ROOT / "qualification/run_task.py") == RUNNER_BLOB
    assert blob(args.baseline / "qualification/reduce_evidence.py") == REDUCER_BLOB
    candidate_commit = None
    if not args.local_file_replay:
        candidate_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        baseline_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=args.baseline, text=True).strip()
        assert candidate_commit == args.source, (candidate_commit, args.source)
        assert baseline_commit == FROZEN, baseline_commit
    old = load_reducer(args.baseline / "qualification/reduce_evidence.py", "r37_old")
    new = load_reducer(ROOT / "qualification/reduce_evidence.py", "r37_new")
    schema = json.loads((ROOT / "qualification/run-receipt.schema.json").read_bytes())
    validator = validator_for(schema)(schema)
    cli = {"baseline_direct": cli_probe(args.baseline, True),
           "baseline_python": cli_probe(args.baseline, False),
           "candidate_direct": cli_probe(ROOT, True),
           "candidate_python": cli_probe(ROOT, False)}
    assert os.name == "posix", "permission proof requires POSIX"
    assert cli["baseline_direct"]["errno"] == errno.EACCES, cli
    assert all(cli[k]["returncode"] == 0 and cli[k]["help_seen"]
               for k in ("baseline_python", "candidate_direct", "candidate_python")), cli
    report = {"scope": "finite synthetic consumer/CLI qualification; no model or operational admission",
              "baseline_source_ref": FROZEN, "candidate_commit": candidate_commit,
              "task_source_ref": args.source, "local_file_replay": args.local_file_replay,
              "candidate_reducer_blob": blob(ROOT / "qualification/reduce_evidence.py"),
              "runner_blob": RUNNER_BLOB, "cli": cli, "reps": []}
    for rep in range(args.reps):
        rep_dir = args.output / f"rep-{rep + 1}"
        rep_dir.mkdir()
        cases = controls()
        random.Random(3701 + rep).shuffle(cases)
        observations = []
        for label, obs, expected, red_pass in cases:
            row = {"observation": obs}
            original = copy.deepcopy(row)
            before, after = old.terminal_outcome(row), new.terminal_outcome(row)
            if red_pass:
                assert before == "pass", (label, before)
            assert after == expected, (label, after, expected)
            assert row == original, "reduction mutated the source receipt"
            observations.append({"case": label, "input": obs, "before": before,
                                 "after": after, "expected": expected, "requires_red_pass": red_pass})
        native = {}
        for label in ("clean", "error", "nonzero", "wrong"):
            row = native_case(label, args.source, rep_dir)
            validator.validate(row)
            outcome = new.terminal_outcome(row)
            assert (outcome == "pass") is (label == "clean"), (label, outcome)
            native[label] = {"outcome": outcome, "sha256": hashlib.sha256((rep_dir / (label + ".json")).read_bytes()).hexdigest()}
            if label == "error":
                altered = copy.deepcopy(row)
                altered["observation"]["success"] = True
                validator.validate(altered)  # Shape validity is insufficient.
                assert old.terminal_outcome(altered) == "pass"
                assert new.terminal_outcome(altered) == "incomplete"
                (rep_dir / "altered-success-copy.json").write_text(json.dumps(altered, indent=2) + "\n")
                native["altered_success_copy"] = {"schema_pass": True, "before": "pass", "after": "incomplete"}
        (rep_dir / "controls.json").write_text(json.dumps(observations, indent=2, sort_keys=True) + "\n")
        report["reps"].append({"rep": rep + 1, "order_seed": 3701 + rep,
                               "control_count": len(observations),
                               "red_passes_rejected": sum(x[3] for x in cases), "native": native})
    report["status"] = "EXECUTED_PASSED"
    report["limits"] = ["three deterministic repetitions are not independent model/task trials",
                        "legacy receipts omitting errors still require source/raw-evidence admission",
                        "type controls are defense in depth, not a complete schema validator"]
    (args.output / "receipt.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": report["status"], "reps": len(report["reps"]),
                      "controls_per_rep": len(controls()), "native_runs": args.reps * 4,
                      "candidate_reducer_blob": report["candidate_reducer_blob"]}, sort_keys=True))


if __name__ == "__main__":
    main()
