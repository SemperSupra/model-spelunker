#!/usr/bin/env python3
"""Bounded public probe: explicit typed request -> existing verified operation.

This outer entrypoint does not start Qwen or another agent harness. It is not a
native hook and makes no model-call observation claim. An external process and
network observer must establish the no-dispatch property for the tested run.
The domain operations and verification are reused unchanged from public R5.
"""
import json
import sys

from hostroute import canon, digest, mint, consume

MAX_INPUT_BYTES = 16384


def unique_object(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


def reject_constant(value):
    raise ValueError("non-finite JSON constant")


def run(raw):
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError("request too large")
    request = json.loads(raw, object_pairs_hook=unique_object,
                         parse_constant=reject_constant)
    if not isinstance(request, dict) or set(request) != {"task_id", "call"}:
        raise ValueError("request shape")
    if not isinstance(request["task_id"], str):
        raise ValueError("task identity")
    call = request["call"]
    if not isinstance(call, dict) or set(call) != {"function"}:
        raise ValueError("call shape")
    function = call["function"]
    if not isinstance(function, dict) or set(function) != {"name", "arguments"}:
        raise ValueError("function shape")
    request_sha = digest(request)
    envelope = mint(request["task_id"], request_sha, call, "direct_control")
    result = consume(envelope, request["task_id"], request_sha, call, "direct_control")
    return {
        "status": "RESULT",
        "entrypoint_kind": "deterministic_outer",
        "harness_started": False,
        "model_final_verdict": "NOT_RUN",
        "request_sha256": request_sha,
        "envelope": envelope,
        "result": result,
    }


def main():
    try:
        result = run(sys.stdin.buffer.read(MAX_INPUT_BYTES + 1))
    except (ValueError, TypeError, KeyError) as exc:
        print(canon({"status": "REJECTED", "entrypoint_kind": "deterministic_outer",
                     "harness_started": False, "model_final_verdict": "NOT_RUN",
                     "reason": str(exc)}))
        return 2
    print(canon(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
