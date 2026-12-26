#!/usr/bin/env python3
"""Prove the managed child key's same-run cleanup without real credentials."""
import datetime as dt,json,os,tempfile,types,unittest
from pathlib import Path
import trusted_gate as gate

class Donor:
    def __init__(self):self.created=0;self.disabled=0;self.inspected=0
    def mint_once(self,**kwargs):
        self.created+=1
        rec={"key_hash":"a"*64,"metadata":{"limit":0.01,"disabled":False,
             "expires_at":(dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=15)).isoformat()}}
        kwargs["receipt_path"].write_text(json.dumps(rec))
        file=kwargs["child_key_path"]
        file.write_text("sk-or-v1-DUMMY_TEST_NOT_REAL\n")
        file.chmod(0o600)
        return rec
    def disable_key(self,**kwargs):self.disabled+=1
    def inspect_key(self,**kwargs):
        self.inspected+=1
        return {"hash":"a"*64,"disabled":True}

class Reader:
    def __init__(self,existing=False):self.existing=existing
    def build_report(self,*args):
        return {"status":"PASS","matching_keys":[{"hash":"old"}] if self.existing else []}

class SameRun(unittest.TestCase):
    def setUp(self):
        self.old=dict(os.environ)
        os.environ.update({"GITHUB_REF":"refs/heads/main","GITHUB_RUN_ATTEMPT":"1",
            "OPENROUTER_MANAGEMENT_KEY":"ONLY_FAKE_TEST_KEY"})
        self.original=gate._admit_sources
        gate._admit_sources=lambda *_:None
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
    def tearDown(self):
        gate._admit_sources=self.original
        os.environ.clear();os.environ.update(self.old)
        self.temp.cleanup()
    def execute(self,donor,reader,invoke):
        return gate.execute(run_id="47619891989",subject=self.root,
            canonical=self.root,donor=self.root,preflight=self.root,
            expected_subject="e"*40,native_python=self.root/"python",
            temporary=self.root/"r4-work",key_module=donor,read_module=reader,invoke=invoke)
    def test_completed_work_cleans_up_and_hides_management(self):
        donor=Donor()
        def actor(cmd,root,env):
            self.assertNotIn("OPENROUTER_MANAGEMENT_KEY",env)
            self.assertEqual(env["OPENROUTER_API_KEY"],"sk-or-v1-DUMMY_TEST_NOT_REAL")
            folder=self.root/"r4-work/r4-interview"
            folder.mkdir()
            (folder/"summary.json").write_text(json.dumps({"status":"SCREEN_COMPLETE",
                    "observed_model_call_starts":4,"case_results":[{},{}]}))
            return types.SimpleNamespace(returncode=0)
        outcome=self.execute(donor,Reader(),actor)
        self.assertEqual(outcome["status"],"SCREEN_COMPLETE")
        self.assertEqual(outcome["cleanup"],"DISABLED_VERIFIED")
        self.assertEqual((donor.created,donor.disabled,donor.inspected),(1,1,1))
        self.assertFalse((self.root/"r4-work/r4-inference-private.key").exists())
        self.assertFalse((self.root/"r4-work/r4-child-state-private.json").exists())
        summary=(self.root/"r4-work/r4-trusted-summary.json").read_text()
        self.assertNotIn("ONLY_FAKE_TEST_KEY",summary)
        self.assertNotIn("DUMMY_TEST_NOT_REAL",summary)
    def test_actor_failure_still_disables(self):
        donor=Donor()
        def actor(*_):raise TimeoutError("DUMMY_SECRET_CANNOT_APPEAR")
        outcome=self.execute(donor,Reader(),actor)
        self.assertEqual(outcome["status"],"BOUNDARY_OR_EXECUTION_HOLD")
        self.assertEqual(outcome["cleanup"],"DISABLED_VERIFIED")
        self.assertEqual((donor.created,donor.disabled,donor.inspected),(1,1,1))
        summary=(self.root/"r4-work/r4-trusted-summary.json").read_text()
        self.assertNotIn("DUMMY_SECRET",summary)
    def test_combined_legacy_real_execution_not_authorized(self):
        with self.assertRaises(gate.Boundary):
            gate.execute(run_id="47619891989",subject=self.root,
                canonical=self.root,donor=self.root,preflight=self.root,
                expected_subject="e"*40,native_python=self.root/"python",
                temporary=self.root/"r4-legacy")

    def test_existing_campaign_key_never_mints(self):
        donor=Donor()
        with self.assertRaises(gate.Boundary):
            self.execute(donor,Reader(existing=True),lambda *_:None)
        self.assertEqual(donor.created,0)
    def test_non_main_never_mints(self):
        donor=Donor()
        os.environ["GITHUB_REF"]="refs/heads/untrusted"
        with self.assertRaises(gate.Boundary):
            self.execute(donor,Reader(),lambda *_:None)
        self.assertEqual(donor.created,0)

if __name__=="__main__":unittest.main(verbosity=2)
