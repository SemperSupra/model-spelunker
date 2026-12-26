"""Adversarial accounting, missingness and privacy controls for response usage."""

import json
from types import SimpleNamespace
import unittest

from qualification.adapters.response_usage_observations import (
    MAX_TOKEN_COUNT, NORMALIZED_USAGE_KEYS, USAGE_LIMIT, ResponseUsageObserver,
)


CANARY = "PRIVATE_RESPONSE_USAGE_CANARY_paths_prompts_arguments_secrets"


def usage(**overrides):
    return SimpleNamespace(**{
        "input": 11, "output": 7, "cache_read": 0, "cache_write": 0, **overrides,
    })


class ResponseUsageObservationTests(unittest.TestCase):
    def setUp(self):
        self.observer = ResponseUsageObserver()

    def snapshot(self, observer=None):
        result = (observer or self.observer).snapshot()
        self.assertEqual(
            result["finalization_event_count"],
            sum(row["finalization_count"] for row in result["calls"])
            + result["unbound_finalization_count"]
            + result["omitted_finalization_count"],
        )
        self.assertEqual(len(result["calls"]), min(result["started_call_count"], USAGE_LIMIT))
        self.assertEqual(result["omitted_call_count"], max(result["started_call_count"] - USAGE_LIMIT, 0))
        self.assertEqual(result["wire_field_presence"], "unknown")
        self.assertEqual(result["provider_consumption_total"], "not-established")
        self.assertNotIn(CANARY, json.dumps(result, allow_nan=False))
        return result

    def test_unique_local_indices_and_normalized_cache_semantics(self):
        self.assertEqual(self.snapshot()["calls"], [])
        first, second = self.observer.start(), self.observer.start()
        self.assertEqual((first, second), (1, 2))
        # Finalization order must not change the locally assigned call identity.
        self.observer.observe(second, usage(input=0, output=0, cache_read=0))
        self.observer.observe(first, usage(input=8, cache_read=3))
        rows = self.snapshot()["calls"]
        self.assertEqual([r["call_index"] for r in rows], [1, 2])
        self.assertEqual([r["usage_state"] for r in rows], ["observed", "observed"])
        self.assertEqual(rows[0]["normalized_usage"], {"input": 8, "output": 7, "cache_read": 3, "cache_write": 0})
        self.assertEqual(rows[1]["normalized_usage"], dict.fromkeys(NORMALIZED_USAGE_KEYS, 0))
        self.assertNotIn("total_tokens", rows[0])

    def test_same_and_conflicting_duplicate_finalizations_remove_numeric_claim(self):
        for second_usage in (usage(), usage(input=900), None, usage(output=-1)):
            with self.subTest(second_usage=second_usage):
                observer = ResponseUsageObserver()
                index = observer.start()
                observer.observe(index, usage())
                self.assertIn("normalized_usage", observer.snapshot()["calls"][0])
                observer.observe(index, second_usage)
                observer.observe(index, usage())
                row = self.snapshot(observer)["calls"][0]
                self.assertEqual(row, {"call_index": 1, "finalization_count": 3, "usage_state": "ambiguous"})

    def test_missing_usage_is_distinct_from_unfinished_call(self):
        first, second = self.observer.start(), self.observer.start()
        self.observer.observe(first, None)
        self.assertEqual(self.snapshot()["calls"], [
            {"call_index": first, "finalization_count": 1, "usage_state": "missing"},
            {"call_index": second, "finalization_count": 0, "usage_state": "unfinished"},
        ])
        # A later duplicate cannot turn the first unknown response into a known one.
        self.observer.observe(first, usage())
        self.assertEqual(self.snapshot()["calls"][0]["usage_state"], "ambiguous")

    def test_invalid_numeric_fields_are_never_coerced_or_retained(self):
        invalid = (-1, True, False, 1.0, float("nan"), float("inf"),
                   str(11), CANARY, MAX_TOKEN_COUNT + 1, None, [], {})
        for key in NORMALIZED_USAGE_KEYS:
            for value in invalid:
                with self.subTest(key=key, value_type=type(value).__name__):
                    observer = ResponseUsageObserver()
                    observer.observe(observer.start(), usage(**{key: value}))
                    self.assertEqual(self.snapshot(observer)["calls"][0], {
                        "call_index": 1, "finalization_count": 1, "usage_state": "invalid",
                    })
        index = self.observer.start()
        self.observer.observe(index, usage(input=MAX_TOKEN_COUNT))
        self.assertEqual(self.snapshot()["calls"][0]["normalized_usage"]["input"], MAX_TOKEN_COUNT)

    def test_missing_attributes_mappings_and_attribute_errors_stay_invalid(self):
        class BrokenUsage:
            @property
            def input(self):
                raise ValueError(CANARY)

        class IntegerSubclass(int):
            pass

        values = (object(), {}, {"input": 11, "output": 7, "cache_read": 0, "cache_write": 0},
                  SimpleNamespace(input=11, output=7, cache_read=0), BrokenUsage(),
                  usage(input=IntegerSubclass(11)))
        for value in values:
            with self.subTest(value_type=type(value).__name__):
                observer = ResponseUsageObserver()
                observer.observe(observer.start(), value)
                self.assertEqual(self.snapshot(observer)["calls"][0]["usage_state"], "invalid")

    def test_unbound_finalization_is_not_reassigned_to_a_later_start(self):
        for index in (1, 0, -1, True, False, 1.0, "1", None, [], {}, CANARY):
            self.observer.observe(index, usage())
        self.assertEqual(self.snapshot()["unbound_finalization_count"], 11)
        self.assertEqual(self.observer.start(), 1)
        self.assertEqual(self.snapshot()["calls"][0]["usage_state"], "unfinished")
        self.observer.observe(2, usage())
        self.assertEqual(self.observer.start(), 2)
        self.observer.observe(1, usage())
        snapshot = self.snapshot()
        self.assertEqual(snapshot["unbound_finalization_count"], 12)
        self.assertEqual(snapshot["calls"][1]["usage_state"], "unfinished")

    def test_overflow_retains_only_counts_without_reading_usage(self):
        inspected = []

        class NeverInspect:
            def __getattribute__(self, name):
                inspected.append(name)
                raise AssertionError("overflow payload must never be inspected")

        for _ in range(USAGE_LIMIT + 7):
            index = self.observer.start()
            self.observer.observe(index, usage() if index <= USAGE_LIMIT else NeverInspect())
        # Unknown repetitions beyond the retention limit cannot become known totals.
        self.observer.observe(USAGE_LIMIT + 7, NeverInspect())
        snapshot = self.snapshot()
        self.assertEqual(snapshot["started_call_count"], 31)
        self.assertEqual(snapshot["finalization_event_count"], 32)
        self.assertEqual(snapshot["omitted_call_count"], 7)
        self.assertEqual(snapshot["omitted_finalization_count"], 8)
        self.assertEqual(inspected, [])
        self.assertEqual([r["call_index"] for r in snapshot["calls"]], list(range(1, 25)))
        self.assertLess(len(json.dumps(snapshot)), 8192)

    def test_privacy_allowlist_and_detached_snapshots(self):
        native = usage(raw=CANARY, model=CANARY, text=CANARY, path=CANARY,
                       arguments={"secret": CANARY}, response_id=CANARY)
        original = vars(native).copy()
        self.observer.observe(self.observer.start(), native)
        snapshot = self.snapshot()
        self.assertEqual(vars(native), original)
        self.assertEqual(set(snapshot["calls"][0]["normalized_usage"]), set(NORMALIZED_USAGE_KEYS))
        native.input = 999
        snapshot["calls"][0]["normalized_usage"]["input"] = 777
        snapshot["calls"][0]["usage_state"] = CANARY
        snapshot["calls"].append({"private": CANARY})
        self.assertEqual(self.snapshot()["calls"][0]["normalized_usage"]["input"], 11)


if __name__ == "__main__":
    unittest.main(verbosity=2)
