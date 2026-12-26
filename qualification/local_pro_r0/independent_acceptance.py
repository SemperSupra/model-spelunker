#!/usr/bin/env python3
"""Independent, after-freeze checks for public synthetic profile experiments.

This checks bytes and the final evaluator's terminal result. It is not a
sandbox, model-quality benchmark, or substitute for workcell admission.
The profile has no import or callback to this module.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import signal
import subprocess
import time
from typing import Callable, Sequence


def manifest_digest(manifest: dict) -> str:
    raw = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def verify_frozen(artifact_dir: Path, manifest: dict, expected_digest: str) -> None:
    """Reject drift, unlisted files and links; permit explicitly frozen absence."""
    artifact_dir = Path(artifact_dir)
    if artifact_dir.is_symlink() or not artifact_dir.is_dir():
        raise ValueError("artifact root must be a real directory")
    if manifest_digest(manifest) != expected_digest:
        raise ValueError("manifest digest mismatch")
    if set(manifest) != {"schema_version", "files"} or type(manifest["schema_version"]) is not int or manifest["schema_version"] != 1:
        raise ValueError("unsupported manifest")
    files = manifest["files"]
    if not isinstance(files, dict) or not files:
        raise ValueError("manifest must declare files")
    present = set()
    for relative, row in files.items():
        if not isinstance(relative, str) or "\\" in relative or ":" in relative:
            raise ValueError("nonportable artifact path")
        path = PurePosixPath(relative)
        if path.is_absolute() or path.as_posix() != relative or any(p in {"", ".", ".."} for p in path.parts):
            raise ValueError("unsafe artifact path")
        if not isinstance(row, dict) or type(row.get("present")) is not bool:
            raise ValueError("invalid presence declaration")
        candidate = artifact_dir / relative
        for item in [candidate, *candidate.parents]:
            if item == artifact_dir.parent:
                break
            if item.is_symlink():
                raise ValueError("artifact contains a symlink")
        if row["present"] is False:
            if set(row) != {"present"} or candidate.exists():
                raise ValueError("absent artifact changed")
            continue
        if set(row) != {"present", "sha256", "size_bytes"}:
            raise ValueError("invalid file declaration")
        if type(row["size_bytes"]) is not int or row["size_bytes"] < 0:
            raise ValueError("invalid byte count")
        if not candidate.is_file():
            raise ValueError("declared artifact file missing")
        data = candidate.read_bytes()
        if len(data) != row["size_bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("frozen artifact digest mismatch")
        present.add(relative)
    observed = set()
    for item in artifact_dir.rglob("*"):
        if item.is_symlink():
            raise ValueError("unlisted artifact symlink")
        if item.is_file():
            observed.add(item.relative_to(artifact_dir).as_posix())
        elif not item.is_dir():
            raise ValueError("nonregular artifact entry")
    if observed != present:
        raise ValueError("unlisted artifact files")


def _stop(process: subprocess.Popen) -> None:
    """Bound the evaluator process; OS workcell retirement remains separate."""
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    else:
        # taskkill is the ordinary Windows process-tree interface on hosted CI.
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=False, timeout=5)
        if process.poll() is None:
            process.kill()
    process.communicate(timeout=5)


def evaluate_frozen(
    artifact_dir: Path,
    manifest: dict,
    expected_manifest_sha256: str,
    evaluator_command: Sequence[str],
    budget_seconds: float,
    *,
    clock: Callable[[], float] = time.monotonic,
) -> dict:
    """Run independent acceptance after freeze, charged to remaining budget.

    The evaluator receives only the frozen artifact path, appended to its
    command. Exit 0 accepts; exit 1 rejects; all other statuses remain errors.
    Its outcome must not be fed back into a completed trial's repair/selection.
    """
    if isinstance(budget_seconds, bool) or not isinstance(budget_seconds, (int, float)) or not math.isfinite(budget_seconds) or budget_seconds <= 0:
        raise ValueError("positive finite acceptance budget required")
    if not evaluator_command or any(not isinstance(x, str) or not x for x in evaluator_command):
        raise ValueError("explicit evaluator command required")
    started = clock()
    manifest = json.loads(json.dumps(manifest, ensure_ascii=False))
    result = {"schema_version": 1, "stage": "independent-final", "status": "ERROR",
              "accepted": False, "manifest_sha256": expected_manifest_sha256,
              "budget_seconds": budget_seconds, "evaluator_exit_code": None,
              "scope": "public-synthetic-mechanics"}
    process = None
    try:
        verify_frozen(Path(artifact_dir), manifest, expected_manifest_sha256)
        remaining = budget_seconds - (clock() - started)
        if remaining <= 0:
            result["status"] = "BUDGET_EXHAUSTED"
        else:
            allowed = {"PATH", "LANG", "LC_ALL", "SYSTEMROOT", "SystemRoot", "COMSPEC", "TEMP", "TMP", "TMPDIR"}
            env = {k: v for k, v in os.environ.items() if k in allowed}
            process = subprocess.Popen([*evaluator_command, str(Path(artifact_dir).resolve())],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       text=True, encoding="utf-8", errors="replace",
                                       env=env, start_new_session=os.name == "posix")
            try:
                stdout, stderr = process.communicate(timeout=remaining)
            except subprocess.TimeoutExpired:
                _stop(process)
                result["status"] = "BUDGET_EXHAUSTED"
            else:
                result["evaluator_exit_code"] = process.returncode
                # Preserve status/diagnostic digests without copying hidden labels.
                result["stdout_sha256"] = hashlib.sha256(stdout.encode()).hexdigest()
                result["stderr_sha256"] = hashlib.sha256(stderr.encode()).hexdigest()
                verify_frozen(Path(artifact_dir), manifest, expected_manifest_sha256)
                if clock() - started > budget_seconds:
                    result["status"] = "BUDGET_EXHAUSTED"
                elif process.returncode == 0:
                    result.update(status="PASS", accepted=True)
                elif process.returncode == 1:
                    result["status"] = "FAIL"
                else:
                    result["status"] = "ERROR"
    except ValueError as exc:
        result.update(status="INTEGRITY_ERROR", detail=str(exc))
    except (OSError, subprocess.SubprocessError) as exc:
        result.update(status="ERROR", detail=type(exc).__name__)
        if process is not None and process.poll() is None:
            _stop(process)
    result["elapsed_seconds"] = max(0.0, clock() - started)
    result["remaining_seconds"] = max(0.0, budget_seconds - result["elapsed_seconds"])
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--budget-seconds", required=True, type=float)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    # Validate report publication before starting any evaluator. A report is an
    # independent artifact, never a rewrite of the bytes it just accepted.
    output = args.output.absolute()
    if output.exists() or output.is_symlink():
        parser.error("acceptance output must be a new file")
    if any(parent.is_symlink() for parent in output.parents):
        parser.error("acceptance output parents must not be symlinks")
    output = output.resolve()
    protected = [args.artifact.resolve(), args.manifest.resolve(), Path(__file__).resolve()]
    protected.extend(Path(item).resolve() for item in command if Path(item).is_file())
    if any(output == item or item in output.parents or output in item.parents for item in protected):
        parser.error("acceptance output overlaps an artifact, manifest or evaluator source")
    result = evaluate_frozen(args.artifact, json.loads(args.manifest.read_text(encoding="utf-8")),
                             args.manifest_sha256, command, args.budget_seconds)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, sort_keys=True))
    return 0 if result["accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
