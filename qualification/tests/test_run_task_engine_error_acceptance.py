"""Fail-first canonical engine-error acceptance qualification; public synthetic only.

The external verifier owns output correctness; a terminal execution error must
not be overwritten by an already-correct output or a zero process exit.
No model, network, credentials, or artifact promotion is involved.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TASK = ROOT / "qualification/tasks/text-repair-v0"
RUNNER = ROOT / "qualification/run_task.py"
ERROR_TYPE = "ISH_R31_SYNTHETIC_ENGINE_ERROR"


class CanonicalEngineErrorAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
        assert len(cls.revision) == 40

    def exercise(self, *, event=None, output="READY\\n", candidate_exit=0):
        with tempfile.TemporaryDirectory(prefix="ish-r31-error-veto-") as temp:
            tmp = Path(temp)
            candidate = tmp / "candidate.py"
            lines = ["from pathlib import Path",
                     "import json",
                     f"Path('value.txt').write_text({output!r}, encoding='utf-8')"]
            if event is not None:
                lines.append(
                    "print('OPENWORKER_EVENT=' + json.dumps("
                    + repr(event) + ",sort_keys=True))"
                )
            lines.append(f"raise SystemExit({candidate_exit})")
            candidate.write_text("\n".join(lines) + "\n", encoding="utf-8")
            config = tmp / "candidate.json"
            config.write_text(json.dumps({
                "harness": {"name": "synthetic-engine-error-control", "version": "r31"},
                "model": {"provider": "none", "id": "none"},
                "toolset": ["write_file"]
            }), encoding="utf-8")
            receipt = tmp / "receipt.json"
            proc = subprocess.run([
                sys.executable, str(RUNNER), "--task-commit", self.revision,
                "--substrate-profile-id", "public-r31-synthetic",
                "--substrate-profile-commit", self.revision,
                str(TASK), str(config), str(receipt), "--", sys.executable, str(candidate)
            ], cwd=ROOT, capture_output=True, text=True, timeout=30, check=False)
            self.assertTrue(receipt.exists(), proc.stderr)
            record = json.loads(receipt.read_text(encoding="utf-8"))
            self.assertEqual(record["task"]["id"], "text-repair-v0")
            self.assertEqual(record["observation"]["candidate_exit_code"], candidate_exit)
            return proc, record["observation"]

    def test_clean_valid_output_is_accepted(self):
        proc, o = self.exercise()
        self.assertEqual(proc.returncode, 0)
        self.assertTrue(o["success"])
        self.assertEqual(o["verifier_exit_code"], 0)
        self.assertEqual(o["termination_class"], "semantic-success")
        self.assertIsNone(o["failure_class"])

    def test_error_event_after_valid_output_vetoes_acceptance(self):
        proc, o = self.exercise(event={"type": "EventType.ERROR", "error_type": ERROR_TYPE})
        self.assertEqual(o["verifier_exit_code"], 0)
        self.assertEqual(o["candidate_exit_code"], 0)
        self.assertEqual(proc.returncode, 1, "error event must veto canonical success")
        self.assertFalse(o["success"], "correct output cannot override a terminal engine error")
        self.assertEqual(o["termination_class"], "execution-error")
        self.assertEqual(o["failure_class"], "candidate-error-event")
        self.assertEqual(o["engine_error_types"], [ERROR_TYPE])
        self.assertIn("engine-error-event", o["failure_signals"])

    def test_error_event_missing_type_is_still_terminal(self):
        proc, o = self.exercise(event={"type": "EventType.ERROR"})
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(o["success"])
        self.assertEqual(o["verifier_exit_code"], 0)
        self.assertEqual(o["failure_class"], "candidate-error-event")
        self.assertEqual(o["engine_error_types"], ["unspecified"])

    def test_non_error_event_does_not_veto_correct_output(self):
        proc, o = self.exercise(event={"type": "EventType.TOOL_FINISHED", "status": "ok"})
        self.assertEqual(proc.returncode, 0)
        self.assertTrue(o["success"])
        self.assertNotIn("engine-error-event", o["failure_signals"])

    def test_candidate_exit_and_oracle_failure_remain_distinct(self):
        proc, o = self.exercise(candidate_exit=7)
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(o["success"])
        self.assertEqual(o["failure_class"], "candidate-error")
        proc, o = self.exercise(output="WRONG\\n")
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(o["success"])
        self.assertEqual(o["failure_class"], "false-completion")
        self.assertEqual(o["termination_class"], "semantic-failure")


if __name__ == "__main__":
    unittest.main(verbosity=2)
