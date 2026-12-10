#!/usr/bin/env python3
"""Bounded research policy around the existing qualification runner.

This module does not assign independent acceptance. It returns a frozen artifact
for a separate evaluator. The native adapter is initially Linux/synthetic only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import shutil
import signal
import subprocess
import sys
import time
from typing import Any, Callable


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _read_json(path: Path) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        value: dict[str, Any] = {}
        for key, item in pairs:
            if key in value:
                raise ValueError(f"duplicate JSON key: {key}")
            value[key] = item
        return value

    def invalid(value: str) -> None:
        raise ValueError(f"nonfinite JSON value: {value}")

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique,
                      parse_constant=invalid)


def _write_json(path: Path, value: Any) -> None:
    # All output paths belong to a newly created per-run directory.
    with path.open("xb") as stream:
        stream.write(canonical_bytes(value) + b"\n")


def _finite_number(value: Any, label: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a finite number")
    number = float(value)
    if not math.isfinite(number) or number < 0 or (positive and number <= 0):
        raise ValueError(f"invalid {label}")
    return number


def _paths(values: Any) -> list[str]:
    if not isinstance(values, list) or not values:
        raise ValueError("allowed_write_paths must be a nonempty list")
    result: list[str] = []
    for value in values:
        if not isinstance(value, str) or not value or "\\" in value or ":" in value:
            raise ValueError("invalid allowed output path")
        path = PurePosixPath(value)
        if path.is_absolute() or any(p in {".", ".."} for p in value.split("/")):
            raise ValueError("allowed output path escapes or is ambiguous")
        if str(path) != value or value in result:
            raise ValueError("duplicate or noncanonical allowed output path")
        result.append(value)
    return result


def _regular_file(root: Path, relative: str) -> Path:
    root = root.resolve(strict=True)
    current = root
    for part in PurePosixPath(relative).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("symlink output is not admissible")
    resolved = current.resolve(strict=True)
    resolved.relative_to(root)
    if not resolved.is_file():
        raise ValueError("output is not a regular file")
    return resolved


def _tree_digest(root: Path) -> str:
    files: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("symlink in task package")
        if path.is_file():
            files[path.relative_to(root).as_posix()] = digest(path.read_bytes())
    return digest(canonical_bytes(files))


def _overlap(first: Path, second: Path) -> bool:
    return first == second or first in second.parents or second in first.parents


def classify_attempt(receipt: Any, runner_exit_code: Any) -> tuple[str, str]:
    """Interpret the producer's observable contract without inventing evidence.

    Producer omissions cannot be repaired here; pin and qualify the producer too.
    Only a clean semantic task failure can authorize one repair.
    """
    if not isinstance(receipt, dict) or type(runner_exit_code) is not int:
        return "UNKNOWN", "missing or malformed runner result"
    obs = receipt.get("observation")
    if not isinstance(obs, dict):
        return "UNKNOWN", "missing observation"
    required = ("success", "timed_out", "candidate_exit_code", "verifier_exit_code",
                "termination_class", "failure_class", "failure_signals", "engine_error_types")
    if any(key not in obs for key in required):
        return "UNKNOWN", "incomplete observation"
    if type(obs["success"]) is not bool or type(obs["timed_out"]) is not bool:
        return "UNKNOWN", "nonboolean outcome"
    if any(type(obs[key]) is not int for key in ("candidate_exit_code", "verifier_exit_code")):
        return "UNKNOWN", "noninteger exit status"
    if not isinstance(obs["termination_class"], str):
        return "UNKNOWN", "malformed termination class"
    if obs["failure_class"] is not None and not isinstance(obs["failure_class"], str):
        return "UNKNOWN", "malformed failure class"
    for key in ("failure_signals", "engine_error_types"):
        if not isinstance(obs[key], list) or any(not isinstance(x, str) or not x.strip() for x in obs[key]):
            return "UNKNOWN", "malformed failure evidence"
    if obs["timed_out"]:
        return "TIMEOUT", "candidate timeout"
    if obs["candidate_exit_code"] != 0 or obs["verifier_exit_code"] not in (0, 1):
        return "ERROR", "execution or verifier error"
    if obs["engine_error_types"]:
        return "ERROR", "explicit engine error"
    benign = {"false-completion", "state-unchanged"}
    if set(obs["failure_signals"]) - benign:
        return "ERROR", "explicit failure signal"
    if obs["success"] is True:
        if (runner_exit_code != 0 or obs["verifier_exit_code"] != 0
                or obs["termination_class"] != "semantic-success"
                or obs["failure_class"] is not None
                or obs["failure_signals"]):
            return "ERROR", "contradictory success evidence"
        return "PASS", "development checks passed"
    if (runner_exit_code == 1 and obs["verifier_exit_code"] == 1
            and obs["termination_class"] == "semantic-failure"
            and obs["failure_class"] == "false-completion"):
        return "FAIL", "clean development task failure"
    return "UNKNOWN", "inconsistent or unsupported failure"


def _validated_snapshot(snapshot: Path, allowed: list[str], expected: Any = None) -> dict[str, Any]:
    """Bind declared output bytes to the canonical runner's snapshot evidence."""
    if snapshot.is_symlink():
        raise ValueError("snapshot root is a symlink")
    manifest_path = _regular_file(snapshot, "snapshot_manifest.json")
    manifest = _read_json(manifest_path)
    if (not isinstance(manifest, dict) or type(manifest.get("schema_version")) is not int
            or manifest["schema_version"] != 1 or not isinstance(manifest.get("files"), dict)
            or set(manifest["files"]) != set(allowed)):
        raise ValueError("snapshot manifest does not match declared outputs")
    if expected is not None and canonical_bytes(manifest) != canonical_bytes(expected):
        raise ValueError("snapshot manifest changed after observation")
    for relative, item in manifest["files"].items():
        if (not isinstance(item, dict) or item.get("present") is not True
                or type(item.get("size_bytes")) is not int or item["size_bytes"] < 0
                or not isinstance(item.get("sha256"), str)):
            raise ValueError("incomplete snapshot manifest entry")
        data = _regular_file(snapshot, relative).read_bytes()
        if len(data) != item["size_bytes"] or "sha256:" + digest(data) != item["sha256"]:
            raise ValueError("snapshot bytes contradict canonical manifest")
    return manifest


def _freeze(snapshot: Path, allowed: list[str], output: Path,
            expected: dict[str, Any]) -> dict[str, str]:
    # Snapshot files are copied, not moved or linked, so later attempts cannot
    # mutate a frozen incumbent through an alias.
    if snapshot.is_symlink():
        raise ValueError("snapshot root is a symlink")
    snapshot = snapshot.resolve(strict=True)
    _validated_snapshot(snapshot, allowed, expected)
    destination = output / "frozen"
    if _overlap(snapshot, destination):
        raise ValueError("snapshot and frozen artifact overlap")
    staging = output / ".freeze-staging"
    staging.mkdir()
    manifest: dict[str, Any] = {"schema_version": 1, "files": {}}
    try:
        for relative in allowed:
            source = _regular_file(snapshot, relative)
            data = source.read_bytes()
            if ("sha256:" + digest(data) != expected["files"][relative]["sha256"]
                    or len(data) != expected["files"][relative]["size_bytes"]):
                raise ValueError("snapshot changed while freezing")
            target = staging / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            manifest["files"][relative] = {
                "present": True, "sha256": digest(data), "size_bytes": len(data),
            }
        # Verify the independent copies before publishing the frozen name.
        for relative, item in manifest["files"].items():
            if digest((staging / relative).read_bytes()) != item["sha256"]:
                raise ValueError("copy verification failed")
        staging.rename(destination)
        manifest_path = output / "frozen_manifest.json"
        _write_json(manifest_path, manifest)
        return {"directory": str(destination), "manifest_path": str(manifest_path),
                "manifest_sha256": digest(canonical_bytes(manifest))}
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _observed_descendants(pid: int) -> set[int]:
    """Best-effort Linux cleanup aid; not a cgroup/namespace containment proof."""
    parents: dict[int, int] = {}
    for path in Path("/proc").glob("[0-9]*/stat"):
        try:
            data = path.read_text().rsplit(")", 1)[1].split()
            parents[int(path.parent.name)] = int(data[1])
        except (OSError, ValueError, IndexError):
            continue
    found = {pid}
    while True:
        additions = {child for child, parent in parents.items() if parent in found}
        updated = found | additions
        if updated == found:
            return found - {pid}
        found = updated


def _abort_observed(proc: subprocess.Popen[Any]) -> None:
    # The canonical runner starts its candidate in a second process group. Kill
    # observed descendants as well as the runner group on exceptional abort.
    observed = _observed_descendants(proc.pid)
    for pid in sorted(observed, reverse=True):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    try:
        proc.wait(timeout=0.25)
    except subprocess.TimeoutExpired:
        pass


class CanonicalExecutor:
    """Invoke run_task.py; keep its task, verifier and receipt contract intact."""

    def __init__(self, request: dict[str, Any], output: Path, allowed: list[str],
                 clock: Callable[[], float], cancelled: Callable[[], bool]):
        self.request, self.output, self.allowed = request, output, allowed
        self.clock, self.cancelled = clock, cancelled
        self.repo = Path(request["repo_root"]).resolve(strict=True)
        self.runner = self.repo / "qualification" / "run_task.py"
        self.task_dir = Path(request["task_dir"]).resolve(strict=True)
        self.metadata = Path(request["candidate_metadata"]).resolve(strict=True)
        self.original_task = _read_json(self.task_dir / "task.json")
        self.original_wall_seconds = self.original_task.get("limits", {}).get("wall_seconds")
        if type(self.original_wall_seconds) is not int or self.original_wall_seconds <= 0:
            raise ValueError("original task wall_seconds must be a positive integer")
        self.original_digest = _tree_digest(self.task_dir)
        self.runner_digest = digest(self.runner.read_bytes())
        self.metadata_digest = digest(self.metadata.read_bytes())

    def __call__(self, index: int, previous: dict[str, Any] | None,
                 available_seconds: float) -> dict[str, Any]:
        started = self.clock()
        attempt_dir = self.output / f"attempt-{index}"
        attempt_dir.mkdir()
        task_dir = self.task_dir
        if previous is not None:
            task_dir = attempt_dir / "task"
            shutil.copytree(self.task_dir, task_dir)
            fixture = task_dir / str(self.original_task["fixture"])
            snapshot = Path(previous["snapshot_dir"])
            manifest = _validated_snapshot(snapshot, self.allowed, previous["snapshot_manifest"])
            for relative in self.allowed:
                source = _regular_file(snapshot, relative)
                data = source.read_bytes()
                if ("sha256:" + digest(data) != manifest["files"][relative]["sha256"]
                        or len(data) != manifest["files"][relative]["size_bytes"]):
                    raise ValueError("snapshot changed while preparing repair")
                target = fixture / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            task = dict(self.original_task)
            feedback = canonical_bytes(previous.get("feedback", {})).decode("utf-8")
            if len(feedback) > 4096:
                raise ValueError("development feedback exceeds bounded envelope")
            task["instruction"] = str(task["instruction"]) + "\n\nDevelopment-check feedback:\n" + feedback
            (task_dir / "task.json").write_bytes(canonical_bytes(task) + b"\n")
        if (_tree_digest(self.task_dir) != self.original_digest
                or digest(self.runner.read_bytes()) != self.runner_digest
                or digest(self.metadata.read_bytes()) != self.metadata_digest):
            raise ValueError("source changed after profile preparation")
        command = self.request["candidate_command"] if index == 0 else self.request.get("repair_command", self.request["candidate_command"])
        remaining = available_seconds - (self.clock() - started)
        # Leave room for canonical candidate cleanup and development verification.
        candidate_seconds = min(self.original_wall_seconds, math.floor(remaining - 1.0))
        if candidate_seconds < 1:
            return {"transport_status": "BUDGET_EXHAUSTED", "cleanup": "NOT_STARTED"}
        receipt_path, snapshot_dir = attempt_dir / "receipt.json", attempt_dir / "snapshot"
        argv = [sys.executable, str(self.runner), "--task-commit", self.request["source_commit"],
                "--substrate-profile-id", self.request.get("substrate_id", "public-synthetic-linux"),
                "--substrate-profile-commit", self.request["source_commit"],
                "--timeout-override", str(candidate_seconds), "--candidate-env-mode", "minimal",
                "--diagnostics", str(attempt_dir / "diagnostics.json"),
                "--snapshot-dir", str(snapshot_dir), str(task_dir), str(self.metadata),
                str(receipt_path), "--", *command]
        with (attempt_dir / "runner.stdout").open("wb") as stdout, (attempt_dir / "runner.stderr").open("wb") as stderr:
            proc = subprocess.Popen(argv, cwd=self.repo, stdin=subprocess.DEVNULL,
                                    stdout=stdout, stderr=stderr, start_new_session=True)
            transport_status = None
            while proc.poll() is None:
                if self.cancelled():
                    transport_status = "CANCELLED"
                    break
                if self.clock() - started >= available_seconds:
                    transport_status = "BUDGET_EXHAUSTED"
                    break
                time.sleep(min(0.01, max(0.001, available_seconds / 100)))
            if transport_status:
                _abort_observed(proc)
                return {"transport_status": transport_status, "cleanup": "UNKNOWN",
                        "reason": "outer abort; observed Linux cleanup is not whole-workcell retirement"}
        receipt = _read_json(receipt_path) if receipt_path.is_file() else None
        source_unchanged = (_tree_digest(self.task_dir) == self.original_digest
                            and digest(self.runner.read_bytes()) == self.runner_digest
                            and digest(self.metadata.read_bytes()) == self.metadata_digest)
        if not source_unchanged:
            raise ValueError("source changed during canonical execution")
        obs = receipt.get("observation", {}) if isinstance(receipt, dict) else {}
        return {"receipt": receipt, "runner_exit_code": proc.returncode,
                "snapshot_dir": str(snapshot_dir),
                "snapshot_manifest": (_read_json(snapshot_dir / "snapshot_manifest.json")
                                      if (snapshot_dir / "snapshot_manifest.json").is_file() else None),
                "feedback": {"verifier_exit_code": obs.get("verifier_exit_code"),
                             "failure_class": obs.get("failure_class"),
                             "failure_signals": obs.get("failure_signals")},
                "source": {"runner_sha256": self.runner_digest,
                           "original_task_sha256": self.original_digest,
                           "executed_task_sha256": _tree_digest(task_dir),
                           "candidate_metadata_sha256": self.metadata_digest},
                "cleanup": "CANONICAL_RUNNER_COMPLETED"}


def run_profile(request: dict[str, Any], *, executor: Callable[..., dict[str, Any]] | None = None,
                clock: Callable[[], float] = time.monotonic,
                cancelled: Callable[[], bool] = lambda: False) -> dict[str, Any]:
    """Run up to two development attempts and freeze one artifact.

    An injected executor is a qualification seam and must honor its supplied
    time allowance. The native adapter enforces that allowance on Linux.
    """
    started = clock()
    if not isinstance(request, dict):
        raise ValueError("request must be an object")
    limit = _finite_number(request.get("budget_seconds"), "budget_seconds", positive=True)
    reserve = _finite_number(request.get("closeout_reserve_seconds"), "closeout_reserve_seconds")
    if reserve >= limit:
        raise ValueError("closeout reserve must be smaller than total budget")
    maximum = request.get("max_attempts", 2)
    if type(maximum) is not int or maximum not in (1, 2):
        raise ValueError("max_attempts must be one or two")
    output = Path(request["output_dir"]).absolute()
    if output.exists() or output.is_symlink():
        raise ValueError("output directory must be new")
    if any(parent.is_symlink() for parent in output.parents):
        raise ValueError("output parents must not be symlinks")
    if executor is None:
        if not sys.platform.startswith("linux"):
            raise ValueError("native R0 adapter is qualified only for Linux synthetic work")
        for key in ("task_dir", "candidate_metadata", "repo_root", "source_commit", "candidate_command"):
            if key not in request:
                raise ValueError(f"missing {key}")
        source_commit = request["source_commit"]
        if not isinstance(source_commit, str) or len(source_commit) != 40 or any(c not in "0123456789abcdef" for c in source_commit):
            raise ValueError("source_commit must be an exact lowercase SHA")
        for key in ("candidate_command", "repair_command"):
            if key in request and (not isinstance(request[key], list) or not request[key]
                                   or any(not isinstance(x, str) or not x for x in request[key])):
                raise ValueError(f"{key} must be a nonempty argv array")
        task_dir = Path(request["task_dir"]).resolve(strict=True)
        task = _read_json(task_dir / "task.json")
        allowed = _paths(task.get("allowed_write_paths"))
        sources = [task_dir, Path(request["candidate_metadata"]).resolve(strict=True),
                   Path(request["repo_root"]).resolve(strict=True) / "qualification" / "run_task.py"]
        if any(_overlap(output.resolve(), source) for source in sources):
            raise ValueError("source and output overlap")
    else:
        allowed = _paths(request.get("allowed_write_paths"))
    output.mkdir(parents=True)
    result: dict[str, Any] = {"schema_version": 1, "status": "UNKNOWN", "acceptance": "NOT_EVALUATED",
                              "development_status": "UNKNOWN", "attempts": [], "artifact": None,
                              "claim_scope": "synthetic-controller-mechanics", "budget": {}}
    previous: dict[str, Any] | None = None
    try:
        if executor is None:
            executor = CanonicalExecutor(request, output, allowed, clock, cancelled)
        for index in range(maximum):
            if cancelled():
                result["status"] = "CANCELLED"
                break
            remaining = limit - (clock() - started) - reserve
            if remaining <= 0:
                result["status"] = "BUDGET_EXHAUSTED"
                break
            attempt_started = clock()
            retained: dict[str, Any] = {"index": index, "outcome": "UNKNOWN",
                                        "execution_attempted": True,
                                        "started_elapsed_seconds": attempt_started - started}
            result["attempts"].append(retained)
            try:
                attempt = executor(index, previous, remaining)
            except Exception as exc:
                retained["elapsed_seconds"] = max(0.0, clock() - attempt_started)
                retained["error"] = {"type": type(exc).__name__, "message": str(exc)}
                native_path = output / f"attempt-{index}"
                retained["attempt_directory"] = str(native_path) if native_path.exists() else None
                raise
            if not isinstance(attempt, dict):
                raise ValueError("executor result is not an object")
            # Copy the result before retaining it, severing mutable caller aliases.
            attempt = json.loads(canonical_bytes(attempt))
            retained.update(attempt)
            retained["index"] = index
            retained["elapsed_seconds"] = max(0.0, clock() - attempt_started)
            if cancelled():
                result["status"] = "CANCELLED"
                retained["outcome"] = "CANCELLED"
                break
            transport = attempt.get("transport_status")
            if transport is not None:
                result["status"] = transport if transport in {"CANCELLED", "BUDGET_EXHAUSTED"} else "UNKNOWN"
                retained["outcome"] = "UNKNOWN"
                break
            outcome, reason = classify_attempt(attempt.get("receipt"), attempt.get("runner_exit_code"))
            retained.update({"outcome": outcome, "reason": reason,
                             "receipt_sha256": digest(canonical_bytes(attempt.get("receipt")))})
            if clock() - started >= limit - reserve:
                result["status"] = "BUDGET_EXHAUSTED"
                break
            if outcome not in {"PASS", "FAIL"}:
                result["status"] = "ERROR" if outcome in {"ERROR", "TIMEOUT"} else "UNKNOWN"
                break
            # Check every declared output before permitting a repair.
            snapshot = Path(attempt["snapshot_dir"])
            retained["snapshot_manifest"] = _validated_snapshot(snapshot, allowed,
                                                                 attempt.get("snapshot_manifest"))
            retained["snapshot_manifest_sha256"] = digest(canonical_bytes(retained["snapshot_manifest"]))
            previous = retained
            result["development_status"] = outcome
            if outcome == "PASS" or index + 1 == maximum:
                result["artifact"] = _freeze(snapshot, allowed, output, retained["snapshot_manifest"])
                result["status"] = "FROZEN"
                break
        if cancelled():
            result["status"] = "CANCELLED"
        if clock() - started >= limit:
            result["status"] = "BUDGET_EXHAUSTED"
    except Exception as exc:
        result["status"] = "UNKNOWN"
        result["error"] = {"type": type(exc).__name__, "message": str(exc)}
    elapsed = max(0.0, clock() - started)
    result["budget"] = {"limit_seconds": limit, "closeout_reserve_seconds": reserve,
                        "elapsed_seconds": elapsed, "remaining_seconds": max(0.0, limit - elapsed)}
    _write_json(output / "profile_receipt.json", result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", required=True, type=Path)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args(argv)
    request = _read_json(args.request)
    if args.output_dir is not None:
        request["output_dir"] = str(args.output_dir)
    result = run_profile(request)
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    return 0 if result["status"] == "FROZEN" else 1


if __name__ == "__main__":
    raise SystemExit(main())
