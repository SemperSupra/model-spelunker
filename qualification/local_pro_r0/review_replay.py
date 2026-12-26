#!/usr/bin/env python3
"""Independent fail-first witnesses for the R0 profile and acceptance boundary.

Uses public synthetic artifacts and the actual supplied implementation files.
It does not establish model competence, task generalization or OS isolation.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clean_observation() -> dict:
    return {
        "success": True, "timed_out": False,
        "candidate_exit_code": 0, "verifier_exit_code": 0,
        "termination_class": "semantic-success", "failure_class": None,
        "failure_signals": [], "engine_error_types": [],
    }


def load_profile(path: Path):
    spec = importlib.util.spec_from_file_location("independent_review_subject", path)
    if spec is None or spec.loader is None:
        raise ValueError("could not load profile subject")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def request(output: Path) -> dict:
    return {"budget_seconds": 3.0, "closeout_reserve_seconds": 0.2,
            "max_attempts": 1, "output_dir": str(output),
            "allowed_write_paths": ["value.txt"]}


def profile_witnesses(profile: Path) -> list[dict]:
    module = load_profile(profile)
    observations = []
    with tempfile.TemporaryDirectory(prefix="local-pro-review-accounting-") as temporary:
        root = Path(temporary)
        calls = []

        def throws_after_start(index, previous, remaining):
            calls.append(index)
            raise ValueError("synthetic malformed receipt after execution")

        result = module.run_profile(request(root / "output"), executor=throws_after_start)
        attempts = result.get("attempts", [])
        observations.append({
            "case": "started_attempt_exception_accounting",
            "observed_executor_calls": len(calls), "retained_attempts": len(attempts),
            "status": result.get("status"),
            "red_witness": len(calls) == 1 and len(attempts) == 0 and result.get("status") == "UNKNOWN",
            "green_witness": (len(calls) == 1 and len(attempts) == 1
                              and attempts[0].get("index") == 0
                              and result.get("status") in {"UNKNOWN", "ERROR"}
                              and result.get("artifact") is None),
        })

    with tempfile.TemporaryDirectory(prefix="local-pro-review-snapshot-") as temporary:
        root = Path(temporary)
        snapshot = root / "snapshot"
        snapshot.mkdir()
        expected, replaced = b"READY\n", b"TAMPERED\n"
        (snapshot / "value.txt").write_bytes(replaced)
        manifest = {"schema_version": 1, "files": {"value.txt": {
            "present": True, "sha256": "sha256:" + sha256(expected),
            "size_bytes": len(expected),
        }}}
        (snapshot / "snapshot_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

        def replaced_snapshot(index, previous, remaining):
            return {"receipt": {"observation": clean_observation()},
                    "runner_exit_code": 0, "snapshot_dir": str(snapshot),
                    "snapshot_manifest": manifest}

        result = module.run_profile(request(root / "output"), executor=replaced_snapshot)
        artifact = result.get("artifact")
        frozen_replacement = bool(artifact and
            (Path(artifact["directory"]) / "value.txt").read_bytes() == replaced)
        observations.append({
            "case": "producer_snapshot_manifest_mismatch",
            "status": result.get("status"), "froze_replaced_bytes": frozen_replacement,
            "red_witness": result.get("status") == "FROZEN" and frozen_replacement,
            "green_witness": result.get("status") in {"UNKNOWN", "ERROR"} and artifact is None,
        })
    return observations


def acceptor_witness(acceptor: Path) -> dict:
    with tempfile.TemporaryDirectory(prefix="local-pro-review-acceptor-") as temporary:
        root = Path(temporary)
        artifact = root / "artifact"
        artifact.mkdir()
        target = artifact / "value.txt"
        original = b"READY\n"
        target.write_bytes(original)
        manifest = {"schema_version": 1, "files": {"value.txt": {
            "present": True, "sha256": sha256(original), "size_bytes": len(original),
        }}}
        raw = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        manifest_path = root / "manifest.json"
        manifest_path.write_bytes(raw)
        evaluated = root / "evaluator-ran.txt"
        command = [sys.executable, str(acceptor), "--artifact", str(artifact),
                   "--manifest", str(manifest_path), "--manifest-sha256", sha256(raw),
                   "--budget-seconds", "3", "--output", str(target), "--",
                   sys.executable, "-c",
                   "import pathlib,sys; pathlib.Path(sys.argv[1]).write_text('ran')",
                   str(evaluated)]
        completed = subprocess.run(command, capture_output=True, text=True, timeout=8)
        try:
            accepted = json.loads(completed.stdout).get("accepted")
        except (ValueError, AttributeError):
            accepted = None
        changed = target.read_bytes() != original
        return {"case": "acceptance_output_overwrites_frozen_artifact",
                "exit_code": completed.returncode, "accepted": accepted,
                "artifact_changed": changed, "evaluator_ran": evaluated.exists(),
                "red_witness": completed.returncode == 0 and accepted is True and changed,
                "green_witness": completed.returncode != 0 and not changed and not evaluated.exists()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True, type=Path)
    parser.add_argument("--acceptor", type=Path)
    parser.add_argument("--expect", required=True, choices=["red", "green"])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    source = {"profile_sha256": sha256(args.profile.read_bytes())}
    observations = profile_witnesses(args.profile.resolve())
    if args.acceptor is not None:
        source["acceptor_sha256"] = sha256(args.acceptor.read_bytes())
        observations.append(acceptor_witness(args.acceptor.resolve()))
    passed = all(row[args.expect + "_witness"] for row in observations)
    result = {"schema_version": 1, "scope": "public-synthetic-independent-review",
              "expected": args.expect, "passed": passed, "source": source,
              "observations": observations}
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(text)
    print(text, end="")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
