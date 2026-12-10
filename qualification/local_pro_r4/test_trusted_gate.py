#!/usr/bin/env python3
"""Public no-secret R4 managed child/source workcell negative controls."""
import datetime as dt,os,stat,tempfile,types,unittest
from pathlib import Path
import trusted_gate as g
class Policy(unittest.TestCase):
    def test_exact_key_task_and_bounds(self):
        p=g.plan("47619891989")
        self.assertEqual(p["model"],"nvidia/nemotron-3-ultra-550b-a55b:free")
        self.assertEqual(p["task"],"boundary-bugfix-v0")
        self.assertEqual(p["max_logical_model_rounds"],8)
        self.assertEqual(p["cap_usd"],.01)
        self.assertFalse(p["management_key_in_actor"])
    def test_invalid_claims_rejected(self):
        for run in ("r4-anon","","../p","1","123456789012345678901","r4-test"):
            with self.assertRaises(g.Boundary):g.plan(run)
    def test_child_env_excludes_management_and_inherited_tokens(self):
        old=dict(os.environ)
        try:
            os.environ["OPENROUTER_MANAGEMENT_KEY"]="NEVER_CHILD"
            os.environ["GITHUB_TOKEN"]="NEVER_CHILD"
            os.environ["OPENAI_API_KEY"]="NEVER_CHILD"
            env=g._child_env("sk-or-v1-DUMMY_TEST_NOT_REAL")
            for name in ("OPENROUTER_MANAGEMENT_KEY","GITHUB_TOKEN","OPENAI_API_KEY"):
                self.assertNotIn(name,env)
            self.assertEqual(env["OPENROUTER_API_KEY"],"sk-or-v1-DUMMY_TEST_NOT_REAL")
        finally:
            os.environ.clear();os.environ.update(old)
    def test_child_invalid_secret_rejected(self):
        for key in ("","MANAGEMENT_KEY","token"): 
            with self.assertRaises(g.Boundary):g._child_env(key)
    def test_child_cap_and_expiration_are_proven(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"secret";f.write_text("sk-or-v1-TEST\n");f.chmod(0o600)
            def receipt(limit=0.01,minutes=15,disabled=False):
                return {"key_hash":"a"*64,"metadata":{"limit":limit,"disabled":disabled,
                   "expires_at":(dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=minutes)).isoformat()}}
            self.assertEqual(g._check_created(receipt(),f),"a"*64)
            for x in (receipt(limit=1.0),receipt(minutes=45),receipt(disabled=True),
                      {"key_hash":"NOTHEX","metadata":receipt()["metadata"]}):
                with self.assertRaises(g.Boundary):g._check_created(x,f)
            f.chmod(0o644)
            with self.assertRaises(g.Boundary):g._check_created(receipt(),f)
if __name__=="__main__":unittest.main(verbosity=2)
