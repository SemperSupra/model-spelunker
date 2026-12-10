#!/usr/bin/env python3
"""Independent tests against expectations frozen in protocol.json.

Synthetic process/receipt controls qualify mechanics, never model competence.
They establish ordering and byte integrity, not hostile same-UID isolation.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CANONICAL = Path(os.environ.get("LOCAL_PRO_CANONICAL_ROOT", str(ROOT / "canonical-447")))
SOURCE_COMMIT = "4763567bdadf5a192b73f195e5a5d66185300de0"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


acceptance = load_module("local_pro_independent_acceptance", HERE / "independent_acceptance.py")
profile = None  # Loaded only at test time, after the expectation record was frozen.


class Clock:
    def __init__(self):
        self.value = 100.0

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


def raw_receipt(ok=True, **changes):
    observation = {
        "success": ok,
        "timed_out": False,
        "candidate_exit_code": 0,
        "verifier_exit_code": 0 if ok else 1,
        "termination_class": "semantic-success" if ok else "semantic-failure",
        "failure_class": None if ok else "false-completion",
        "failure_signals": [] if ok else ["false-completion"],
        "engine_error_types": [],
        "wall_seconds": 1.0,
        "workload": {"model_rounds": 1},
        "input_tokens": 11,
        "output_tokens": 3,
    }
    observation.update(changes)
    return {"schema_version": 2, "run_id": "synthetic-receipt", "observation": observation}


class TempCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="local-pro-oracle-")
        self.root = Path(self.tmp.name)
        self.clock = Clock()
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def request(self, **updates):
        result = {"output_dir": str(self.root / "out"), "budget_seconds": 10.0,
                  "closeout_reserve_seconds": 2.0, "max_attempts": 2,
                  "allowed_write_paths": ["value.txt"]}
        result.update(updates)
        return result

    def executor(self, receipts, costs=None, content=None, feedback=None):
        def execute(index, previous, available_seconds):
            self.calls.append({"index": index, "previous": copy.deepcopy(previous), "available": available_seconds})
            self.clock.advance(costs[index] if costs else 1.0)
            snap = self.root / ("snap-" + str(index))
            snap.mkdir(exist_ok=True)
            (snap / "value.txt").write_text(content[index] if content else "READY\n", encoding="utf-8")
            data = (snap / "value.txt").read_bytes()
            snapshot_manifest = {"schema_version": 1, "files": {"value.txt": {"present": True, "sha256": "sha256:" + hashlib.sha256(data).hexdigest(), "size_bytes": len(data)}}}
            (snap / "snapshot_manifest.json").write_text(json.dumps(snapshot_manifest), encoding="utf-8")
            receipt = copy.deepcopy(receipts[index])
            return {"receipt": receipt, "snapshot_dir": str(snap),
                    "feedback": feedback if feedback is not None else {"development": "check-only"},
                    "runner_exit_code": 0 if receipt.get("observation", {}).get("success") is True else 1}
        return execute

    def run_profile(self, request, executor, **kw):
        return profile.run_profile(request, executor=executor, clock=self.clock, **kw)


class ProfileOracle(TempCase):
    def test_clean_pass_never_runs_harmful_repair(self):
        result = self.run_profile(self.request(), self.executor([raw_receipt(), raw_receipt(False)], content=["READY\n", "WRONG\n"]))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result["status"], "FROZEN")
        self.assertEqual(result["development_status"], "PASS")
        self.assertEqual(result["acceptance"], "NOT_EVALUATED")
        self.assertEqual((Path(result["artifact"]["directory"]) / "value.txt").read_bytes(), b"READY\n")

    def test_one_grounded_repair_and_conserved_budget(self):
        result = self.run_profile(self.request(), self.executor([raw_receipt(False), raw_receipt()], costs=[2.0, 1.0], content=["REPAIRABLE\n", "READY\n"]))
        self.assertEqual([x["index"] for x in self.calls], [0, 1])
        self.assertIsNotNone(self.calls[1]["previous"])
        self.assertLess(self.calls[1]["available"], self.calls[0]["available"])
        self.assertEqual(result["development_status"], "PASS")
        self.assertEqual(len(result["attempts"]), 2)
        self.assertAlmostEqual(result["budget"]["elapsed_seconds"], 3.0)
        self.assertAlmostEqual(result["budget"]["remaining_seconds"], 7.0)
        self.assertEqual(result["attempts"][0]["receipt"]["observation"]["success"], False)

    def test_second_failure_stops_at_two(self):
        result = self.run_profile(self.request(), self.executor([raw_receipt(False), raw_receipt(False), raw_receipt()], content=["REPAIRABLE\n", "WRONG\n", "READY\n"]))
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(result["development_status"], "FAIL")
        self.assertEqual(result["acceptance"], "NOT_EVALUATED")

    def test_baseline_freezes_a_development_failure(self):
        result = self.run_profile(self.request(max_attempts=1), self.executor([raw_receipt(False)], content=["REPAIRABLE\n"]))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result["status"], "FROZEN")
        self.assertEqual(result["development_status"], "FAIL")

    def test_closeout_reserve_prevents_optional_attempt(self):
        result = self.run_profile(self.request(), self.executor([raw_receipt(False), raw_receipt()], costs=[8.0, 1.0]))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result["acceptance"], "NOT_EVALUATED")
        self.assertGreaterEqual(result["budget"]["remaining_seconds"], 2.0)

    def test_executor_overrun_cannot_be_a_pass(self):
        result = self.run_profile(self.request(), self.executor([raw_receipt()], costs=[11.0]))
        self.assertNotEqual(result["status"], "FROZEN")
        self.assertEqual(result["acceptance"], "NOT_EVALUATED")

    def test_cancel_before_launch(self):
        result = self.run_profile(self.request(), self.executor([raw_receipt()]), cancelled=lambda: True)
        self.assertEqual(self.calls, [])
        self.assertEqual(result["status"], "CANCELLED")

    def test_cancel_after_first_attempt_prevents_repair(self):
        flag = [False]
        wrapped = self.executor([raw_receipt(False), raw_receipt()])
        def execute(*args):
            value = wrapped(*args)
            flag[0] = True
            return value
        result = self.run_profile(self.request(), execute, cancelled=lambda: flag[0])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(result["status"], "CANCELLED")

    def test_success_conflicts_fail_closed(self):
        mutations = [
            {"timed_out": True}, {"candidate_exit_code": 7}, {"verifier_exit_code": 1},
            {"failure_class": "validator-error"}, {"failure_signals": ["engine-error-event"]},
            {"engine_error_types": ["BadRequestError"]}, {"termination_class": "execution-error"},
            {"failure_signals": ["unknown-effect"]}, {"failure_signals": ""},
            {"engine_error_types": None}, {"success": "true"}, {"candidate_exit_code": False},
            {"verifier_exit_code": False}, {"timed_out": 0},
        ]
        for i, change in enumerate(mutations):
            with self.subTest(change=change):
                self.calls.clear()
                result = self.run_profile(self.request(output_dir=str(self.root / ("out-" + str(i)))), self.executor([raw_receipt(**change), raw_receipt()]))
                self.assertEqual(len(self.calls), 1)
                self.assertNotEqual(result["status"], "FROZEN")
                self.assertEqual(result["acceptance"], "NOT_EVALUATED")

    def test_missing_and_malformed_receipts_do_not_trigger_repair(self):
        for i, row in enumerate([{}, {"observation": {}}, {"observation": None}]):
            with self.subTest(row=row):
                self.calls.clear()
                result = self.run_profile(self.request(output_dir=str(self.root / ("out-" + str(i)))), self.executor([row, raw_receipt()]))
                self.assertEqual(len(self.calls), 1)
                self.assertNotEqual(result["status"], "FROZEN")

    def test_timeout_unknown_never_repairs(self):
        result = self.run_profile(self.request(), self.executor([raw_receipt(False, timed_out=True, candidate_exit_code=124, termination_class="timeout-censored", failure_class="timeout", failure_signals=["timeout"]), raw_receipt()]))
        self.assertEqual(len(self.calls), 1)
        self.assertNotEqual(result["status"], "FROZEN")

    def test_started_executor_exception_is_retained_in_accounting(self):
        def execute(index, previous, available):
            self.calls.append(index)
            self.clock.advance(1.0)
            raise RuntimeError("synthetic transport loss after launch")
        result = self.run_profile(self.request(), execute)
        self.assertEqual(self.calls, [0])
        self.assertEqual(len(result["attempts"]), 1)
        self.assertNotEqual(result["status"], "FROZEN")
        self.assertAlmostEqual(result["budget"]["elapsed_seconds"], 1.0)

    def test_changed_snapshot_cannot_be_frozen_under_old_receipt(self):
        wrapped = self.executor([raw_receipt()])
        def execute(*args):
            result = wrapped(*args)
            (Path(result["snapshot_dir"]) / "value.txt").write_text("TAMPERED\n", encoding="utf-8")
            return result
        result = self.run_profile(self.request(), execute)
        self.assertNotEqual(result["status"], "FROZEN")
        self.assertEqual(result["acceptance"], "NOT_EVALUATED")

    def test_missing_snapshot_manifest_cannot_be_admitted(self):
        wrapped = self.executor([raw_receipt()])
        def execute(*args):
            result = wrapped(*args)
            (Path(result["snapshot_dir"]) / "snapshot_manifest.json").unlink()
            return result
        result = self.run_profile(self.request(), execute)
        self.assertNotEqual(result["status"], "FROZEN")

    def test_invalid_budget_rejected_before_launch(self):
        updates = [{"budget_seconds": x} for x in [0, -1, float("nan"), float("inf"), True]]
        updates += [{"closeout_reserve_seconds": x} for x in [-1, 10, 11, float("nan"), True]]
        updates += [{"max_attempts": x} for x in [0, 3, True, 1.5]]
        for update in updates:
            with self.subTest(update=update):
                with self.assertRaises((ValueError, TypeError)):
                    self.run_profile(self.request(**update), self.executor([raw_receipt()]))
        self.assertEqual(self.calls, [])

    def test_invalid_paths_rejected_before_launch(self):
        for path in ["../escape", "/absolute", "sub/../escape", "a\\b", "C:/escape"]:
            with self.subTest(path=path):
                with self.assertRaises((ValueError, TypeError)):
                    self.run_profile(self.request(allowed_write_paths=[path]), self.executor([raw_receipt()]))
        self.assertEqual(self.calls, [])

    def test_existing_output_directory_is_not_clobbered(self):
        out = self.root / "out"
        out.mkdir()
        marker = out / "marker"
        marker.write_text("PRESERVE")
        with self.assertRaises((ValueError, FileExistsError)):
            self.run_profile(self.request(), self.executor([raw_receipt()]))
        self.assertEqual(marker.read_text(), "PRESERVE")
        self.assertEqual(self.calls, [])

    def test_input_request_and_raw_receipt_preserved(self):
        request = self.request()
        frozen_request = copy.deepcopy(request)
        row = raw_receipt()
        before = copy.deepcopy(row)
        self.run_profile(request, self.executor([row]))
        self.assertEqual(request, frozen_request)
        self.assertEqual(row, before)

    def test_only_development_feedback_reaches_repair(self):
        result = self.run_profile(self.request(), self.executor([raw_receipt(False), raw_receipt()], feedback={"development_verifier": "mismatch"}))
        previous = json.dumps(self.calls[1]["previous"], sort_keys=True)
        self.assertIn("mismatch", previous)
        self.assertNotIn("independent-final", previous)
        self.assertEqual(result["acceptance"], "NOT_EVALUATED")

    def test_frozen_hash_is_independently_reproducible(self):
        result = self.run_profile(self.request(), self.executor([raw_receipt()]))
        artifact = result["artifact"]
        manifest = json.loads(Path(artifact["manifest_path"]).read_text(encoding="utf-8"))
        self.assertEqual(acceptance.manifest_digest(manifest), artifact["manifest_sha256"])
        acceptance.verify_frozen(Path(artifact["directory"]), manifest, artifact["manifest_sha256"])


class IndependentFinalOracle(TempCase):
    def frozen(self, value=b"READY\n"):
        directory = self.root / "artifact"
        directory.mkdir()
        (directory / "value.txt").write_bytes(value)
        manifest = {"schema_version": 1, "files": {"value.txt": {"present": True, "sha256": hashlib.sha256(value).hexdigest(), "size_bytes": len(value)}}}
        return directory, manifest, acceptance.manifest_digest(manifest)

    def evaluate(self, frozen, command=None, budget=3.0):
        return acceptance.evaluate_frozen(*frozen, command or [sys.executable, str(HERE / "synthetic_final.py")], budget)

    def test_final_pass_and_reject(self):
        frozen = self.frozen()
        result = self.evaluate(frozen)
        self.assertTrue(result["accepted"])
        self.assertEqual(result["status"], "PASS")
        self.assertLessEqual(result["elapsed_seconds"], result["budget_seconds"])

    def test_wrong_bytes_fail_independent_acceptance(self):
        result = self.evaluate(self.frozen(b"WRONG\n"))
        self.assertFalse(result["accepted"])
        self.assertEqual(result["status"], "FAIL")

    def test_pre_evaluation_tamper_rejected_without_evaluator(self):
        frozen = self.frozen()
        (frozen[0] / "value.txt").write_bytes(b"CHANGED\n")
        result = self.evaluate(frozen, ["missing-evaluator-command"])
        self.assertEqual(result["status"], "INTEGRITY_ERROR")
        self.assertIsNone(result["evaluator_exit_code"])

    def test_extra_file_rejected(self):
        frozen = self.frozen()
        (frozen[0] / "extra.txt").write_text("extra")
        self.assertEqual(self.evaluate(frozen)["status"], "INTEGRITY_ERROR")

    def test_missing_file_rejected(self):
        frozen = self.frozen()
        (frozen[0] / "value.txt").unlink()
        self.assertEqual(self.evaluate(frozen)["status"], "INTEGRITY_ERROR")

    def test_manifest_digest_mismatch_rejected(self):
        directory, manifest, digest = self.frozen()
        manifest["files"]["value.txt"]["size_bytes"] += 1
        result = self.evaluate((directory, manifest, digest))
        self.assertEqual(result["status"], "INTEGRITY_ERROR")

    def test_evaluator_mutation_invalidates_even_exit_zero(self):
        frozen = self.frozen()
        code = "import pathlib,sys; pathlib.Path(sys.argv[-1],'value.txt').write_text('TAMPERED'); raise SystemExit(0)"
        result = self.evaluate(frozen, [sys.executable, "-c", code])
        self.assertEqual(result["status"], "INTEGRITY_ERROR")
        self.assertFalse(result["accepted"])

    def test_evaluator_error_is_not_semantic_failure_or_pass(self):
        result = self.evaluate(self.frozen(), [sys.executable, "-c", "raise SystemExit(2)"])
        self.assertEqual(result["status"], "ERROR")
        self.assertFalse(result["accepted"])

    def test_evaluator_timeout_charged_to_remaining_budget(self):
        started = time.monotonic()
        result = self.evaluate(self.frozen(), [sys.executable, "-c", "import time; time.sleep(20)"], budget=0.25)
        self.assertEqual(result["status"], "BUDGET_EXHAUSTED")
        self.assertFalse(result["accepted"])
        self.assertLess(time.monotonic() - started, 6.0)

    def cli(self, frozen, output):
        directory, manifest, digest = frozen
        manifest_path = self.root / "manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        return subprocess.run([sys.executable, str(HERE / "independent_acceptance.py"),
                               "--artifact", str(directory), "--manifest", str(manifest_path),
                               "--manifest-sha256", digest, "--budget-seconds", "3",
                               "--output", str(output), "--", sys.executable,
                               str(HERE / "synthetic_final.py")],
                              text=True, capture_output=True, timeout=5)

    def test_cli_cannot_overwrite_accepted_artifact(self):
        frozen = self.frozen()
        target = frozen[0] / "value.txt"
        result = self.cli(frozen, target)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(target.read_bytes(), b"READY\n")

    def test_cli_cannot_publish_new_file_inside_frozen_tree(self):
        frozen = self.frozen()
        output = frozen[0] / "new-report.json"
        result = self.cli(frozen, output)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(output.exists())
        acceptance.verify_frozen(*frozen)

    def test_cli_cannot_clobber_existing_unrelated_report(self):
        frozen = self.frozen()
        output = self.root / "prior-report.json"
        output.write_text("PRESERVE\n", encoding="utf-8")
        result = self.cli(frozen, output)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(output.read_text(encoding="utf-8"), "PRESERVE\n")

    def test_cli_rejects_manifest_output_alias(self):
        frozen = self.frozen()
        output = self.root / "manifest.json"
        result = self.cli(frozen, output)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(json.loads(output.read_text(encoding="utf-8")), frozen[1])

    def test_symlink_rejected(self):
        frozen = self.frozen()
        outside = self.root / "outside"
        outside.write_bytes(b"READY\n")
        target = frozen[0] / "value.txt"
        target.unlink()
        try:
            target.symlink_to(outside)
        except OSError:
            self.skipTest("host does not grant symlink creation")
        self.assertEqual(self.evaluate(frozen)["status"], "INTEGRITY_ERROR")


class CanonicalRunnerOracle(TempCase):
    def native_request(self, mode, repair=None, **updates):
        self.assertTrue((CANONICAL / "qualification/run_task.py").is_file(), "Pinned canonical source must be materialized")
        request = {"repo_root": str(CANONICAL), "task_dir": str(ROOT / "qualification/tasks/text-repair-v0"),
                   "candidate_metadata": str(ROOT / "qualification/test-candidate.json"),
                   "candidate_command": [sys.executable, str(HERE / "synthetic_candidate.py"), mode],
                   "output_dir": str(self.root / "out"), "budget_seconds": 15.0,
                   "closeout_reserve_seconds": 2.0, "max_attempts": 2 if repair else 1,
                   "source_commit": SOURCE_COMMIT, "substrate_id": "public-synthetic-cpu"}
        if repair:
            request["repair_command"] = [sys.executable, str(HERE / "synthetic_candidate.py"), repair]
        request.update(updates)
        return request

    def accept_profile(self, result):
        artifact = result["artifact"]
        manifest = json.loads(Path(artifact["manifest_path"]).read_text(encoding="utf-8"))
        return acceptance.evaluate_frozen(Path(artifact["directory"]), manifest, artifact["manifest_sha256"],
                    [sys.executable, str(HERE / "synthetic_final.py")], result["budget"]["remaining_seconds"])

    def test_native_baseline_and_final_acceptance_order(self):
        result = profile.run_profile(self.native_request("correct"))
        self.assertEqual(result["status"], "FROZEN")
        self.assertEqual(result["acceptance"], "NOT_EVALUATED")
        self.assertEqual(len(result["attempts"]), 1)
        self.assertTrue(self.accept_profile(result)["accepted"])

    def test_native_repair_uses_first_candidate_state_and_preserves_task(self):
        task = ROOT / "qualification/tasks/text-repair-v0"
        before = {p.relative_to(task).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in task.rglob("*") if p.is_file()}
        result = profile.run_profile(self.native_request("wrong", "grounded-repair"))
        after = {p.relative_to(task).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in task.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(result["status"], "FROZEN")
        self.assertEqual(result["development_status"], "PASS")
        self.assertEqual(len(result["attempts"]), 2)
        self.assertFalse(result["attempts"][0]["receipt"]["observation"]["success"])
        self.assertTrue(self.accept_profile(result)["accepted"])

    def test_native_correct_candidate_is_not_damaged_by_repair(self):
        result = profile.run_profile(self.native_request("correct", "bad-repair"))
        self.assertEqual(len(result["attempts"]), 1)
        self.assertTrue(self.accept_profile(result)["accepted"])

    def test_native_nonzero_and_engine_error_do_not_repair(self):
        for mode in ["nonzero", "engine-error"]:
            with self.subTest(mode=mode):
                result = profile.run_profile(self.native_request(mode, "grounded-repair", output_dir=str(self.root / mode)))
                self.assertEqual(len(result["attempts"]), 1)
                self.assertNotEqual(result["status"], "FROZEN")
                self.assertEqual(result["acceptance"], "NOT_EVALUATED")

    def test_native_hanging_candidate_has_aggregate_deadline(self):
        entered = self.root / "candidate-entered.txt"
        started = time.monotonic()
        request = self.native_request("timeout", "grounded-repair", budget_seconds=3.0, closeout_reserve_seconds=0.1)
        request["candidate_command"].extend(["--entered", str(entered)])
        result = profile.run_profile(request)
        self.assertEqual(entered.read_text(encoding="utf-8"), "ENTERED\n")
        self.assertNotEqual(result["status"], "FROZEN")
        self.assertEqual(len(result["attempts"]), 1)
        self.assertLess(time.monotonic() - started, 6.0)

    def test_native_hanging_development_verifier_has_outer_deadline(self):
        source_task = ROOT / "qualification/tasks/text-repair-v0"
        task = self.root / "hanging-task"
        shutil.copytree(source_task, task)
        entered = self.root / "verifier-entered.txt"
        (task / "verify.py").write_text("import time\nfrom pathlib import Path\nPath(" + repr(str(entered)) + ").write_text('ENTERED\\n')\ntime.sleep(20)\n", encoding="utf-8")
        started = time.monotonic()
        result = profile.run_profile(self.native_request("correct", task_dir=str(task), budget_seconds=3.0, closeout_reserve_seconds=0.1))
        self.assertEqual(entered.read_text(encoding="utf-8"), "ENTERED\n")
        self.assertNotEqual(result["status"], "FROZEN")
        self.assertLess(time.monotonic() - started, 6.0)

    def test_native_original_task_limit_is_not_widened_by_total_budget(self):
        task = self.root / "short-task"
        shutil.copytree(ROOT / "qualification/tasks/text-repair-v0", task)
        declaration = json.loads((task / "task.json").read_text(encoding="utf-8"))
        declaration["limits"]["wall_seconds"] = 1
        (task / "task.json").write_text(json.dumps(declaration), encoding="utf-8")
        candidate = self.root / "two-second-candidate.py"
        entered = self.root / "two-second-entered.txt"
        candidate.write_text("import time\nfrom pathlib import Path\nPath(" + repr(str(entered)) + ").write_text('ENTERED\\n')\ntime.sleep(2)\nPath('value.txt').write_text('READY\\n')\n", encoding="utf-8")
        request = self.native_request("correct", task_dir=str(task), budget_seconds=5.0, closeout_reserve_seconds=0.1)
        request["candidate_command"] = [sys.executable, str(candidate)]
        result = profile.run_profile(request)
        self.assertEqual(entered.read_text(encoding="utf-8"), "ENTERED\n")
        self.assertEqual(len(result["attempts"]), 1)
        self.assertNotEqual(result["status"], "FROZEN")
        self.assertTrue(result["attempts"][0]["receipt"]["observation"]["timed_out"])


if __name__ == "__main__":
    profile = load_module("local_pro_profile_under_test", HERE / "profile.py")
    unittest.main(verbosity=2)
else:
    # unittest discovery still occurs after publication/freeze, never during design.
    if (HERE / "profile.py").exists():
        profile = load_module("local_pro_profile_under_test", HERE / "profile.py")
