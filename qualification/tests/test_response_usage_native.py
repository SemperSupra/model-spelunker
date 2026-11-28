#!/usr/bin/env python3
"""Normalized response usage at the admitted native provider boundary.

Responses are finite scripted inputs, not model inference. The actual native
provider types and normalization remain source-bound; no coworker replacement
modules are installed. Complete HTTP/SSE/CLI coverage lives in the companion
loopback fixture. These observations cannot establish provider wire presence,
billing, or complete consumed-token totals.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import importlib.util
import inspect
import io
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "qualification/adapters"))
parser = argparse.ArgumentParser(add_help=False)
parser.add_argument("--require-native", action="store_true")
parser.add_argument("--receipt", type=Path)
OPTIONS, TEST_ARGS = parser.parse_known_args()
NATIVE_AVAILABLE = importlib.util.find_spec("coworker") is not None
if OPTIONS.require_native and not NATIVE_AVAILABLE:
    raise SystemExit("Response-usage qualification requires the admitted OpenWorker artifact")
if NATIVE_AVAILABLE:
    from coworker.engine import TurnEngine
    from coworker.providers.base import (
        AssistantTurn, ModelCapabilities, ProviderClient, StreamChunk, TokenUsage, ToolCall,
    )
    from coworker.providers.openai_provider import OpenAIProvider, _usage_from
    import openworker_projected as ow
    from tool_repeat_limit import ToolRepeatLimit, ToolRepeatLimitError


HARNESS_SOURCE = "5bc10d928e0b64aae74313349a3b17bd19643ae2"
EXPECTED_BLOBS = {
    "engine": "e492443c42a646ddfd86b36e9732b1e6c76042bf",
    "provider": "3e7ca306b3926dd9538730157926ceae5c004e17",
    "base": "93ec660b0960fe317654ac63a15fe38e4188510f",
}
CANARY = "PRIVATE_RESPONSE_USAGE_CANARY_2b6e"
TOOLS = [{"type": "function", "function": {
    "name": "write_file", "parameters": {"type": "object"},
}}]


def source_identity(cls):
    raw = Path(inspect.getsourcefile(cls)).read_bytes()
    return {"git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest(),
            "sha256": hashlib.sha256(raw).hexdigest()}


class ScriptedProvider(ProviderClient if NATIVE_AVAILABLE else object):
    """Only the response source is scripted; adapter/native types are real."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def capabilities(self, model):
        return ModelCapabilities(parallel_tool_calls=False)

    def _next(self, mode, kwargs):
        self.requests.append((mode, copy.deepcopy(kwargs)))
        if not self.responses:
            raise AssertionError("scripted response budget exceeded")
        return self.responses.pop(0)

    def complete(self, **kwargs):
        return self._next("complete", kwargs)

    def stream(self, **kwargs):
        response = self._next("stream", kwargs)
        if isinstance(response, list):
            for chunk in response:
                if isinstance(chunk, Exception):
                    raise chunk
                yield chunk
        else:
            yield StreamChunk(turn=response)


@unittest.skipUnless(NATIVE_AVAILABLE, "admitted OpenWorker artifact not installed")
class NativeResponseUsageTests(unittest.TestCase):
    observations = {}
    native_identity = {}

    @classmethod
    def setUpClass(cls):
        for name, native in (("engine", TurnEngine), ("provider", OpenAIProvider), ("base", TokenUsage)):
            identity = source_identity(native)
            if identity["git_blob"] != EXPECTED_BLOBS[name]:
                raise AssertionError("unqualified native source: " + name)
            cls.native_identity[name] = identity

    def setUp(self):
        self.output = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.output))

    @staticmethod
    def response(*, usage=None, arguments=None, tool=False):
        calls = [ToolCall(id="scripted-usage", name="write_file",
                          arguments={"path": "value.txt", "content": CANARY}
                          if arguments is None else arguments)] if tool else []
        return AssistantTurn(text=None if tool else "Synthetic complete.", tool_calls=calls,
                             finish_reason="tool_calls" if tool else "stop", usage=usage)

    @staticmethod
    def invoke(provider, mode="complete"):
        args = {"model": "synthetic:response-usage", "messages": [], "tools": TOOLS}
        if mode == "complete":
            return provider.complete(**args)
        return list(provider.stream(**args))

    def provider(self, responses, *, repeat_limit=0):
        delegate = ScriptedProvider(responses)
        provider = ow.CapabilityEnforcingProvider(
            delegate, repeat_limit=ToolRepeatLimit(repeat_limit, {"write_file"}))
        return provider, delegate

    def snapshot(self, provider, name):
        observation = provider.response_usage.snapshot()
        self.assertEqual(observation["usage_source"], "native-normalized")
        self.assertEqual(observation["wire_field_presence"], "unknown")
        self.assertEqual(observation["provider_consumption_total"], "not-established")
        self.assertEqual(observation["started_call_count"], provider.model_calls_started)
        self.assertEqual(observation["finalization_event_count"],
                         sum(row["finalization_count"] for row in observation["calls"])
                         + observation["omitted_finalization_count"]
                         + observation["unbound_finalization_count"])
        self.assertNotIn(CANARY, json.dumps(observation))
        self.observations[name] = observation
        return observation

    def test_complete_and_stream_retain_one_observation_per_started_call(self):
        response = self.response(usage=TokenUsage(input=11, output=7))
        provider, delegate = self.provider([response, copy.deepcopy(response)])
        self.assertIs(self.invoke(provider), response)
        streamed = self.invoke(provider, "stream")
        self.assertEqual(streamed[-1].turn.usage, response.usage)
        observation = self.snapshot(provider, "complete-and-stream")
        self.assertEqual(len(delegate.requests), 2)
        self.assertEqual(observation["calls"], [
            {"call_index": i, "finalization_count": 1, "usage_state": "observed",
             "normalized_usage": {"input": 11, "output": 7, "cache_read": 0, "cache_write": 0}}
            for i in (1, 2)])

    def test_refused_third_response_is_retained_before_repeat_policy(self):
        provider, delegate = self.provider([
            self.response(usage=TokenUsage(input=11, output=7), tool=True) for _ in range(3)
        ], repeat_limit=2)
        self.invoke(provider)
        self.invoke(provider, "stream")
        with self.assertRaisesRegex(ToolRepeatLimitError, "^REPEAT_LIMIT_EXCEEDED$"):
            self.invoke(provider, "stream")
        observation = self.snapshot(provider, "third-response-refused")
        self.assertEqual(len(delegate.requests), 3)
        self.assertEqual(observation["finalization_event_count"], 3)
        self.assertEqual([row["usage_state"] for row in observation["calls"]], ["observed"] * 3)
        self.assertEqual([row["normalized_usage"]["input"] for row in observation["calls"]], [11] * 3)
        # The gate remains closed: observation cannot create another model call.
        with self.assertRaises(ToolRepeatLimitError):
            self.invoke(provider)
        self.assertEqual(provider.response_usage.snapshot(), observation)
        self.assertEqual(len(delegate.requests), 3)

    def test_usage_survives_invalid_arguments_refusal(self):
        provider, _ = self.provider([
            self.response(usage=TokenUsage(input=13, output=9),
                          arguments={"invalid": {CANARY}}, tool=True)
        ], repeat_limit=2)
        with self.assertRaisesRegex(ToolRepeatLimitError, "^REPEAT_LIMIT_INVALID_ARGUMENTS$"):
            self.invoke(provider, "stream")
        observation = self.snapshot(provider, "invalid-arguments-refused")
        self.assertEqual(observation["calls"][0]["normalized_usage"],
                         {"input": 13, "output": 9, "cache_read": 0, "cache_write": 0})
        self.assertEqual(provider.provider_observations, [])

    def test_missing_usage_has_no_invented_normalized_zero(self):
        provider, _ = self.provider([self.response(usage=None)])
        self.invoke(provider, "stream")
        observation = self.snapshot(provider, "missing-usage")
        self.assertEqual(observation["calls"], [
            {"call_index": 1, "finalization_count": 1, "usage_state": "missing"}])

    def test_duplicate_stream_finalization_invalidates_usage_without_adding_calls(self):
        first = self.response(usage=TokenUsage(input=11, output=7))
        second = self.response(usage=TokenUsage(input=999, output=999))
        provider, delegate = self.provider([[StreamChunk(turn=first), StreamChunk(turn=second)]])
        self.invoke(provider, "stream")
        observation = self.snapshot(provider, "duplicate-finalization")
        self.assertEqual(len(delegate.requests), 1)
        self.assertEqual(observation["calls"], [
            {"call_index": 1, "finalization_count": 2, "usage_state": "ambiguous"}])
        self.assertEqual(observation["finalization_event_count"], 2)

    def test_interrupted_stream_preserves_unfinished_call(self):
        provider, _ = self.provider([[StreamChunk(text_delta=CANARY), RuntimeError("scripted interruption")]])
        with self.assertRaisesRegex(RuntimeError, "^scripted interruption$"):
            self.invoke(provider, "stream")
        observation = self.snapshot(provider, "interrupted-stream")
        self.assertEqual(observation["calls"], [
            {"call_index": 1, "finalization_count": 0, "usage_state": "unfinished"}])

    def test_stream_without_final_turn_preserves_unfinished_call(self):
        provider, _ = self.provider([[StreamChunk(text_delta=CANARY)]])
        self.invoke(provider, "stream")
        observation = self.snapshot(provider, "stream-no-final-turn")
        self.assertEqual(observation["calls"][0]["usage_state"], "unfinished")
        self.assertEqual(observation["finalization_event_count"], 0)

    def test_interleaved_starts_keep_captured_local_call_identity(self):
        first = self.response(usage=TokenUsage(input=11, output=7))
        second = self.response(usage=TokenUsage(input=17, output=3))
        provider, _ = self.provider([[StreamChunk(text_delta="fragment"), StreamChunk(turn=first)], second])
        stream = provider.stream(model="synthetic:response-usage", messages=[], tools=TOOLS)
        next(stream)
        self.invoke(provider)
        list(stream)
        observation = self.snapshot(provider, "interleaved-finalization-order")
        self.assertEqual([row["call_index"] for row in observation["calls"]], [1, 2])
        self.assertEqual([row["normalized_usage"]["input"] for row in observation["calls"]], [11, 17])
        self.assertEqual([row["finalization_count"] for row in observation["calls"]], [1, 1])

    def test_actual_provider_normalization_keeps_cache_and_unknown_presence_explicit(self):
        cached = _usage_from(SimpleNamespace(prompt_tokens=11, completion_tokens=7,
                                             prompt_tokens_details=SimpleNamespace(cached_tokens=4)))
        absent_fields = _usage_from(SimpleNamespace())
        self.assertIsNone(_usage_from(None))
        provider, _ = self.provider([self.response(usage=cached), self.response(usage=absent_fields)])
        self.invoke(provider)
        self.invoke(provider, "stream")
        observation = self.snapshot(provider, "native-normalization-and-default-zeros")
        self.assertEqual(observation["calls"][0]["normalized_usage"],
                         {"input": 7, "output": 7, "cache_read": 4, "cache_write": 0})
        self.assertEqual(observation["calls"][1]["normalized_usage"],
                         {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0})
        self.assertEqual(observation["wire_field_presence"], "unknown")
        self.assertEqual(observation["provider_consumption_total"], "not-established")


def repository_source():
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    hashes = {}
    for relative in ("qualification/adapters/openworker_projected.py",
                     "qualification/adapters/response_usage_observations.py",
                     "qualification/adapters/tool_repeat_limit.py",
                     "qualification/tests/test_response_usage_native.py"):
        raw = (ROOT / relative).read_bytes()
        expected = subprocess.check_output(["git", "cat-file", "blob", commit + ":" + relative], cwd=ROOT)
        if raw != expected:
            raise ValueError("native qualification source differs from Git bytes: " + relative)
        hashes[relative] = hashlib.sha256(raw).hexdigest()
    return {"source_commit": commit, "source_sha256": hashes}


if __name__ == "__main__":
    program = unittest.main(argv=[sys.argv[0], *TEST_ARGS], verbosity=2, exit=False)
    result = program.result
    passed = result.wasSuccessful() and NATIVE_AVAILABLE and not result.skipped
    if OPTIONS.receipt:
        OPTIONS.receipt.parent.mkdir(parents=True, exist_ok=True)
        OPTIONS.receipt.write_text(json.dumps({
            "record_type": "openworker-native-response-usage-contract",
            "scope": "NATIVE_NORMALIZED_USAGE_METHOD_NOT_MODEL_QUALITY_OR_PROVIDER_TOTALS",
            "result": "PASS" if passed else "NOT_PASSED",
            "harness_source_revision": HARNESS_SOURCE,
            "native_identity": NativeResponseUsageTests.native_identity,
            "native_required": OPTIONS.require_native,
            "tests_run": result.testsRun, "tests_skipped": len(result.skipped),
            "failures": len(result.failures), "errors": len(result.errors),
            "observations": NativeResponseUsageTests.observations,
            "source": repository_source() if NATIVE_AVAILABLE else None,
            "model_attempts": 0,
        }, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    raise SystemExit(0 if result.wasSuccessful() else 1)
