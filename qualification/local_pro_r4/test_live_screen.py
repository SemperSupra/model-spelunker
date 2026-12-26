#!/usr/bin/env python3
"""Independent R4 receipt classifier controls; no model/network calls."""
import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import live_screen
MODEL="recursive/flint-v1.1:free"
def receipt(*,success=False,rounds=1,exit=0,verifier=1,errors=None,cost=0,resolved=None,timed_out=False,byok=None):
    workload={"model_calls_started":rounds,"resolved_models":[MODEL] if resolved is None else resolved,
              "is_byok_values":[False] if byok is None else byok}
    if cost is not None:workload["provider_reported_cost_total"]=cost
    return {"observation":{"success":success,"verifier_exit_code":verifier,
        "candidate_exit_code":exit,"timed_out":timed_out,
        "engine_error_types":errors or [],"workload":workload}}
class VerdictTests(unittest.TestCase):
    def test_exact_good_is_accepted(self):
        self.assertEqual(live_screen.verdict(receipt(success=True,verifier=0),MODEL),"TASK_ACCEPTED")
    def test_wrong_semantics_stays_failure(self):
        self.assertEqual(live_screen.verdict(receipt(),MODEL),"TASK_SEMANTIC_FAIL")
    def test_rate_limit_is_censored_even_if_other_fields_claim_success(self):
        self.assertEqual(live_screen.verdict(receipt(success=True,verifier=0,errors=["RateLimitError"]),MODEL),
                         "PROVIDER_RATE_LIMIT_CENSORED")
    def test_provider_drift_is_not_semantic_failure(self):
        self.assertEqual(live_screen.verdict(receipt(resolved=["not-selected"]),MODEL),
                         "PROVIDER_MODEL_DRIFT_CENSORED")
    def test_nonzero_cost_is_an_absolute_veto(self):
        self.assertEqual(live_screen.verdict(receipt(success=True,verifier=0,cost=0.00001),MODEL),
                         "BILLING_POLICY_VIOLATION")
    def test_missing_model_calls_and_timeout_censored(self):
        self.assertEqual(live_screen.verdict(receipt(rounds=0),MODEL),"NO_MODEL_COMPLETION_CENSORED")
        self.assertEqual(live_screen.verdict(receipt(timed_out=True),MODEL),"TIMEOUT_CENSORED")
    def test_provenance_and_billing_missing_never_count_as_accepted(self):
        for fields,expected in [
            ({"cost":None},"BILLING_EVIDENCE_UNOBSERVED"),
            ({"resolved":[]},"PROVIDER_MODEL_UNOBSERVED_CENSORED"),
            ({"byok":[]},"BYOK_OR_ROUTE_EVIDENCE_UNOBSERVED"),
            ({"byok":[False,True]},"BYOK_OR_ROUTE_EVIDENCE_UNOBSERVED"),
            ({"byok":[True]},"BYOK_OR_ROUTE_EVIDENCE_UNOBSERVED"),
            ({"rounds":True},"NO_MODEL_COMPLETION_CENSORED"),
            ({"rounds":-1},"NO_MODEL_COMPLETION_CENSORED"),
        ]:
            with self.subTest(fields=fields):
                self.assertEqual(live_screen.verdict(receipt(success=True,verifier=0,**fields),MODEL),expected)
    def test_invalid_finite_and_nonfinite_costs_are_vetoed(self):
        for cost in (float("nan"),float("inf"),float("-inf"),-0.01,True,"0",0.00001):
            with self.subTest(cost=repr(cost)):
                self.assertEqual(live_screen.verdict(receipt(success=True,verifier=0,cost=cost),MODEL),
                                 "BILLING_POLICY_VIOLATION")
    def test_execution_error_is_not_semantic_failure(self):
        self.assertEqual(live_screen.verdict(receipt(exit=1),MODEL),"EXECUTION_ERROR_CENSORED")
if __name__=="__main__":unittest.main(verbosity=2)
