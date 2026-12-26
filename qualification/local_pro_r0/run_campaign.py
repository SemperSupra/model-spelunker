#!/usr/bin/env python3
"""Run matched public synthetic mechanics trials through the canonical runner.

Every result is evaluated against predeclared controls. These scripted outcomes
do not estimate model quality, hardware performance, or independent task-family
generalization. The separate final evaluator never supplies repair feedback.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import sys
import time

from independent_acceptance import evaluate_frozen
from profile import run_profile


CANONICAL_COMMIT = "4763567bdadf5a192b73f195e5a5d66185300de0"
CASES = (
    ("already_correct", "correct", "bad-repair"),
    ("wrong_then_grounded_repair", "wrong", "grounded-repair"),
    ("unknown_first", "nonzero", "grounded-repair"),
)


def write_json(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True, ensure_ascii=False,
                  allow_nan=False)
        stream.write("\n")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_canonical(root: Path, source: Path) -> dict:
    binding = json.loads((source / "canonical-source.json").read_text(encoding="utf-8"))
    if binding["commit"] != CANONICAL_COMMIT:
        raise ValueError("canonical source declaration disagrees")
    observed = {}
    for row in binding["files"]:
        path = root / row["path"]
        if path.is_symlink():
            raise ValueError("canonical source is a symlink")
        data = path.read_bytes()
        blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
        if blob != row["sha"]:
            raise ValueError(f"canonical source mismatch: {row['path']}")
        observed[row["path"]] = blob
    return observed


def run_campaign(canonical_root: Path, evidence: Path, rep: int) -> dict:
    campaign_started = time.monotonic()
    created = datetime.now(timezone.utc).isoformat()
    source = Path(__file__).resolve().parent
    canonical_root = canonical_root.resolve(strict=True)
    canonical_blobs = verify_canonical(canonical_root, source)
    evidence = evidence.absolute()
    if evidence.exists():
        raise ValueError("campaign output must be new; retained evidence is immutable")
    evidence.mkdir(parents=True)
    task = canonical_root / "qualification/tasks/text-repair-v0"
    metadata = canonical_root / "qualification/test-candidate.json"
    native_runner = canonical_root / "qualification/run_task.py"
    candidate = source / "synthetic_candidate.py"
    final = source / "synthetic_final.py"
    rows = []
    # Counterbalance the two arms between repetitions. Repetition is a mechanics
    # reproducibility check, not a random sample of model competence.
    arms = ("baseline", "repair_enabled") if rep % 2 else ("repair_enabled", "baseline")
    for case, initial_mode, repair_mode in CASES:
        for arm in arms:
            trial_started = time.monotonic()
            total_budget = 10.0
            deadline = trial_started + total_budget
            trial = evidence / f"{case}--{arm}"
            trial.mkdir()
            request = {
                "repo_root": str(canonical_root),
                "task_dir": str(task),
                "candidate_metadata": str(metadata),
                "candidate_command": [sys.executable, str(candidate), initial_mode],
                "repair_command": [sys.executable, str(candidate), repair_mode],
                "output_dir": str(trial / "profile"),
                "budget_seconds": max(0.001, deadline - time.monotonic()),
                "closeout_reserve_seconds": 2.0,
                "max_attempts": 1 if arm == "baseline" else 2,
                "source_commit": CANONICAL_COMMIT,
                "substrate_id": "public-synthetic-linux-cpu-local-pro-r0",
            }
            write_json(trial / "request.json", request)
            profile = run_profile(request)
            write_json(trial / "profile-result.json", profile)
            final_result = {"status": "NOT_EVALUATED", "accepted": False,
                            "reason": "no admissible frozen artifact"}
            remaining = deadline - time.monotonic()
            if profile["status"] == "FROZEN" and profile["artifact"] and remaining > 0:
                artifact = profile["artifact"]
                manifest = json.loads(Path(artifact["manifest_path"]).read_text(encoding="utf-8"))
                final_result = evaluate_frozen(
                    Path(artifact["directory"]), manifest,
                    artifact["manifest_sha256"], [sys.executable, str(final)], remaining)
            elif remaining <= 0:
                final_result.update(status="BUDGET_EXHAUSTED", reason="shared task deadline")
            write_json(trial / "independent-final.json", final_result)
            attempts = profile["attempts"]
            expected_accepted = case == "already_correct" or (
                case == "wrong_then_grounded_repair" and arm == "repair_enabled")
            expected_attempts = 2 if case == "wrong_then_grounded_repair" and arm == "repair_enabled" else 1
            expected_profile = "ERROR" if case == "unknown_first" else "FROZEN"
            expected_final = "NOT_EVALUATED" if case == "unknown_first" else ("PASS" if expected_accepted else "FAIL")
            checks = {
                "expected_attempt_count": len(attempts) == expected_attempts,
                "expected_profile_state": profile["status"] == expected_profile,
                "profile_did_not_assign_acceptance": profile["acceptance"] == "NOT_EVALUATED",
                "expected_final_state": final_result["status"] == expected_final,
                "expected_acceptance": final_result["accepted"] is expected_accepted,
                "measured_prefix_within_budget": time.monotonic() <= deadline,
            }
            row = {
                "case": case, "arm": arm, "rep": rep,
                "profile_status": profile["status"],
                "development_status": profile["development_status"],
                "attempts": len(attempts),
                "attempt_outcomes": [item["outcome"] for item in attempts],
                "independent_status": final_result["status"],
                "independently_accepted": final_result["accepted"],
                "declared_total_budget_seconds": total_budget,
                "measured_prefix_seconds": time.monotonic() - trial_started,
                "timing_scope": "Through independent-final receipt write; excludes this trial-summary serialization.",
                "observation_kind": "known_nonzero_execution_error" if case == "unknown_first" else "scripted_semantic_control",
                "checks": checks,
                "mechanics_pass": all(checks.values()),
                "evidence_directory": trial.relative_to(evidence).as_posix(),
            }
            write_json(trial / "trial-result.json", row)
            rows.append(row)
    result = {
        "schema": "local-pro-r0-synthetic-campaign-v1",
        "created_at_utc": created,
        "scope": "public-synthetic-controller-mechanics",
        "canonical_commit": CANONICAL_COMMIT,
        "canonical_runner_sha256": sha256(native_runner),
        "canonical_git_blobs": canonical_blobs,
        "source_commit_declared": os.environ.get("LOCAL_PRO_SOURCE_COMMIT"),
        "source_sha256": {name: sha256(source / name) for name in (
            "profile.py", "independent_acceptance.py", "synthetic_candidate.py",
            "synthetic_final.py", "protocol.json", "run_campaign.py", "canonical-source.json")},
        "runtime": {"python": platform.python_version(), "platform": platform.platform()},
        "rep": rep,
        "rows": rows,
        "mechanics_pass": all(row["mechanics_pass"] for row in rows),
        "canonical_attempts": sum(row["attempts"] for row in rows),
        "campaign_to_result_seconds": time.monotonic() - campaign_started,
        "timing_scope": "Campaign through trial summaries; excludes final campaign summary and manifest writes. Provider job total is separate.",
        "arm_semantics": {"baseline": "single-attempt control through this adapter", "repair_enabled": "same adapter allowing at most one grounded repair"},
        "model_calls": 0,
        "independent_task_families": 1,
        "interpretation": "Three scripted behavior conditions on one task family. No model quality or throughput inference.",
    }
    write_json(evidence / "campaign-result.json", result)
    # A provider artifact digest and this complete member manifest allow a later
    # reviewer to verify receipt custody instead of trusting a green job alone.
    members = {p.relative_to(evidence).as_posix(): {"sha256": sha256(p), "bytes": p.stat().st_size}
               for p in sorted(evidence.rglob("*")) if p.is_file()}
    write_json(evidence / "evidence-manifest.json", {"schema_version": 1, "files": members})
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--canonical-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--rep", required=True, type=int, choices=(1, 2, 3))
    args = parser.parse_args()
    result = run_campaign(args.canonical_root, args.output, args.rep)
    print(json.dumps({key: result[key] for key in (
        "scope", "rep", "mechanics_pass", "canonical_attempts", "campaign_to_result_seconds", "model_calls")}, sort_keys=True))
    for row in result["rows"]:
        print(json.dumps(row, sort_keys=True))
    return 0 if result["mechanics_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
