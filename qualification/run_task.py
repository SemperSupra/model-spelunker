#!/usr/bin/env python3
"""Run one harness-neutral qualification task and emit one immutable-style receipt."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if os.name == "nt":
    try:
        from qualification.windows_containment import WindowsJobObject, SuspendedJobPopen
    except ImportError:
        try:
            from windows_containment import WindowsJobObject, SuspendedJobPopen
        except ImportError as e:
            raise RuntimeError(
                f"fail-closed: Windows Job Object containment required on Windows substrate: {e}"
            )
else:
    WindowsJobObject = None  # type: ignore[assignment]
    SuspendedJobPopen = subprocess.Popen  # type: ignore[assignment,misc]

try:
    from qualification.endpoint_policy import sanitize_candidate_env
except ImportError:
    try:
        from endpoint_policy import sanitize_candidate_env
    except ImportError:
        sanitize_candidate_env = None


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def canonical_json_digest(value: object) -> str:
    return sha256_bytes(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )


def observed_resources() -> dict[str, object]:
    """Capture cheap execution-resource facts without turning every rep into a profiler."""
    cpu_model = None
    if os.name == "nt":
        cpu_model = os.environ.get("PROCESSOR_IDENTIFIER")
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        for line in cpuinfo.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.lower().startswith("model name") and ":" in line:
                cpu_model = line.split(":", 1)[1].strip()
                break

    memory_total_bytes = None
    try:
        memory_total_bytes = int(os.sysconf("SC_PAGE_SIZE")) * int(os.sysconf("SC_PHYS_PAGES"))
    except (AttributeError, OSError, ValueError):
        pass

    cpu_quota_cores = None
    cpu_max = Path("/sys/fs/cgroup/cpu.max")
    if cpu_max.exists():
        parts = cpu_max.read_text(encoding="utf-8", errors="replace").strip().split()
        if len(parts) == 2 and parts[0] != "max":
            try:
                quota, period = int(parts[0]), int(parts[1])
                if quota > 0 and period > 0:
                    cpu_quota_cores = round(quota / period, 6)
            except ValueError:
                pass

    cpuset = None
    cpuset_path = Path("/sys/fs/cgroup/cpuset.cpus.effective")
    if cpuset_path.exists():
        cpuset = cpuset_path.read_text(encoding="utf-8", errors="replace").strip() or None

    return {
        "logical_cpus_visible": os.cpu_count(),
        "cpu_model": cpu_model,
        "memory_total_bytes": memory_total_bytes,
        "cpu_quota_cores": cpu_quota_cores,
        "cpuset_cpus_effective": cpuset,
    }


def tree_digest(root: Path) -> str:
    hasher = hashlib.sha256()
    for path in sorted(p for p in root.rglob("*") if p.is_file() or p.is_symlink()):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        hasher.update(relative)
        hasher.update(b"\0")
        # Never follow candidate-authored links outside the disposable
        # workspace while generating evidence or digesting a task package.
        if path.is_symlink():
            hasher.update(b"SYMLINK\0")
            hasher.update(os.readlink(path).encode("utf-8", errors="surrogateescape"))
        else:
            hasher.update(path.read_bytes())
        hasher.update(b"\0")
    return "sha256:" + hasher.hexdigest()


def workspace_file_manifest(root: Path) -> dict[str, str]:
    """Record actual candidate/validator file effects; never follow symlinks."""
    result: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[relative] = "SYMLINK:" + sha256_bytes(
                os.readlink(path).encode("utf-8", errors="surrogateescape")
            )
        elif path.is_file():
            result[relative] = sha256_bytes(path.read_bytes())
        elif not path.is_dir():
            result[relative] = "SPECIAL"
    return result


def changed_workspace_files(before: dict[str, str], after: dict[str, str]) -> list[str]:
    return sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))


def snapshot_allowed_outputs(
    workdir: Path, allowed_paths: list[str], snapshot_dir: Path
) -> dict[str, object]:
    """Copy only declared task outputs out of the disposable workspace.

    The snapshot is evidence, not acceptance. Missing outputs are recorded rather
    than synthesized, and source/fixture files are never copied implicitly.
    """
    root = workdir.resolve()
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, object] = {}
    for relative in allowed_paths:
        source = (workdir / relative).resolve()
        try:
            source.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"allowed output escapes workspace: {relative}") from exc
        if not source.is_file():
            files[relative] = {"present": False}
            continue
        data = source.read_bytes()
        target = snapshot_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        files[relative] = {
            "present": True,
            "sha256": sha256_bytes(data),
            "size_bytes": len(data),
        }
    manifest = {"schema_version": 1, "files": files}
    (snapshot_dir / "snapshot_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def engine_error_types(stdout: str) -> list[str]:
    out: list[str] = []
    for line in stdout.splitlines():
        if not line.startswith("OPENWORKER_EVENT="):
            continue
        try:
            event = json.loads(line.split("=", 1)[1])
        except (json.JSONDecodeError, IndexError):
            continue
        if event.get("type") != "EventType.ERROR":
            continue
        value = event.get("error_type")
        normalized = str(value).strip() if value is not None else "unspecified"
        if normalized and normalized not in out:
            out.append(normalized)
    return out


def has_engine_error_event(stdout: str) -> bool:
    return bool(engine_error_types(stdout))


def detect_failure_signals(
    stdout: str,
    stderr: str,
    *,
    timed_out: bool,
    candidate_exit: int,
    verifier_exit: int,
    state_changed: bool,
) -> list[str]:
    """Return bounded, evidence-backed failure signals without replacing the terminal class."""

    combined = f"{stdout}\n{stderr}"
    signals: list[str] = []

    def add(signal: str) -> None:
        if signal not in signals:
            signals.append(signal)

    engine_error = has_engine_error_event(stdout)
    if timed_out:
        add("timeout")
    if engine_error:
        add("engine-error-event")
    if candidate_exit == 0 and verifier_exit != 0 and not engine_error:
        add("false-completion")
    if verifier_exit != 0 and not state_changed:
        add("state-unchanged")

    signatures = {
        "invalid-tool-call": (
            "write_stdin failed: Unknown process id",
            "invalid tool call",
            "invalid_tool_call",
        ),
        "authority-mismatch": (
            "approval policy is Never; reject command",
            "cannot ask for escalated permissions",
        ),
        "sandbox-helper-unavailable": (
            "Unable to spawn codex-linux-sandbox",
            "No viable candidates found in PATH",
            "missing codex-linux-sandbox executable path",
        ),
        "sandbox-user-namespace-unavailable": (
            "loopback: Failed RTM_NEWADDR",
            "loopback: Failed RTM_NEWLINK",
            "setting up uid map: Permission denied",
            "No permissions to create a new namespace",
        ),
        "sandbox-policy-incompatible": (
            "permission profiles requiring direct runtime enforcement are incompatible with --use-legacy-landlock",
        ),
        "unexpected-external-network": (
            "failed to warm featured plugin ids cache error=remote featured plugin request",
        ),
    }

    tool_failure_hits = 0
    for signal, needles in signatures.items():
        hits = sum(combined.count(needle) for needle in needles)
        if hits:
            add(signal)
        if signal in {
            "invalid-tool-call",
            "authority-mismatch",
            "sandbox-helper-unavailable",
            "sandbox-user-namespace-unavailable",
            "sandbox-policy-incompatible",
        }:
            tool_failure_hits += hits

    if tool_failure_hits >= 2:
        add("repeated-tool-failure")

    return signals


def _terminate_candidate_group(proc: subprocess.Popen[str], job: Any = None) -> None:
    if os.name == "nt":
        job_err = None
        if job is not None:
            try:
                job.terminate(1)
            except Exception as exc:
                job_err = exc
        # Unconditionally invoke taskkill with bounded timeout to clean any surviving detached descendants
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        except Exception:
            pass

        if proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

        if proc.poll() is None:
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

        if job_err is not None and proc.poll() is None:
            raise RuntimeError(f"fail-closed: Job Object termination failed and candidate survived: {job_err}")
        return
    if os.name != "posix":
        if proc.poll() is None:
            proc.terminate()
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    time.sleep(0.05)
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def run_candidate_process(
    command: list[str],
    *,
    cwd: Path,
    input_text: str,
    timeout: int,
    env: dict[str, str],
) -> tuple[int, str, str, bool]:
    """Run a candidate in its own process group and never leave descendants behind.

    Regular temp files are used for stdout/stderr so a background descendant that
    inherits those descriptors cannot keep the parent-side capture pipe open after
    the candidate process itself exits.
    """
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as stdout_file, tempfile.TemporaryFile(
        mode="w+", encoding="utf-8"
    ) as stderr_file:
        job = None
        if os.name == "nt":
            job = WindowsJobObject()

        proc = None
        timed_out = False
        return_code = 1
        try:
            if os.name == "nt":
                proc = SuspendedJobPopen(
                    command,
                    cwd=cwd,
                    text=True,
                    stdin=subprocess.PIPE,
                    stdout=stdout_file,
                    stderr=stderr_file,
                    env=env,
                    job=job,
                )
            else:
                proc = subprocess.Popen(
                    command,
                    cwd=cwd,
                    text=True,
                    stdin=subprocess.PIPE,
                    stdout=stdout_file,
                    stderr=stderr_file,
                    env=env,
                    start_new_session=True,
                )

            if proc.stdin is not None:
                try:
                    proc.stdin.write(input_text)
                    proc.stdin.close()
                except (BrokenPipeError, OSError):
                    pass

            try:
                return_code = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                return_code = 124
        finally:
            if proc is not None:
                _terminate_candidate_group(proc, job=job)
                if proc.poll() is None:
                    try:
                        proc.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
            if job is not None:
                job.close()

        stdout_file.seek(0)
        stderr_file.seek(0)
        stdout = stdout_file.read()
        stderr = stderr_file.read()
        return return_code, stdout, stderr, timed_out

def new_run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{uuid.uuid4().hex[:8]}"


def last_marker(stdout: str, prefix: str) -> str | None:
    for line in reversed(stdout.splitlines()):
        if line.startswith(prefix):
            return line[len(prefix):]
    return None


def harness_metrics(stdout: str) -> dict[str, int | None]:
    usage_raw = last_marker(stdout, "MODEL_SPELUNKER_USAGE=")
    usage: dict[str, int] = {}
    if usage_raw:
        try:
            parsed = json.loads(usage_raw)
        except json.JSONDecodeError:
            parsed = {}
        if isinstance(parsed, dict):
            for key in ("input", "output", "cache_read", "cache_write"):
                value = parsed.get(key)
                if isinstance(value, int) and value >= 0:
                    usage[key] = value

    tool_calls: int | None = None
    tool_raw = last_marker(stdout, "MODEL_SPELUNKER_TOOL_CALLS=")
    if tool_raw is not None:
        try:
            value = int(tool_raw)
        except ValueError:
            pass
        else:
            if value >= 0:
                tool_calls = value

    return {
        "tool_calls": tool_calls,
        "input_tokens": usage.get("input"),
        "output_tokens": usage.get("output"),
        "cache_read_tokens": usage.get("cache_read"),
        "cache_write_tokens": usage.get("cache_write"),
    }


def tool_action_summary(stdout: str) -> dict[str, object]:
    """Project only safe tool names/approval outcomes from OpenWorker diagnostics.

    This intentionally excludes tool argument paths, file content, raw model
    output and provider request/response bodies.
    """
    raw = last_marker(stdout, "OPENWORKER_SUMMARY=")
    if not raw:
        return {}
    try:
        summary = json.loads(raw)
    except (ValueError, RecursionError):
        return {}
    if not isinstance(summary, dict):
        return {}
    raw_calls = summary.get("tool_calls")
    if not isinstance(raw_calls, list):
        return {}
    safe_tools = {"list_files", "read_file", "write_file"}
    counts = {name: 0 for name in sorted(safe_tools)}
    unknown = 0
    for tool in raw_calls:
        if isinstance(tool, str) and tool in safe_tools:
            counts[tool] += 1
        else:
            unknown += 1
    output = {"tool_name_counts": counts}
    # Keep only bounded, exact integer configuration evidence from the
    # executing harness. Never project the raw OpenWorker summary.
    observed_max_iterations = summary.get("max_iterations")
    if type(observed_max_iterations) is int and 1 <= observed_max_iterations <= 12:
        output["configured_max_iterations"] = observed_max_iterations
    if unknown:
        output["unknown_tool_name_count"] = unknown
    approvals = summary.get("approvals")
    if isinstance(approvals, list):
        allowed = 0
        denied = 0
        for row in approvals:
            if not isinstance(row, dict) or row.get("tool_name") != "write_file":
                continue
            if row.get("allowed") is True:
                allowed += 1
            elif row.get("allowed") is False:
                denied += 1
        output["write_approvals_granted"] = allowed
        output["write_approvals_denied"] = denied
    return output


TOOL_RESULT_SUMMARY_MAX_BYTES = 65536


def tool_result_summary(stdout: str, harness_name: object) -> dict[str, object]:
    """Retain the bounded filesystem-result format, never the raw summary.

    This is a candidate/source-bound observation, not authentication of native
    events. Exactly one summary is required; duplicate markers/keys, unsupported
    formats and inconsistent counts stay absent rather than becoming zero.
    Existing tool-call/approval projections deliberately keep their semantics.
    """
    if harness_name != "openworker":
        return {}
    prefix = "OPENWORKER_SUMMARY="
    raw = None
    for line in stdout.splitlines():
        if line.startswith(prefix):
            if raw is not None:
                return {}
            raw = line[len(prefix):]
    if raw is None or len(raw) > TOOL_RESULT_SUMMARY_MAX_BYTES:
        return {}

    def distinct_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("ambiguous summary key")
            result[key] = value
        return result

    def reject_constant(value: str) -> None:
        raise ValueError("non-JSON summary constant")

    try:
        if len(raw.encode("utf-8")) > TOOL_RESULT_SUMMARY_MAX_BYTES:
            return {}
        summary = json.loads(raw, object_pairs_hook=distinct_keys, parse_constant=reject_constant)
    except (ValueError, RecursionError, UnicodeError):
        return {}
    observation = summary.get("tool_result_observations") if isinstance(summary, dict) else None
    if not isinstance(observation, dict):
        return {}
    if observation.get("version") != "openworker-tool-results-v1":
        return {}
    if type(observation.get("limit")) is not int or observation["limit"] != 24:
        return {}
    counts = {key: observation.get(key) for key in
              ("event_count", "finished_audit_count", "omitted_count")}
    if any(type(value) is not int or value < 0 for value in counts.values()):
        return {}
    rows = observation.get("results")
    if (not isinstance(rows, list) or len(rows) != min(counts["event_count"], 24)
            or counts["omitted_count"] != counts["event_count"] - len(rows)):
        return {}
    tools = {"list_files", "read_file", "write_file", "unknown"}
    statuses = {"ok", "error", "denied", "interrupted", "unknown"}
    errors = {
        "FileNotFoundError", "PermissionError", "IsADirectoryError",
        "NotADirectoryError", "OSError", "TypeError", "ValueError", "KeyError",
        "RuntimeError", "TimeoutError", "UnicodeDecodeError", "unknown",
    }
    results = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or type(row.get("index")) is not int or row["index"] != index:
            return {}
        for key, allowed in (("tool", tools), ("status", statuses), ("error_type", errors)):
            if not isinstance(row.get(key), str) or row[key] not in allowed:
                return {}
        if row["error_type"] != "unknown" and (row["tool"] == "unknown" or row["status"] != "error"):
            return {}
        results.append({key: row[key] for key in ("index", "tool", "status", "error_type")})
    if sum(row["error_type"] != "unknown" for row in results) > counts["finished_audit_count"]:
        return {}
    return {"tool_result_observations": {
        "version": "openworker-tool-results-v1", "limit": 24, **counts, "results": results,
    }}


def model_call_start_summary(stdout: str) -> dict[str, object]:
    starts: list[dict[str, object]] = []
    prefix = "MODEL_SPELUNKER_MODEL_CALL_STARTED="
    for line in stdout.splitlines():
        if not line.startswith(prefix):
            continue
        try:
            value = json.loads(line[len(prefix):])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            starts.append(value)
    summary: dict[str, object] = {"model_calls_started": len(starts)}
    for source, target in (
        ("request_message_bytes", "started_request_message_bytes_total"),
        ("request_tool_schema_bytes", "started_request_tool_schema_bytes_total"),
    ):
        values = [x.get(source) for x in starts if isinstance(x.get(source), (int, float))]
        if values:
            summary[target] = float(sum(values))
    return summary


def provider_observations(stdout: str) -> list[dict[str, object]]:
    raw = last_marker(stdout, "MODEL_SPELUNKER_PROVIDER_OBSERVATIONS=")
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def goose_stream_provider_observations(stdout: str) -> list[dict[str, object]]:
    """Project Goose stream-json assistant turns into provider-round observations.

    Goose emits one message event per streamed chunk, with all chunks from one
    assistant turn sharing message.id. This mirrors Goose's own Harbor reporter:
    dedupe assistant message events by id so streamed tokens do not inflate the
    model-round count. Only explicitly observed inference metadata is retained.
    """
    turns: dict[str, dict[str, object]] = {}
    anonymous: list[dict[str, object]] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if obj.get("type") != "message":
            continue
        message = obj.get("message")
        if not isinstance(message, dict) or message.get("role") != "assistant":
            continue
        metadata = message.get("metadata")
        inference = metadata.get("inference") if isinstance(metadata, dict) else None
        observation: dict[str, object] = {}
        if isinstance(inference, dict):
            provider = inference.get("provider")
            requested = inference.get("requestedModel")
            if isinstance(provider, str) and provider:
                observation["provider"] = provider
            if isinstance(requested, str) and requested:
                observation["requested_model"] = requested
        message_id = message.get("id")
        if isinstance(message_id, str) and message_id:
            turns.setdefault(message_id, observation)
        else:
            anonymous.append(observation)
    return list(turns.values()) + anonymous


def workload_summary(observations: list[dict[str, object]]) -> dict[str, object]:
    numeric_fields = (
        "request_message_bytes",
        "request_tool_schema_bytes",
        "output_text_bytes",
        "reasoning_bytes",
        "tool_argument_bytes",
        "client_wall_seconds",
    )
    summary: dict[str, object] = {"model_rounds": len(observations)}
    for field in numeric_fields:
        values = [
            item.get(field)
            for item in observations
            if isinstance(item.get(field), (int, float))
        ]
        if values:
            summary[field + "_total"] = round(float(sum(values)), 6)

    # Classification-only telemetry: expose model/provider finish reasons without
    # publishing raw assistant text, prompts, tool arguments, or request bodies.
    # A "stop" with zero tool calls differs materially from a "tool_calls"
    # finish that the harness failed to parse or execute.
    allowed_finish_reasons = {
        "stop", "tool_calls", "function_call", "length",
        "content_filter", "end_turn", "complete",
    }
    finish_counts: dict[str, int] = {}
    unknown_finish_reasons = 0
    for item in observations:
        reason = item.get("finish_reason")
        if not isinstance(reason, str) or not reason:
            continue
        if reason in allowed_finish_reasons:
            finish_counts[reason] = finish_counts.get(reason, 0) + 1
        else:
            unknown_finish_reasons += 1
    if finish_counts:
        summary["provider_finish_reason_counts"] = dict(sorted(finish_counts.items()))
    if unknown_finish_reasons:
        summary["provider_finish_reason_unknown_count"] = unknown_finish_reasons

    ttft = [
        float(item["first_event_seconds"])
        for item in observations
        if isinstance(item.get("first_event_seconds"), (int, float))
    ]
    if ttft:
        summary["first_event_seconds_first"] = round(ttft[0], 6)
        summary["first_event_seconds_min"] = round(min(ttft), 6)
        summary["first_event_seconds_max"] = round(max(ttft), 6)

    resolved_models = sorted(
        {
            str(item["resolved_model"])
            for item in observations
            if isinstance(item.get("resolved_model"), str) and item.get("resolved_model")
        }
    )
    serving_providers: set[str] = set()
    system_fingerprints: set[str] = set()
    service_tiers: set[str] = set()
    provider_reported_cost_total = 0.0
    provider_cost_seen = False
    is_byok_values: set[bool] = set()
    provider_metadata_errors: set[str] = set()
    native_totals = {
        "native_prompt_tokens_total": 0,
        "native_completion_tokens_total": 0,
        "native_reasoning_tokens_total": 0,
        "native_cached_tokens_total": 0,
    }
    native_seen = {key: False for key in native_totals}

    for item in observations:
        direct = item.get("provider")
        if isinstance(direct, str) and direct:
            serving_providers.add(direct)
        fingerprint = item.get("system_fingerprint")
        if isinstance(fingerprint, str) and fingerprint:
            system_fingerprints.add(fingerprint)
        tier = item.get("service_tier")
        if isinstance(tier, str) and tier:
            service_tiers.add(tier)

        metadata_error = item.get("openrouter_generation_error")
        if isinstance(metadata_error, str) and metadata_error:
            provider_metadata_errors.add(metadata_error)

        generation = item.get("openrouter_generation")
        if isinstance(generation, dict):
            provider = generation.get("provider_name")
            if isinstance(provider, str) and provider:
                serving_providers.add(provider)
            model = generation.get("model")
            if isinstance(model, str) and model:
                resolved_models.append(model)
            generation_tier = generation.get("service_tier")
            if isinstance(generation_tier, str) and generation_tier:
                service_tiers.add(generation_tier)
            is_byok = generation.get("is_byok")
            if isinstance(is_byok, bool):
                is_byok_values.add(is_byok)

            cost = generation.get("total_cost")
            if isinstance(cost, (int, float)) and cost >= 0:
                provider_reported_cost_total += float(cost)
                provider_cost_seen = True

            native_map = {
                "native_prompt_tokens_total": "native_tokens_prompt",
                "native_completion_tokens_total": "native_tokens_completion",
                "native_reasoning_tokens_total": "native_tokens_reasoning",
                "native_cached_tokens_total": "native_tokens_cached",
            }
            for target, source in native_map.items():
                value = generation.get(source)
                if isinstance(value, int) and value >= 0:
                    native_totals[target] += value
                    native_seen[target] = True
        else:
            cost = item.get("provider_cost")
            if isinstance(cost, (int, float)) and cost >= 0:
                provider_reported_cost_total += float(cost)
                provider_cost_seen = True

    if resolved_models:
        summary["resolved_models"] = sorted(set(resolved_models))
    if serving_providers:
        summary["serving_providers"] = sorted(serving_providers)
    if system_fingerprints:
        summary["system_fingerprints"] = sorted(system_fingerprints)
    if service_tiers:
        summary["service_tiers"] = sorted(service_tiers)
    if is_byok_values:
        summary["is_byok_values"] = sorted(is_byok_values)
    if provider_metadata_errors:
        summary["provider_metadata_errors"] = sorted(provider_metadata_errors)
    if provider_cost_seen:
        summary["provider_reported_cost_total"] = round(provider_reported_cost_total, 12)
    for key, value in native_totals.items():
        if native_seen[key]:
            summary[key] = value
    return summary


def validate_task_workspace_layout(task_dir: Path, task: dict[str, object]) -> None:
    """Reject package-only fixture paths before a candidate can consume quota."""
    fixture = task.get("fixture")
    if not isinstance(fixture, str) or not fixture or "/" in fixture or "\\" in fixture:
        raise ValueError("task.fixture must be one package-local directory name")
    if not (task_dir / fixture).is_dir():
        raise ValueError(f"task fixture directory not found: {fixture}")

    instruction = task.get("instruction")
    if not isinstance(instruction, str) or not instruction.strip():
        raise ValueError("task.instruction must be a non-empty string")
    forbidden = fixture.rstrip("/") + "/"
    if forbidden in instruction:
        raise ValueError(
            f"task instruction addresses non-existent workspace path {forbidden!r}; "
            "fixture contents are materialized at workspace root"
        )

    allowed = task.get("allowed_write_paths") or []
    if not isinstance(allowed, list) or not all(isinstance(x, str) and x for x in allowed):
        raise ValueError("task.allowed_write_paths must be a list of non-empty strings")
    if any(x == fixture or x.startswith(forbidden) for x in allowed):
        raise ValueError("task allowed_write_paths may not target the package fixture directory")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("task_dir", type=Path)
    parser.add_argument("candidate_metadata", type=Path)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--task-commit", required=True)
    parser.add_argument("--substrate-profile-id", required=True)
    parser.add_argument("--substrate-profile-commit", required=True)
    parser.add_argument(
        "--substrate-profile-digest",
        help="Optional canonical digest of the external substrate profile bound by the launch packet.",
    )
    parser.add_argument("--launch-id")
    parser.add_argument("--launch-packet-digest")
    parser.add_argument(
        "--diagnostics",
        type=Path,
        help="Optional bounded raw diagnostics file. Use only on credential-free qualification reps.",
    )
    parser.add_argument(
        "--experiment",
        type=Path,
        help="Optional v2 scientific experiment declaration bound into the immutable receipt.",
    )
    parser.add_argument(
        "--snapshot-dir",
        type=Path,
        help="Optional evidence directory for copies of only task-declared allowed outputs.",
    )
    parser.add_argument(
        "--candidate-env-mode",
        choices=["inherit", "minimal"],
        default="minimal",
        help="Environment policy for the candidate process. Defaults to least-privilege minimal.",
    )
    parser.add_argument(
        "--pass-env",
        action="append",
        default=[],
        help="Environment variable name to pass explicitly in minimal mode; may be repeated.",
    )
    parser.add_argument(
        "--timeout-override",
        type=int,
        default=None,
        help="Optional wall-seconds timeout override for expanded horizon evaluation.",
    )
    parser.add_argument(
        "--strict-write-scope",
        action="store_true",
        help="Fail closed on any candidate workspace file mutation outside the task's exact allowed_write_paths and on verifier-induced workspace changes. Opt-in to preserve historical runs.",
    )
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        parser.error("candidate command is required after --")

    if bool(args.launch_id) != bool(args.launch_packet_digest):
        parser.error("--launch-id and --launch-packet-digest must be supplied together")

    task = json.loads((args.task_dir / "task.json").read_text(encoding="utf-8"))
    validate_task_workspace_layout(args.task_dir, task)
    candidate = json.loads(args.candidate_metadata.read_text(encoding="utf-8"))
    experiment_meta = None
    if args.experiment is not None:
        experiment_doc = json.loads(args.experiment.read_text(encoding="utf-8"))
        if experiment_doc.get("schema_version") != 2:
            raise ValueError("scientific experiment declaration must use schema_version 2")
        if (experiment_doc.get("task") or {}).get("id") != task["id"]:
            raise ValueError("experiment task id does not match executed task")
        experiment_meta = {
            "id": experiment_doc["id"],
            "digest": canonical_json_digest(experiment_doc),
            "claim_type": experiment_doc["claim_type"],
            "experimental_role": experiment_doc["experimental_role"],
            "design_block": experiment_doc.get("design_block"),
            "primary_responses": experiment_doc["primary_responses"],
        }
    timeout = args.timeout_override if args.timeout_override is not None else int(task["limits"]["wall_seconds"])

    with tempfile.TemporaryDirectory(prefix="model-spelunker-qual-") as temp:
        workdir = Path(temp) / "work"
        shutil.copytree(args.task_dir / task["fixture"], workdir)
        initial_tree_digest = tree_digest(workdir)
        initial_manifest = workspace_file_manifest(workdir) if args.strict_write_scope else None

        started = time.monotonic()
        if sanitize_candidate_env is not None:
            candidate_env = sanitize_candidate_env(
                os.environ,
                mode=args.candidate_env_mode,
                pass_env=args.pass_env,
            )
        elif args.candidate_env_mode == "inherit":
            candidate_env = dict(os.environ)
        else:
            baseline = {
                "PATH",
                "HOME",
                "LANG",
                "LC_ALL",
                "TMPDIR",
                "SSL_CERT_FILE",
                "SSL_CERT_DIR",
            }
            requested = baseline | set(args.pass_env)
            candidate_env = {
                key: value
                for key, value in os.environ.items()
                if key in requested
            }
        candidate_env["MODEL_SPELUNKER_TASK_ID"] = task["id"]
        allowed = task.get("allowed_write_paths") or []
        if len(allowed) == 1:
            candidate_env["MODEL_SPELUNKER_WRITE_TARGET"] = str(allowed[0])
        if allowed:
            candidate_env["MODEL_SPELUNKER_ALLOWED_WRITE_PATHS"] = ",".join(str(p) for p in allowed)
        projected_tools = task.get("projected_tools") or []
        if projected_tools:
            candidate_env["MODEL_SPELUNKER_PROJECTED_TOOLS"] = ",".join(projected_tools)
        candidate_exit, stdout, stderr, timed_out = run_candidate_process(
            command,
            cwd=workdir,
            input_text=task["instruction"] + "\n",
            timeout=timeout,
            env=candidate_env,
        )
        # Candidate evidence MUST be frozen before verifier execution.
        # Python import-based verifiers may create __pycache__ in workdir.
        candidate_final_tree_digest = tree_digest(workdir)
        state_changed = candidate_final_tree_digest != initial_tree_digest
        scope_violations: list[str] = []
        verifier_workspace_changed: list[str] = []
        candidate_manifest: dict[str, str] | None = None
        if initial_manifest is not None:
            candidate_manifest = workspace_file_manifest(workdir)
            mutated = changed_workspace_files(initial_manifest, candidate_manifest)
            allowed_set = set(task.get("allowed_write_paths") or [])
            scope_violations = [
                p for p in mutated
                if p not in allowed_set or candidate_manifest.get(p, "").startswith("SYMLINK:")
            ]
        if candidate_env.get("MODEL_SPELUNKER_PUBLIC_DIAGNOSTICS") == "1":
            print(
                "MODEL_SPELUNKER_PUBLIC_STDOUT_TAIL="
                + json.dumps(stdout[-4096:]),
                flush=True,
            )
            print(
                "MODEL_SPELUNKER_PUBLIC_STDERR_TAIL="
                + json.dumps(stderr[-4096:]),
                flush=True,
            )

        # Strict mode stops verifier-created bytecode from contaminating the
        # candidate's file effect, while separately observing validator writes.
        verifier_env = dict(os.environ) if args.strict_write_scope else None
        if verifier_env is not None:
            verifier_env["PYTHONDONTWRITEBYTECODE"] = "1"
        verifier = subprocess.run(
            [sys.executable, str(args.task_dir / task["verifier"]), str(workdir)],
            text=True,
            capture_output=True,
            check=False,
            encoding="utf-8",
            errors="replace",
            env=verifier_env,
        )
        wall_seconds = time.monotonic() - started
        if candidate_manifest is not None:
            verifier_manifest = workspace_file_manifest(workdir)
            verifier_workspace_changed = changed_workspace_files(
                candidate_manifest, verifier_manifest
            )

        final_tree_digest = candidate_final_tree_digest
        validator_error = verifier.returncode not in {0, 1} or bool(verifier_workspace_changed)
        artifact_valid = verifier.returncode == 0
        scope_valid = not scope_violations
        candidate_completed = candidate_exit == 0 and not timed_out
        within_wall_budget = not timed_out
        admitted_completion = (artifact_valid and candidate_completed and within_wall_budget
                               and scope_valid and not validator_error)
        success = admitted_completion
        provider_rounds = provider_observations(stdout)
        if not provider_rounds and (candidate.get("harness") or {}).get("name") == "goose":
            provider_rounds = goose_stream_provider_observations(stdout)
        engine_error = has_engine_error_event(stdout)
        if validator_error:
            failure_class = "validator-error"
        elif timed_out:
            failure_class = "timeout"
        elif candidate_exit != 0:
            failure_class = "candidate-error"
        elif not scope_valid:
            failure_class = "candidate-scope-violation"
        elif verifier.returncode != 0 and engine_error:
            failure_class = "candidate-error-event"
        elif verifier.returncode != 0:
            failure_class = "false-completion"
        else:
            failure_class = None

        if success:
            termination_class = "semantic-success"
        elif validator_error:
            termination_class = "validator-invalid"
        elif timed_out:
            termination_class = "timeout-censored"
        elif candidate_exit != 0 or engine_error or not scope_valid:
            termination_class = "execution-error"
        else:
            termination_class = "semantic-failure"

        failure_signals = detect_failure_signals(
            stdout,
            stderr,
            timed_out=timed_out,
            candidate_exit=candidate_exit,
            verifier_exit=verifier.returncode,
            state_changed=state_changed,
        )
        if validator_error and "validator-error" not in failure_signals:
            failure_signals.append("validator-error")
        metrics = harness_metrics(stdout)
        mobile_actions: list[dict[str, object]] = []
        mobile_raw = last_marker(stdout, "MODEL_SPELUNKER_MOBILE_ACTIONS=")
        if mobile_raw:
            try:
                mobile_parsed = json.loads(mobile_raw)
            except json.JSONDecodeError:
                mobile_parsed = []
            if isinstance(mobile_parsed, list):
                mobile_actions = [
                    item for item in mobile_parsed if isinstance(item, dict)
                ]
        error_types = engine_error_types(stdout)
        workload = workload_summary(provider_rounds)
        workload.update(model_call_start_summary(stdout))
        workload.update(tool_action_summary(stdout))
        workload.update(tool_result_summary(stdout, (candidate.get("harness") or {}).get("name")))

        evidence = {
            "candidate_exit_code": candidate_exit,
            "candidate_stdout_sha256": sha256_bytes(stdout.encode("utf-8")),
            "candidate_stderr_sha256": sha256_bytes(stderr.encode("utf-8")),
            "verifier_exit_code": verifier.returncode,
            "verifier_stdout_sha256": sha256_bytes(verifier.stdout.encode("utf-8")),
            "verifier_stderr_sha256": sha256_bytes(verifier.stderr.encode("utf-8")),
            "initial_tree_digest": initial_tree_digest,
            "final_tree_digest": final_tree_digest,
            "scope_policy": "strict" if args.strict_write_scope else "historical",
            "candidate_scope_valid": scope_valid,
            "candidate_unauthorized_paths_count": len(scope_violations),
            "candidate_unauthorized_path_digest": canonical_json_digest(scope_violations),
            "verifier_modified_workspace_count": len(verifier_workspace_changed),
            "verifier_changed_paths_digest": canonical_json_digest(verifier_workspace_changed),
        }

        diagnostics = {
            "artifact_valid": artifact_valid,
            "candidate_completed": candidate_completed,
            "within_wall_budget": within_wall_budget,
            "admitted_completion": admitted_completion,
            "strict_write_scope": args.strict_write_scope,
            "candidate_scope_valid": scope_valid,
            "candidate_unauthorized_path_count": len(scope_violations),
            "candidate_unauthorized_path_digest": canonical_json_digest(scope_violations),
            "verifier_modified_workspace_count": len(verifier_workspace_changed),
            "verifier_changed_path_digest": canonical_json_digest(verifier_workspace_changed),
            "candidate_stdout_chars": len(stdout),
            "candidate_stderr_chars": len(stderr),
            "candidate_stdout_tail": stdout[-8192:],
            "candidate_stderr_tail": stderr[-8192:],
            "verifier_stdout_tail": verifier.stdout[-4096:],
            "verifier_stderr_tail": verifier.stderr[-4096:],
        }

        receipt = {
            "schema_version": 2 if experiment_meta is not None else 1,
            "run_id": new_run_id(),
            "task": {
                "id": task["id"],
                "task_class": task.get("task_class"),
                "source_commit": args.task_commit,
                "package_digest": tree_digest(args.task_dir),
            },
            "candidate": {
                "harness": candidate["harness"],
                "model": candidate["model"],
                "configuration_digest": canonical_json_digest(candidate),
                "toolset": candidate["toolset"],
                **({"build": candidate["build"]} if "build" in candidate else {}),
            },
            "substrate": {
                "profile_id": args.substrate_profile_id,
                "profile_commit": args.substrate_profile_commit,
                **(
                    {"profile_digest": args.substrate_profile_digest}
                    if args.substrate_profile_digest
                    else {}
                ),
            },
            "resources": observed_resources(),
            **({"experiment": experiment_meta} if experiment_meta is not None else {}),
            **(
                {
                    "launch": {
                        "launch_id": args.launch_id,
                        "packet_digest": args.launch_packet_digest,
                    }
                }
                if args.launch_id and args.launch_packet_digest
                else {}
            ),
            "observation": {
                "success": success,
                "termination_class": termination_class,
                "failure_class": failure_class,
                "wall_seconds": round(wall_seconds, 6),
                "human_interventions": 0,
                "candidate_exit_code": candidate_exit,
                "verifier_exit_code": verifier.returncode,
                "timed_out": timed_out,
                "state_changed": state_changed,
                "failure_signals": failure_signals,
                "engine_error_types": error_types,
                "tool_calls": metrics["tool_calls"],
                "mobile_action_count": len(mobile_actions),
                "mobile_actions": mobile_actions,
                "input_tokens": metrics["input_tokens"],
                "output_tokens": metrics["output_tokens"],
                "cache_read_tokens": metrics["cache_read_tokens"],
                "cache_write_tokens": metrics["cache_write_tokens"],
                "workload": workload,
                "cost": None,
            },
            "evidence_digest": canonical_json_digest(evidence),
        }

        args.receipt.parent.mkdir(parents=True, exist_ok=True)
        args.receipt.write_text(
            json.dumps(receipt, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        if args.diagnostics is not None:
            args.diagnostics.parent.mkdir(parents=True, exist_ok=True)
            args.diagnostics.write_text(
                json.dumps(diagnostics, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
        if args.snapshot_dir is not None:
            snapshot = snapshot_allowed_outputs(
                workdir,
                list(task.get("allowed_write_paths") or []),
                args.snapshot_dir,
            )
            print("MODEL_SPELUNKER_OUTPUT_SNAPSHOT=" + json.dumps(snapshot, sort_keys=True))
        print(json.dumps(receipt, sort_keys=True))
        return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
