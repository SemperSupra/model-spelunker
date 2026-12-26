"""Canonical receipt projection controls; no model or provider credentials."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

from jsonschema.validators import validator_for

from qualification.adapters.response_usage_observations import ResponseUsageObserver
from qualification.run_task import response_usage_summary, harness_metrics


ROOT = Path(__file__).resolve().parents[1]
FIELD = "response_usage_observations"
PREFIX = "OPENWORKER_SUMMARY="
CANARY = "PRIVATE_PATH_ARGUMENT_MESSAGE_CREDENTIAL_CANARY"


def snapshot():
    observer = ResponseUsageObserver()
    for _ in range(3):
        observer.observe(observer.start(), SimpleNamespace(input=11, output=7, cache_read=0, cache_write=0))
    return observer.snapshot()


def marker(value):
    return PREFIX + json.dumps({FIELD: value, "tool_calls": []})


class ResponseUsageReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads((ROOT / "qualification/run-receipt.schema.json").read_text())
        validator = validator_for(cls.schema)
        validator.check_schema(cls.schema)
        cls.full_validator = validator(cls.schema)
        cls.validator = validator(cls.schema["properties"]["observation"]["properties"]["workload"]["properties"][FIELD])

    def project(self, value):
        return response_usage_summary(marker(value), "openworker")

    def test_valid_observation_retains_separate_normalized_counts(self):
        value = snapshot()
        self.validator.validate(value)
        self.assertEqual(self.project(value), {FIELD: value})
        stdout = marker(value) + '\nMODEL_SPELUNKER_USAGE={"input":22,"output":14,"cache_read":0,"cache_write":0}'
        self.assertEqual(harness_metrics(stdout)["input_tokens"], 22)
        self.assertEqual(harness_metrics(stdout)["output_tokens"], 14)
        self.assertEqual(response_usage_summary(stdout, "openworker")[FIELD]["started_call_count"], 3)

    def test_missing_unfinished_ambiguous_and_overflow_remain_distinct(self):
        observer = ResponseUsageObserver()
        observer.start()
        observer.observe(observer.start(), None)
        index = observer.start()
        observer.observe(index, SimpleNamespace(input=3, output=2, cache_read=1, cache_write=0))
        observer.observe(index, None)
        for _ in range(30):
            observer.observe(observer.start(), None)
        observer.observe(999, None)
        value = observer.snapshot()
        self.validator.validate(value)
        self.assertEqual(self.project(value), {FIELD: value})
        self.assertEqual([r["usage_state"] for r in value["calls"][:3]], ["unfinished", "missing", "ambiguous"])
        self.assertEqual(value["omitted_call_count"], 9)
        self.assertEqual(value["omitted_finalization_count"], 9)

    def test_conservation_and_contiguous_indices_reject_forged_coverage(self):
        good = snapshot()
        for key in ("started_call_count", "finalization_event_count", "unbound_finalization_count",
                    "omitted_call_count", "omitted_finalization_count"):
            bad = copy.deepcopy(good)
            bad[key] += 1
            self.assertEqual(self.project(bad), {}, key)
            for invalid in (True, -1, 1.25, "3", None, 2**53):
                bad[key] = invalid
                self.assertEqual(self.project(bad), {}, key)
        bad = copy.deepcopy(good)
        bad["calls"][1]["call_index"] = 1
        self.assertEqual(self.project(bad), {})

    def test_inconsistent_state_cannot_carry_numeric_claim(self):
        for state in ("unfinished", "missing", "invalid", "ambiguous", CANARY, [], None):
            bad = snapshot()
            bad["calls"][0]["usage_state"] = state
            self.assertEqual(self.project(bad), {})
            self.assertTrue(list(self.validator.iter_errors(bad)))
        for key in ("input", "output", "cache_read", "cache_write"):
            for invalid in (True, -1, 1.25, "11", None, 2**53):
                bad = snapshot()
                bad["calls"][0]["normalized_usage"][key] = invalid
                self.assertEqual(self.project(bad), {})
                self.assertTrue(list(self.validator.iter_errors(bad)))

    def test_projection_excludes_private_unknown_fields_and_preserves_input(self):
        good = snapshot()
        extra = copy.deepcopy(good)
        extra["private"] = CANARY
        extra["calls"][0]["message"] = CANARY
        extra["calls"][0]["normalized_usage"]["raw"] = CANARY
        before = copy.deepcopy(extra)
        self.assertEqual(self.project(extra), {FIELD: good})
        self.assertNotIn(CANARY, json.dumps(self.project(extra)))
        self.assertEqual(extra, before)
        self.assertTrue(list(self.validator.iter_errors(extra)))

    def test_duplicates_bad_json_and_unsupported_identity_stay_absent(self):
        raw = marker(snapshot())
        for value in ("", PREFIX + "null", PREFIX + "[]", raw + "\n" + raw,
                      raw.replace('"started_call_count": 3', '"started_call_count": 3, "started_call_count": 3'),
                      raw[:-1] + ', "ignored":NaN}', raw + " " * 65536):
            self.assertEqual(response_usage_summary(value, "openworker"), {})
        for harness in ("goose", None, {}, []):
            self.assertEqual(response_usage_summary(raw, harness), {})
        for key in ("version", "usage_source", "wire_field_presence", "provider_consumption_total", "limit"):
            bad = snapshot()
            bad[key] = CANARY
            self.assertEqual(self.project(bad), {})
            self.assertTrue(list(self.validator.iter_errors(bad)))

    def test_real_runner_retains_observations_without_altering_verdict_or_totals(self):
        source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        for label, ready, exit_code in (("accepted", True, 0), ("refused", True, 1), ("wrong-output", False, 0)):
            with self.subTest(label=label), tempfile.TemporaryDirectory(prefix="response-usage-receipt-") as temp:
                root = Path(temp)
                candidate = root / "candidate.py"
                output = b"READY\n" if ready else b"WRONG\n"
                value = snapshot()
                candidate.write_text("from pathlib import Path\n"
                                     + f"Path('value.txt').write_bytes({output!r})\n"
                                     + f"print({marker(value)!r})\n"
                                     + "print('MODEL_SPELUNKER_USAGE={\"input\":22,\"output\":14,\"cache_read\":0,\"cache_write\":0}')\n"
                                     + f"raise SystemExit({exit_code})\n", encoding="utf-8")
                metadata = root / "candidate.json"
                metadata.write_text(json.dumps({"harness":{"name":"openworker", "version":"synthetic-contract"},
                                                "model":{"provider":"none", "id":"none"}, "toolset":["write_file"]}))
                receipt_path = root / "receipt.json"
                result = subprocess.run([sys.executable, str(ROOT / "qualification/run_task.py"),
                    "--task-commit", source, "--substrate-profile-id", "synthetic-response-usage-contract",
                    "--substrate-profile-commit", source,
                    str(ROOT / "qualification/tasks/text-repair-v0"), str(metadata), str(receipt_path),
                    "--", sys.executable, str(candidate)], cwd=ROOT, capture_output=True, timeout=20)
                self.assertEqual(result.returncode, 0 if ready and exit_code == 0 else 1, result.stderr.decode())
                receipt = json.loads(receipt_path.read_bytes())
                self.full_validator.validate(receipt)
                observed = receipt["observation"]
                self.assertEqual(observed["success"], ready and exit_code == 0)
                self.assertEqual(observed["workload"][FIELD], value)
                self.assertEqual(observed["input_tokens"], 22)
                self.assertEqual(observed["output_tokens"], 14)
                foreign = copy.deepcopy(receipt)
                foreign["candidate"]["harness"]["name"] = "goose"
                self.assertTrue(list(self.full_validator.iter_errors(foreign)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
