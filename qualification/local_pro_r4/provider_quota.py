#!/usr/bin/env python3
"""OpenRouter /key FREE daily allowance sensor (not a quota lease).

OpenRouter documents free_model_daily_requests in the authenticated GET /key
reply as the shared free-model count for the current UTC day. This function
does NOT authorize inference and cannot prove external consumer commitments,
per-minute headroom, token-pool caps or SDK wire retries.
"""
from __future__ import annotations

import datetime as dt
from typing import Any


class QuotaObservationHold(ValueError):
    """Missing, inconsistent, or stale provider-native quota evidence."""


def extract_free_model_daily(
    response: dict[str, Any],
    *,
    observed_at: dt.datetime,
    request_started_at: dt.datetime | None = None,
) -> dict[str, Any]:
    if not isinstance(response, dict) or not isinstance(response.get("data"), dict):
        raise QuotaObservationHold("KEY_DATA_UNOBSERVED")
    data = response["data"]
    native = data.get("free_model_daily_requests")
    if not isinstance(native, dict):
        raise QuotaObservationHold("FREE_MODEL_DAILY_COUNTER_UNOBSERVED")
    counts: dict[str, int] = {}
    for key in ("used", "limit", "remaining"):
        value = native.get(key)
        if type(value) is not int or value < 0:
            raise QuotaObservationHold("FREE_MODEL_COUNTER_INVALID_"+key.upper())
        counts[key] = value
    # Provider usage can exceed the tier ceiling (official Limits example
    # reports used=1004 against limit=1000). Remaining is floored at zero.
    # This still records exhausted capacity and NEVER authorizes inference.
    if counts["limit"] <= 0 or counts["remaining"] != max(
        0, counts["limit"] - counts["used"]
    ):
        raise QuotaObservationHold("FREE_MODEL_COUNTER_INCONSISTENT")
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise QuotaObservationHold("PROVIDER_OBSERVATION_CLOCK_NAIVE")
    now = observed_at.astimezone(dt.timezone.utc)
    if request_started_at is not None:
        if request_started_at.tzinfo is None or request_started_at.utcoffset() is None:
            raise QuotaObservationHold("PROVIDER_REQUEST_CLOCK_NAIVE")
        started = request_started_at.astimezone(dt.timezone.utc)
        if started > now or started.date() != now.date():
            raise QuotaObservationHold("PROVIDER_REQUEST_SPANS_UTC_RESET")
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + dt.timedelta(days=1)
    return {
        "schema": "r4-openrouter-free-daily-observation-v1",
        "source": "OpenRouter /api/v1/key free_model_daily_requests",
        "observed_utc": now.isoformat().replace("+00:00", "Z"),
        "window_kind": "provider-documented-utc-day",
        "window_start_utc": start.isoformat().replace("+00:00", "Z"),
        "window_end_utc": end.isoformat().replace("+00:00", "Z"),
        "limit": counts["limit"],
        "used": counts["used"],
        "remaining": counts["remaining"],
        "scope": "provider-reported-account-free-model-daily-shared",
        "shared_ledger_coverage": "UNOBSERVED",
        "lease_state": "NOT_RESERVED",
        "wire_retry_budget": "UNOBSERVED",
        "per_minute_headroom": "UNOBSERVED",
        "authorizes_inference": False,
    }
