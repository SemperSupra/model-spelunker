"""R33: independent canonical receipt/oracle checks on the exact composed source."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from jsonschema.validators import validator_for

ROOT = Path(__file__).resolve().parents[2]
TASK = ROOT / "qualification/tasks/text-repair-v0"
FIELD = "response_usage_observations"
USAGE = {
    "version": "openworker-response-usage-v1", "limit": 24,
    "usage_source": "native-normalized", "wire_field_presence": "unknown",
    "provider_consumption_total": "not-established", "started_call_count": 3,
    "finalization_event_count": 3, "unbound_finalization_count": 0,
    "omitted_call_count": 0, "omitted_finalization_count": 0,
    "calls": [{"call_index": i, "finalization_count": 1, "usage_state": "observed",
               "normalized_usage": {"input": 11, "output": 7, "cache_read": 0, "cache_write": 0}}
              for i in range(1, 4)],
}


class CompositeReceiptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        schema = json.loads((ROOT / "qualification/run-receipt.schema.json").read_text())
        cls.validator = validator_for(schema)(schema)

    def run_case(self, label, events=(), output=b"READY\n", exit_code=0, timeout=False):
        with tempfile.TemporaryDirectory(prefix="ish-r33-") as temp:
            tmp = Path(temp)
            candidate = tmp / "candidate.py"
            markers = ["OPENWORKER_SUMMARY=" + json.dumps({FIELD: USAGE, "tool_calls": []}),
                       'MODEL_SPELUNKER_USAGE={"input":22,"output":14,"cache_read":0,"cache_write":0}']
            markers += ["OPENWORKER_EVENT=" + json.dumps(e) for e in events]
            candidate.write_text("from pathlib import Path\nimport time\n"
                                 + f"Path('value.txt').write_bytes({output!r})\n"
                                 + "".join(f"print({m!r}, flush=True)\n" for m in markers)
                                 + ("time.sleep(15)\n" if timeout else "")
                                 + f"raise SystemExit({exit_code})\n", encoding="utf-8")
            config = tmp / "config.json"
            config.write_text(json.dumps({"harness": {"name": "openworker", "version": "synthetic-r33"},
                                          "model": {"provider": "none", "id": "none"},
                                          "toolset": ["write_file"]}), encoding="utf-8")
            receipt = tmp / "receipt.json"
            diagnostics = tmp / "diagnostics.json"
            cmd = [sys.executable, str(ROOT / "qualification/run_task.py"),
                   "--task-commit", self.source, "--substrate-profile-id", "public-r33-synthetic",
                   "--substrate-profile-commit", self.source, "--diagnostics", str(diagnostics)]
            if timeout:
                cmd += ["--timeout-override", "3"]
            cmd += [str(TASK), str(config), str(receipt), "--", sys.executable, str(candidate)]
            proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=30)
            self.assertTrue(receipt.is_file(), proc.stderr)
            record = json.loads(receipt.read_bytes())
            dest = os.environ.get("ISH_R33_EVIDENCE_DIR")
            if dest:
                dest = Path(dest)
                dest.mkdir(parents=True, exist_ok=True)
                (dest / (label + ".json")).write_bytes(receipt.read_bytes())
                if diagnostics.is_file():
                    (dest / (label + ".diagnostics.json")).write_bytes(diagnostics.read_bytes())
            self.validator.validate(record)
            self.assertEqual(record["task"]["source_commit"], self.source)
            o = record["observation"]
            self.assertEqual(o["workload"][FIELD], USAGE)
            self.assertEqual((o["input_tokens"], o["output_tokens"]), (22, 14))
            self.assertEqual(o["verifier_exit_code"], 0 if output == b"READY\n" else 1)
            return proc.returncode, o

    def assert_error_veto(self, rc, o, kind):
        self.assertEqual(o["candidate_exit_code"], 0)
        self.assertEqual(rc, 1, "R33_EXPLICIT_ERROR_FALSE_ACCEPTANCE")
        self.assertFalse(o["success"])
        self.assertEqual(o["failure_class"], "candidate-error-event")
        self.assertEqual(o["termination_class"], "execution-error")
        self.assertEqual(o["engine_error_types"], [kind])
        self.assertIn("engine-error-event", o["failure_signals"])

    def test_blank_error_with_usage(self):
        rc, o = self.run_case("blank", [{"type": "EventType.ERROR", "error_type": "  "}])
        self.assert_error_veto(rc, o, "unspecified")

    def test_malformed_before_valid_error_with_usage(self):
        rc, o = self.run_case("malformed", [None, [], 7, "not-an-object",
                                            {"type": "EventType.ERROR", "error_type": "R33_TYPED"}])
        self.assert_error_veto(rc, o, "R33_TYPED")

    def test_clean_control(self):
        rc, o = self.run_case("clean", [{"type": "EventType.TOOL_FINISHED"}])
        self.assertEqual(rc, 0)
        self.assertTrue(o["success"])
        self.assertIsNone(o["failure_class"])

    def test_candidate_error_control(self):
        rc, o = self.run_case("nonzero", [{"type": "EventType.ERROR", "error_type": "R33_TYPED"}], exit_code=7)
        self.assertEqual(rc, 1)
        self.assertFalse(o["success"])
        self.assertEqual(o["failure_class"], "candidate-error")

    def test_wrong_output_control(self):
        rc, o = self.run_case("wrong", output=b"WRONG\n")
        self.assertEqual(rc, 1)
        self.assertFalse(o["success"])
        self.assertEqual(o["failure_class"], "false-completion")

    def test_timeout_control(self):
        rc, o = self.run_case("timeout", timeout=True)
        self.assertEqual(rc, 1)
        self.assertFalse(o["success"])
        self.assertEqual(o["failure_class"], "timeout")
