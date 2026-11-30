"""Focused fail-first engine error marker parser controls (no inference)."""
import json
import unittest
from qualification.run_task import engine_error_types, has_engine_error_event


def marker(value):
    return "OPENWORKER_EVENT=" + json.dumps(value)


class ErrorMarkerParserTests(unittest.TestCase):
    def test_explicit_error_with_empty_label_is_still_detected(self):
        for value in ("", "  ", "\t\n"):
            with self.subTest(value=value):
                out = marker({"type": "EventType.ERROR", "error_type": value})
                self.assertTrue(has_engine_error_event(out))
                self.assertEqual(engine_error_types(out), ["unspecified"])

    def test_nonobject_json_does_not_mask_later_valid_error(self):
        for value in (None, [], 7, "invalid"):
            with self.subTest(value=value):
                out = marker(value) + "\n" + marker({"type": "EventType.ERROR", "error_type": "TEST"})
                self.assertEqual(engine_error_types(out), ["TEST"])
                self.assertTrue(has_engine_error_event(out))

    def test_missing_and_null_label_are_detected(self):
        for event in ({"type": "EventType.ERROR"}, {"type": "EventType.ERROR", "error_type": None}):
            self.assertEqual(engine_error_types(marker(event)), ["unspecified"])

    def test_distinct_labels_are_preserved(self):
        out = "\n".join(marker({"type": "EventType.ERROR", "error_type": s}) for s in ("A", "A", "B"))
        self.assertEqual(engine_error_types(out), ["A", "B"])

    def test_clean_and_nonerror_markers_remain_nonerrors(self):
        self.assertFalse(has_engine_error_event("ordinary text\n" + marker({"type": "EventType.TOOL_FINISHED"})))
        self.assertFalse(has_engine_error_event("OPENWORKER_EVENT={bad json"))
