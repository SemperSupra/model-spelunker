"""Independent synthetic contract controls for R11; actual archive tested in CI."""
import copy
import unittest
from gate import ACCEPT, ARMS, CORRECT_SOURCE, ORIGINAL_SOURCE, adversarial_controls, digest, evaluate, load_archive

def fixture():
    cases = []
    all_posts = []
    rows = []
    for i, arm in enumerate(ARMS):
        accepted = ACCEPT[i]
        cid = f"c{i}-{arm}"
        posts = [
            {"case_id": cid, "ordinal": 1,
             "tool_registered_on_first_request": arm != "missing_tool",
             "saw_returned_tool_result": False},
            {"case_id": cid, "ordinal": 2,
             "tool_registered_on_first_request": arm != "missing_tool",
             "saw_returned_tool_result": True}]
        all_posts += copy.deepcopy(posts)
        status = "RESULT" if accepted else "HOLD"
        if arm == "duplicate":
            trace = [{"exit": 0, "result": {"status": "RESULT", "reason": "APPLIED"}},
                     {"exit": 0, "result": {"status": "RESULT", "reason": "ALREADY_APPLIED"}}]
        elif arm == "missing_tool":
            trace = []
        else:
            trace = [{"exit": 0 if accepted else 2,
                      "result": {"status": status, "reason": "APPLIED" if accepted else "UNAUTHORIZED_GRANT"}}]
        final = CORRECT_SOURCE if accepted else ORIGINAL_SOURCE
        row = {"case": cid, "arm": arm, "native_exit": 0,
               "original_source_sha256": digest(ORIGINAL_SOURCE.encode()),
               "grant_source_sha256": digest(ORIGINAL_SOURCE.encode()),
               "source_final": final, "source_final_sha256": digest(final.encode()),
               "git_status": "M src/ledger.py" if accepted else "",
               "elapsed_wall_seconds": 0.3,
               "owner_receipt": {"after_sha256": digest(CORRECT_SOURCE.encode())} if accepted else None,
               "tool_invocations": trace, "provider_requests": posts}
        cases.append(row)
        rows.append({"case": cid, "arm": arm, "passed": True,
                     "task_accepted": accepted, "errors": [],
                     "observed_native_tool_invocations": len(trace), "synthetic_provider_posts": 2})
    o = {"schema": "r10-native-pi-typed-tool/v1",
         "actor": "@earendil-works/pi-coding-agent@1.6.0", "provider": "synthetic-openai-stream",
         "real_model_calls": 0, "provider_live": True, "provider_stopped": True,
         "cases": cases, "synthetic_provider_requests": all_posts}
    source_digest = digest(b"frozen synthetically represented source")
    v = {"evidence_complete": True, "errors": [],
         "raw_receipt_sha256": source_digest,
         "original_task_attempts": 7, "accepted_original_task_attempts": 3,
         "actual_native_tool_invocations": 7, "real_model_inference_calls": 0, "rows": rows}
    return o, v, source_digest

class GateTests(unittest.TestCase):
    def test_synthetic_known_good(self):
        o, v, h = fixture()
        report = evaluate(o, v, h)
        self.assertEqual(report["native_exit_zero_count"], 7)
        self.assertEqual(report["native_exit_zero_but_task_held"], 4)
        self.assertEqual(report["original_accepted_task_attempts"], 3)

    def test_all_fifteen_adversarial_controls(self):
        o, v, h = fixture()
        mutations = adversarial_controls(o, v, h)
        self.assertEqual(len(mutations), 15)
        self.assertTrue(all(x["rejected"] for x in mutations))

    def test_bool_is_not_valid_native_zero_exit(self):
        o, v, h = fixture()
        o["cases"][0]["native_exit"] = False
        with self.assertRaisesRegex(ValueError, "native exit"):
            evaluate(o, v, h)

    def test_wrong_archive_checksum_rejected_before_parse(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "archive.tar.gz"
            p.write_bytes(b"not approved")
            with self.assertRaisesRegex(ValueError, "unapproved original archive"):
                load_archive(p)

if __name__ == "__main__":
    unittest.main()
