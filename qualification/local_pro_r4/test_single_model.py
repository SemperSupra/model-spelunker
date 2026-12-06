#!/usr/bin/env python3
"""R4 first actual actor interview admission and single-model control tests."""
import json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import live_screen
from core import COHORT,Hold

class SingleModelAdmission(unittest.TestCase):
    def patch_get(self,management=False,catalog=True):
        calls=[]
        def get(url,key=None):
            calls.append(url)
            if url.endswith("/key"):return {"data":{"is_management_key":management,"is_provisioning_key":False,
                "free_model_daily_requests":{"used":4,"limit":50,"remaining":46}}}
            return {"data":[{"id":COHORT[1],"pricing":{"prompt":"0","completion":"0"},
                "supported_parameters":["tools"],"context_length":1_000_000}] if catalog else []}
        return get,calls
    def test_exact_selected_free_model_only(self):
        old=live_screen.get_json
        try:
            mock,calls=self.patch_get()
            live_screen.get_json=mock
            out=live_screen.admit("DUMMY_NEVER_LOGGED",COHORT[1])
            self.assertEqual(len(out["models"]),1)
            self.assertEqual(out["models"][0]["model_id"],COHORT[1])
            self.assertEqual(out["logical_attempt_budget"],8)
            self.assertEqual(out["native_free_daily"]["remaining"],46)
            self.assertEqual(out["shared_quota_lease"],"NOT_RESERVED")
            self.assertEqual(out["inference_admission"],"NOT_ISSUED_BY_THIS_SENSOR")
            self.assertEqual(len(calls),2)
        finally:live_screen.get_json=old
    def test_daily_sensor_can_never_self_issue_shared_account_lease(self):
        old=live_screen.get_json
        try:
            mock,_=self.patch_get()
            live_screen.get_json=mock
            admission=live_screen.admit("DUMMY_NEVER_LOGGED",COHORT[1])
            self.assertEqual(admission["shared_quota_lease"],"NOT_RESERVED")
            self.assertEqual(admission["wire_level_attempt_budget"],"UNOBSERVED")
            with self.assertRaises(Hold) as e:
                live_screen.require_live_lease(admission)
            self.assertIn("SHARED_QUOTA_LEASE_AND_WIRE_ATTEMPT_PERMIT_UNPROVEN",str(e.exception))
        finally:
            live_screen.get_json=old
    def test_missing_provisioning_key_claim_fails_closed(self):
        old=live_screen.get_json
        try:
            mock,calls=self.patch_get()
            def incomplete(url,key=None):
                response=mock(url,key)
                if url.endswith("/key"):
                    response["data"].pop("is_provisioning_key",None)
                return response
            live_screen.get_json=incomplete
            with self.assertRaises(Hold) as e:
                live_screen.admit("DUMMY_NEVER_LOGGED",COHORT[1])
            self.assertIn("PROVISIONING_KEY_NOT_ADMITTED",str(e.exception))
            self.assertEqual(len(calls),1)
        finally:
            live_screen.get_json=old
    def test_native_task_main_references_release_guard_before_cells(self):
        source=(Path(__file__).parent/"live_screen.py").read_text()
        self.assertLess(source.index("require_live_lease(admission)"),
                        source.index('cells=[(args.model,"none")'))

    def test_management_key_must_not_infer(self):
        old=live_screen.get_json
        try:
            mock,calls=self.patch_get(management=True)
            live_screen.get_json=mock
            with self.assertRaises(Hold) as e:
                live_screen.admit("DUMMY",COHORT[1])
            self.assertIn("MANAGEMENT_KEY_CANNOT_INFER",str(e.exception))
            self.assertEqual(len(calls),1)
        finally:live_screen.get_json=old
    def test_missing_model_never_admitted(self):
        old=live_screen.get_json
        try:
            live_screen.get_json=self.patch_get(catalog=False)[0]
            with self.assertRaises(Hold):
                live_screen.admit("DUMMY",COHORT[1])
        finally:live_screen.get_json=old
    def test_no_model_calls_censor_before_other_arm(self):
        # Source-only safety contract independent of provider availability.
        source=(Path(__file__).parent/"live_screen.py").read_text()
        self.assertIn('result["abort_after"]="UNOBSERVED_CALL_COUNT"',source)
        self.assertIn('cells=[(args.model,"none"),(args.model,"source-index")]',source)
        self.assertIn('if starts>8:raise Hold("LOGICAL_MODEL_CALLS_EXCEEDED")',source)

if __name__=="__main__":unittest.main(verbosity=2)
