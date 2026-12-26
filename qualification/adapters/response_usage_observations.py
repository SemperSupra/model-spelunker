"""Bounded native-normalized usage before response enforcement or refusal.

Indices identify local provider invocations, not authenticated network requests.
OpenWorker's normalized input excludes cached input, and native defaults may
turn absent wire fields into zero. These observations therefore establish
neither wire-field presence nor total provider consumption. Existing canonical
assistant-event totals are deliberately outside this passive observer.
"""

from __future__ import annotations

from typing import Any


USAGE_LIMIT = 24  # The adapter's largest admitted iteration budget.
MAX_TOKEN_COUNT = 2**53 - 1  # Retain only exactly representable JSON integers.
NORMALIZED_USAGE_KEYS = ("input", "output", "cache_read", "cache_write")


class ResponseUsageObserver:
    def __init__(self) -> None:
        self.started_call_count = 0
        self.finalization_event_count = 0
        self.unbound_finalization_count = 0
        self.omitted_finalization_count = 0
        self._calls: list[dict[str, Any]] = []

    def start(self) -> int:
        """Assign one task-local call index without retaining its request."""
        self.started_call_count += 1
        if len(self._calls) < USAGE_LIMIT:
            self._calls.append({
                "call_index": self.started_call_count,
                "finalization_count": 0,
                "usage_state": "unfinished",
            })
        return self.started_call_count

    @staticmethod
    def _normalized(usage: Any) -> dict[str, int] | None:
        values: dict[str, int] = {}
        for key in NORMALIZED_USAGE_KEYS:
            try:
                value = getattr(usage, key)
            except Exception:
                # Never retain arbitrary values, exception classes or messages.
                return None
            if type(value) is not int or not 0 <= value <= MAX_TOKEN_COUNT:
                return None
            values[key] = value
        return values

    def observe(self, call_index: int, usage: Any) -> None:
        """Retain one finalized turn's normalized usage before enforcement.

        A second finalization for a retained call makes that call ambiguous,
        even when the values agree. It never contributes another numeric row.
        Overflow and unbound observations retain counts only, not payloads.
        """
        self.finalization_event_count += 1
        if (type(call_index) is not int or call_index < 1
                or call_index > self.started_call_count):
            self.unbound_finalization_count += 1
            return
        if call_index > USAGE_LIMIT:
            self.omitted_finalization_count += 1
            return

        row = self._calls[call_index - 1]
        row["finalization_count"] += 1
        if row["finalization_count"] != 1:
            row["usage_state"] = "ambiguous"
            row.pop("normalized_usage", None)
            return
        if usage is None:
            row["usage_state"] = "missing"
            return
        normalized = self._normalized(usage)
        if normalized is None:
            row["usage_state"] = "invalid"
            return
        row["usage_state"] = "observed"
        row["normalized_usage"] = normalized

    def snapshot(self) -> dict[str, Any]:
        calls = []
        for row in self._calls:
            copied = dict(row)
            if "normalized_usage" in copied:
                copied["normalized_usage"] = dict(copied["normalized_usage"])
            calls.append(copied)
        return {
            "version": "openworker-response-usage-v1",
            "limit": USAGE_LIMIT,
            "usage_source": "native-normalized",
            "wire_field_presence": "unknown",
            "provider_consumption_total": "not-established",
            "started_call_count": self.started_call_count,
            "finalization_event_count": self.finalization_event_count,
            "unbound_finalization_count": self.unbound_finalization_count,
            "omitted_call_count": max(self.started_call_count - USAGE_LIMIT, 0),
            "omitted_finalization_count": self.omitted_finalization_count,
            "calls": calls,
        }
