#!/usr/bin/env python3
"""Strict provider free request counter: schema, UTC, secrets and censor traps."""
import datetime as dt
import unittest

from provider_quota import extract_free_model_daily, QuotaObservationHold

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 6, 7, 23, 45, tzinfo=UTC)
def reply(*,used=12,limit=50,remaining=38):
    return {"data":{
        "label": "PRIVATE_LABEL_NOT_ALLOWED_TO_ESCAPE",
        "key": "sk-or-v1-PRIVATE_NOT_ALLOWED_TO_ESCAPE",
        "usage": 123.45,
        "is_free_tier": False,
        "free_model_daily_requests":{
            "used": used,"limit":limit,"remaining":remaining}}}

class NativeDailyQuota(unittest.TestCase):
    def test_json_duplicate_authority_and_counter_members_are_held(self):
        import io
        from unittest.mock import patch
        import live_screen
        cases=[
            b'{"data":{"is_management_key":true,"is_management_key":false}}',
            b'{"data":{"free_model_daily_requests":{"used":49,"used":0,"limit":50,"remaining":50}}}',
            b'{"data":{},"data":{}}',
            b'{"data":{"nested":{"unknown":1,"unknown":2}}}',
        ]
        for body in cases:
            with patch("urllib.request.urlopen",return_value=io.BytesIO(body)):
                with self.assertRaises(live_screen.Hold):
                    live_screen.get_json("https://openrouter.ai/api/v1/key")
        good=b'{"data":{"is_management_key":false,"is_provisioning_key":false}}'
        with patch("urllib.request.urlopen",return_value=io.BytesIO(good)):
            self.assertFalse(live_screen.get_json("https://openrouter.ai/api/v1/key")["data"]["is_management_key"])

    def test_present_count_is_sensor_not_lease(self):
        result=extract_free_model_daily(reply(),observed_at=NOW)
        self.assertEqual((result["used"],result["limit"],result["remaining"]),(12,50,38))
        self.assertEqual(result["window_start_utc"],"2026-12-06T00:00:00Z")
        self.assertEqual(result["window_end_utc"],"2026-12-07T00:00:00Z")
        self.assertFalse(result["authorizes_inference"])
        self.assertEqual(result["lease_state"],"NOT_RESERVED")
        self.assertEqual(result["wire_retry_budget"],"UNOBSERVED")
        rendered=str(result)
        self.assertNotIn("PRIVATE_LABEL",rendered)
        self.assertNotIn("sk-or",rendered)
        self.assertNotIn("123.45",rendered)
    def test_1000_tier_is_not_assumed_from_is_free_tier(self):
        r=extract_free_model_daily(reply(used=10,limit=1000,remaining=990),observed_at=NOW)
        self.assertEqual(r["limit"],1000)
        self.assertFalse(r["authorizes_inference"])
    def test_zero_remaining_is_valid_observation_not_authorization(self):
        r=extract_free_model_daily(reply(used=50,limit=50,remaining=0),observed_at=NOW)
        self.assertEqual(r["remaining"],0)
        self.assertFalse(r["authorizes_inference"])
    def test_provider_observed_overlimit_is_exhausted_not_malformed(self):
        # Official provider docs include used>limit; remaining floors at 0.
        observed=extract_free_model_daily(
            reply(used=1004,limit=1000,remaining=0),observed_at=NOW)
        self.assertEqual(observed["used"],1004)
        self.assertEqual(observed["remaining"],0)
        self.assertFalse(observed["authorizes_inference"])
        with self.assertRaises(QuotaObservationHold):
            extract_free_model_daily(
                reply(used=1004,limit=1000,remaining=1),observed_at=NOW)
        with self.assertRaises(QuotaObservationHold):
            extract_free_model_daily(
                reply(used=1004,limit=1000,remaining=1000),observed_at=NOW)

    def test_incomplete_or_missing_counter_is_hold(self):
        for value in (None, {}, {"used":0,"limit":50},
                       {"used":0,"limit":50,"remaining":False},
                       {"used":0,"limit":50,"remaining":50.0}):
            x=reply()
            x["data"]["free_model_daily_requests"]=value
            with self.assertRaises(QuotaObservationHold):
                extract_free_model_daily(x,observed_at=NOW)
    def test_corrupted_balances_held(self):
        for used,limit,remaining in ((50,50,1),(51,50,1),(0,0,0),(-1,50,51),
                                       (0,-1,50),(5,50,-1),(0,50,51)):
            with self.assertRaises(QuotaObservationHold):
                extract_free_model_daily(reply(used=used,limit=limit,remaining=remaining),
                                         observed_at=NOW)
    def test_reset_boundary_no_intermediate_utc_assumptions(self):
        start=NOW.replace(hour=23,minute=59,second=59)
        end=start+dt.timedelta(seconds=2)
        with self.assertRaises(QuotaObservationHold):
            extract_free_model_daily(reply(),observed_at=end,request_started_at=start)
    def test_timezone_aware_boundaries_are_utc(self):
        germany=dt.timezone(dt.timedelta(hours=1))
        local=dt.datetime(2026,12,6,0,20,tzinfo=germany)
        r=extract_free_model_daily(reply(),observed_at=local)
        self.assertEqual(r["window_start_utc"],"2026-12-05T00:00:00Z")
        self.assertEqual(r["window_end_utc"],"2026-12-06T00:00:00Z")
    def test_no_naive_clock_or_backwards_duration(self):
        with self.assertRaises(QuotaObservationHold):
            extract_free_model_daily(reply(),observed_at=dt.datetime(2026,12,6,0,1))
        with self.assertRaises(QuotaObservationHold):
            extract_free_model_daily(reply(),observed_at=NOW,
                       request_started_at=NOW+dt.timedelta(seconds=1))
    def test_no_raw_provider_response_returned(self):
        result=extract_free_model_daily(reply(),observed_at=NOW)
        self.assertTrue(all(k in {"schema","source","observed_utc","window_kind",
                "window_start_utc","window_end_utc","limit","used","remaining",
                "scope","shared_ledger_coverage","lease_state","wire_retry_budget",
                "per_minute_headroom","authorizes_inference"} for k in result))
        self.assertNotIn("label",result)
        self.assertNotIn("key",result)

if __name__=="__main__":unittest.main(verbosity=2)
