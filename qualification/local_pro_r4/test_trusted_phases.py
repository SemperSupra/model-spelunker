#!/usr/bin/env python3
"""Prove phase-separated management/actor/cleanup with fake API, no secrets."""
from __future__ import annotations
import datetime as dt,json,os,tempfile,types,unittest
from pathlib import Path
import trusted_phases as phases

class FakeProvider:
    def __init__(self):self.created=0;self.disabled=0;self.inspected=0;self.disabled_observed=True
    def mint_once(self,**kwargs):
        self.created+=1
        data={"key_hash":"a"*64,"metadata":{"limit":0.01,"disabled":False,
            "expires_at":(dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=15)).isoformat()}}
        kwargs["receipt_path"].write_text(json.dumps(data))
        child=kwargs["child_key_path"]
        child.write_text("sk-or-v1-DUMMY_TEST_NOT_REAL\n")
        child.chmod(0o600)
        return data
    def disable_key(self,**kwargs):
        self.disabled+=1
    def inspect_key(self,**kwargs):
        self.inspected+=1
        return {"hash":"a"*64,"disabled":self.disabled_observed}

class FakeReader:
    def __init__(self,conflict=False):self.conflict=conflict
    def build_report(self,*a):
        return {"status":"PASS","management_credential_present":True,"matching_keys":[{"hash":"old"}] if self.conflict else []}

class PhaseTests(unittest.TestCase):
    def setUp(self):
        self.old=dict(os.environ)
        os.environ.update({"GITHUB_REF":"refs/heads/main","GITHUB_RUN_ATTEMPT":"1",
                           "GITHUB_SHA":"f"*40,
                           "OPENROUTER_MANAGEMENT_KEY":"ONLY_FAKE_MANAGEMENT_CREDENTIAL"})
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.args=types.SimpleNamespace(run_id="47619891989",subject=self.root,
          canonical=self.root,donor=self.root,preflight=self.root,
          expected_subject_sha="b"*40,native_python=self.root/"venv/bin/python",
          temporary=self.root/"run")
        self.save_admit=phases._admit_sources
        phases._admit_sources=lambda *_:None
        self.provider=FakeProvider()
    def tearDown(self):
        phases._admit_sources=self.save_admit
        os.environ.clear();os.environ.update(self.old)
        self.tmp.cleanup()
    def mint(self,conflict=False):
        return phases.mint(self.args,key_module=self.provider,read_module=FakeReader(conflict),
                           quota_release=lambda _:True)  # synthetic only, never production
    def actor(self,valid=True,invoke_error=False):
        os.environ.pop("OPENROUTER_MANAGEMENT_KEY",None)
        def run(cmd,root,env):
            self.assertNotIn("OPENROUTER_MANAGEMENT_KEY",env)
            self.assertNotIn("GITHUB_TOKEN",env)
            self.assertNotIn("OPENAI_API_KEY",env)
            self.assertEqual(env["OPENROUTER_API_KEY"],"sk-or-v1-DUMMY_TEST_NOT_REAL")
            self.assertIn("--workcell-commit",cmd)
            self.assertEqual(cmd[cmd.index("--workcell-commit")+1],"f"*40)
            if invoke_error:raise RuntimeError("DON'T PRINT ANY SECRET")
            path=self.args.temporary/"r4-interview"
            path.mkdir()
            (path/"summary.json").write_text(json.dumps({"status":"SCREEN_COMPLETE" if valid else "SCREEN_CENSORED",
                "observed_model_call_starts":2,"case_results":[{},{}]}))
            return types.SimpleNamespace(returncode=0)
        return phases.actor(self.args,invoke=run)
    def cleanup(self):
        os.environ["OPENROUTER_MANAGEMENT_KEY"]="ONLY_FAKE_MANAGEMENT_CREDENTIAL"
        return phases.cleanup(self.args,key_module=self.provider)
    def test_readonly_management_preflight_cannot_mint_or_infer(self):
        record=phases.preflight(self.args,read_module=FakeReader())
        self.assertEqual(record["state"],"READ_ONLY_PREFLIGHT_PASS")
        self.assertTrue(record["management_authenticated_read_only"])
        self.assertEqual(record["matching_key_count"],0)
        self.assertEqual(record["management_write_scope"],"UNOBSERVED")
        self.assertEqual(record["account_free_daily_usage"],"UNOBSERVED")
        self.assertEqual(record["shared_quota_lease"],"NOT_RESERVED")
        self.assertFalse(record["mutation_performed"])
        self.assertEqual(self.provider.created,0)
        for name in ("r4-inference-private.key","r4-child-state-private.json"):
            self.assertFalse((self.args.temporary/name).exists())
        text=(self.args.temporary/"r4-management-preflight-allowlisted.json").read_text()
        self.assertNotIn("ONLY_FAKE_MANAGEMENT_CREDENTIAL",text)
        self.assertNotIn('"hash"',text)
    def test_readonly_inventory_conflict_is_a_reconcile_not_a_mint(self):
        output=phases.preflight(self.args,read_module=FakeReader(conflict=True))
        self.assertEqual(output["state"],"EXISTING_KEY_RECONCILE")
        self.assertEqual(output["matching_key_count"],1)
        self.assertEqual(self.provider.created,0)
        text=(self.args.temporary/"r4-management-preflight-allowlisted.json").read_text()
        self.assertNotIn('"hash"',text)
        self.assertNotIn("old",text)
    def test_missing_management_credential_blocks_even_readonly_preflight(self):
        os.environ.pop("OPENROUTER_MANAGEMENT_KEY",None)
        with self.assertRaises(phases.Boundary):
            phases.preflight(self.args,read_module=FakeReader())
        self.assertEqual(self.provider.created,0)
    def test_readonly_preflight_replay_does_not_replace_receipt(self):
        phases.preflight(self.args,read_module=FakeReader())
        with self.assertRaises(phases.Boundary):
            phases.preflight(self.args,read_module=FakeReader())
        self.assertEqual(self.provider.created,0)
    def test_unverified_management_preflight_fails_closed(self):
        class Bad:
            def build_report(self,*a):
                return {"status":"PASS","matching_keys":[]}
        with self.assertRaises(phases.Boundary):
            phases.preflight(self.args,read_module=Bad())
        self.assertEqual(self.provider.created,0)
    def test_readonly_preflight_forbidden_on_untrusted_branch(self):
        os.environ["GITHUB_REF"]="refs/heads/PR_SOURCE"
        with self.assertRaises(phases.Boundary):
            phases.preflight(self.args,read_module=FakeReader())
        self.assertEqual(self.provider.created,0)

    def test_exact_three_process_lifetimes_and_verified_cleanup(self):
        m=self.mint()
        self.assertEqual(m["state"],"CHILD_MINTED_VERIFIED")
        self.assertTrue((self.args.temporary/"r4-inference-private.key").exists())
        a=self.actor()
        self.assertEqual(a["status"],"SCREEN_COMPLETE")
        self.assertFalse(a["management_key_present"])
        c=self.cleanup()
        self.assertEqual(c["state"],"DISABLED_VERIFIED")
        self.assertEqual((self.provider.created,self.provider.disabled,self.provider.inspected),(1,1,1))
        self.assertFalse((self.args.temporary/"r4-inference-private.key").exists())
        self.assertFalse((self.args.temporary/"r4-child-state-private.json").exists())
        for file in ("r4-actor-phase-allowlisted.json","r4-child-final-allowlisted.json"):
            body=(self.args.temporary/file).read_text()
            self.assertNotIn("ONLY_FAKE_MANAGEMENT",body)
            self.assertNotIn("DUMMY_TEST_NOT_REAL",body)
    def test_actor_failure_still_allows_management_cleanup_later(self):
        self.mint()
        a=self.actor(invoke_error=True)
        self.assertEqual(a["status"],"ACTOR_ERROR_CENSORED")
        self.assertEqual(self.provider.disabled,0)
        c=self.cleanup()
        self.assertEqual(c["state"],"DISABLED_VERIFIED")
    def test_missing_protected_workcell_sha_censors_actor_before_inference(self):
        self.mint()
        os.environ.pop("OPENROUTER_MANAGEMENT_KEY",None)
        os.environ.pop("GITHUB_SHA",None)
        with self.assertRaises(phases.Boundary) as e:
            phases.actor(self.args,invoke=lambda *_:None)
        self.assertIn("PROTECTED_GITHUB_WORKCELL_COMMIT_UNOBSERVED",str(e.exception))
        self.assertEqual(self.cleanup()["state"],"DISABLED_VERIFIED")
    def test_actor_cannot_start_with_management_env(self):
        self.mint()
        with self.assertRaises(phases.Boundary):phases.actor(self.args,invoke=lambda *_:None)
        self.assertEqual(self.cleanup()["state"],"DISABLED_VERIFIED")
    def test_same_run_credential_state_does_not_double_mint(self):
        self.mint()
        with self.assertRaises(phases.Boundary):self.mint()
        self.assertEqual(self.provider.created,1)
        self.cleanup()
    def test_live_key_mint_requires_external_shared_quota_release_first(self):
        with self.assertRaises(phases.Boundary) as e:
            phases.mint(self.args,key_module=self.provider,read_module=FakeReader())
        self.assertIn("AD20_SHARED_QUOTA_LEASE_REQUIRED_BEFORE_KEY_MINT",str(e.exception))
        self.assertEqual(self.provider.created,0)
        self.assertFalse((self.args.temporary/"r4-child-state-private.json").exists())
        self.assertFalse((self.args.temporary/"r4-inference-private.key").exists())

    def test_conflict_preflight_never_mints(self):
        with self.assertRaises(phases.Boundary):self.mint(conflict=True)
        self.assertEqual(self.provider.created,0)
    def test_nonmain_rejected_before_provider_mutation(self):
        os.environ["GITHUB_REF"]="refs/heads/feature"
        with self.assertRaises(phases.Boundary):self.mint()
        self.assertEqual(self.provider.created,0)
    def test_disabled_report_must_be_verified_not_inferred(self):
        self.mint()
        self.provider.disabled_observed=False
        c=self.cleanup()
        self.assertEqual(c["state"],"DISABLE_UNVERIFIED")
        self.assertFalse((self.args.temporary/"r4-inference-private.key").exists())
        self.assertEqual((self.provider.disabled,self.provider.inspected),(1,1))
    def test_ambiguous_mint_no_hash_must_remain_unknown(self):
        self.args.temporary.mkdir()
        (self.args.temporary/"r4-child-state-private.json").write_text(
            json.dumps({"state":"UNKNOWN_CREATE_OUTCOME","run_id":"r4-47619891989"}))
        c=self.cleanup()
        self.assertEqual(c["state"],"UNKNOWN_CREATE_NO_HASH")
        self.assertEqual(self.provider.disabled,0)
    def test_no_mint_is_not_fake_cleanup_success(self):
        c=self.cleanup()
        self.assertEqual(c["state"],"NOT_MINTED")
        self.assertEqual(self.provider.created,0)
    def test_child_without_receipt_is_orphan_and_deleted(self):
        self.args.temporary.mkdir()
        f=self.args.temporary/"r4-inference-private.key"
        f.write_text("sk-or-v1-DUMMY_TEST_NOT_REAL\n")
        c=self.cleanup()
        self.assertEqual(c["state"],"ORPHAN_CHILD_WITHOUT_RECEIPT")
        self.assertFalse(f.exists())
    def test_bad_process_exit_does_not_make_synthetic_screen_complete(self):
        self.mint()
        os.environ.pop("OPENROUTER_MANAGEMENT_KEY",None)
        def run(cmd,root,env):
            folder=self.args.temporary/"r4-interview"
            folder.mkdir()
            (folder/"summary.json").write_text(json.dumps({"status":"SCREEN_COMPLETE",
                    "observed_model_call_starts":2,"case_results":[{},{}]}))
            return types.SimpleNamespace(returncode=3)
        response=phases.actor(self.args,invoke=run)
        self.assertEqual(response["status"],"EVIDENCE_CONFLICT_HOLD")
        self.assertEqual(self.cleanup()["state"],"DISABLED_VERIFIED")
    def test_zero_real_model_calls_stays_unqualified(self):
        self.mint()
        os.environ.pop("OPENROUTER_MANAGEMENT_KEY",None)
        def run(cmd,root,env):
            folder=self.args.temporary/"r4-interview"
            folder.mkdir()
            (folder/"summary.json").write_text(json.dumps({"status":"SCREEN_COMPLETE",
                    "observed_model_call_starts":0,"case_results":[{},{}]}))
            return types.SimpleNamespace(returncode=0)
        response=phases.actor(self.args,invoke=run)
        self.assertEqual(response["status"],"EVIDENCE_CONFLICT_HOLD")
        self.assertEqual(self.cleanup()["state"],"DISABLED_VERIFIED")
if __name__=="__main__":unittest.main(verbosity=2)
