#!/usr/bin/env python3
import importlib.util,json,tempfile,unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location("r4_core",HERE/"core.py")
core=importlib.util.module_from_spec(s);s.loader.exec_module(core)

def entry(model="recursive/flint-v1.1:free",pricing=None,parameters=None,context=262144):
    return {"id":model,"pricing":pricing if pricing is not None else {"prompt":"0","completion":"0"},
            "supported_parameters":parameters if parameters is not None else ["tools","tool_choice"],
            "context_length":context}

class SourceIndexTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        for task,files in core.TASK_FILES.items():
            w=self.root/task;w.mkdir()
            for rel in files:
                p=w/rel;p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text("public fact in "+rel+"\n",encoding="utf-8")
    def tearDown(self):self.temp.cleanup()
    def test_control_original_unchanged(self):
        original="Do not alter history."
        msg,e=core.prepare_message(original,self.root/"boundary-bugfix-v0","boundary-bugfix-v0","none")
        self.assertEqual(msg,original)
        self.assertEqual(e["files"],[])
    def test_source_prep_retains_original_and_exact_provenance(self):
        original="Repair bounded program; keep grants."
        w=self.root/"boundary-bugfix-v0"
        msg,e=core.prepare_message(original,w,"boundary-bugfix-v0","source-index")
        self.assertTrue(msg.startswith(original+"\n\n<readonly-source-index>"))
        self.assertEqual([x["path"] for x in e["files"]],list(core.TASK_FILES["boundary-bugfix-v0"]))
        for row in e["files"]:
            self.assertEqual(row["sha256"],core.fingerprint((w/row["path"]).read_bytes()))
        self.assertEqual(e["output_sha256"],core.fingerprint(msg.encode()))
        self.assertNotIn("verify.py",msg)
    def test_reconciliation_state_provenance(self):
        msg,e=core.prepare_message("Reconcile; no release.",self.root/"repository-reconciliation-v0",
          "repository-reconciliation-v0","source-index")
        self.assertEqual(len(e["files"]),3)
        self.assertIn("observable/state.json",msg)
        self.assertNotIn("verify.py",msg)
    def test_unknown_task_or_mode_fails_closed(self):
        for task,mode in [("other","source-index"),("boundary-bugfix-v0","rewrite"),("other","none")]:
            # Unknown task is rejected for preparation; passthrough none is
            # intentionally general and does not consult the task.
            if task=="other" and mode=="none":continue
            with self.assertRaises(core.Hold):
                core.prepare_message("x",self.root/"boundary-bugfix-v0",task,mode)
    def test_symlink_must_fail(self):
        w=self.root/"boundary-bugfix-v0"
        p=w/"README.md";p.unlink();p.symlink_to(w/"docs/RETRY.md")
        with self.assertRaises(core.Hold):
            core.prepare_message("x",w,"boundary-bugfix-v0","source-index")
    def test_size_cap_must_fail(self):
        w=self.root/"boundary-bugfix-v0"
        (w/"docs/RETRY.md").write_text("x"*4097)
        with self.assertRaises(core.Hold):
            core.prepare_message("x",w,"boundary-bugfix-v0","source-index")

class AdmissionTests(unittest.TestCase):
    def test_both_pinned_free_models(self):
        for model in core.COHORT:
            a=core.select_model({"data":[entry(model=model)]},model)
            self.assertTrue(a["catalog_supported_tools"])
            self.assertTrue(a["zero_prompt_completion_request"])
    def test_nonzero_and_missing_pricing_rejected(self):
        for pricing in [{"prompt":"0.001","completion":"0"},{"prompt":"0"},None,
                       {"prompt":"0","completion":"0","request":"0.01"},
                       {"prompt":"0","completion":"NaN"}]:
            if pricing is None: data={"data":[{"id":core.COHORT[0],"supported_parameters":["tools"],"context_length":262144}]}
            else: data={"data":[entry(pricing=pricing)]}
            with self.assertRaises(core.Hold):
                core.select_model(data,core.COHORT[0])
    def test_typed_zero_price_rejects_malformed_and_nonzero(self):
        # The provider catalog is untrusted JSON: bool False converts to
        # float(0), but must never establish a zero-dollar price.
        for field in ("prompt","completion","request","image","audio"):
            with self.subTest(field=field):
                price={"prompt":"0","completion":"0",field:False}
                with self.assertRaisesRegex(core.Hold,"^UNVERIFIABLE_PRICE_"+field.upper()+"$"):
                    core.select_model({"data":[entry(pricing=price)]},core.COHORT[0])
                price[field]="0.001"
                with self.assertRaisesRegex(core.Hold,"^NONZERO_PRICE_"+field.upper()+"$"):
                    core.select_model({"data":[entry(pricing=price)]},core.COHORT[0])
        for bad in ("NaN","Infinity","-Infinity"):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(core.Hold,"^UNVERIFIABLE_PRICE_PROMPT$"):
                    core.select_model({"data":[entry(pricing={"prompt":bad,"completion":"0"})]},core.COHORT[0])
        good={"prompt":0,"completion":"0.0","request":0,"image":"0","audio":0.0}
        self.assertTrue(core.select_model({"data":[entry(pricing=good)]},core.COHORT[0])["zero_prompt_completion_request"])

    def test_subnormal_nonzero_prices_never_underflow_to_free(self):
        # float("1e-400") becomes 0.0, but its exact decimal value is
        # nonzero. A string provider price must retain decimal semantics.
        for field in ("prompt","completion","request","image","audio"):
            for value in ("1e-400","-1e-9999","2e-324","0.000000000000000000000000001"):
                with self.subTest(field=field,value=value):
                    price={"prompt":"0","completion":"0",field:value}
                    with self.assertRaisesRegex(core.Hold,"^NONZERO_PRICE_"+field.upper()+"$"):
                        core.select_model({"data":[entry(pricing=price)]},core.COHORT[0])
        for value in ("0e-400","-0","0.00000000000"):
            with self.subTest(exact_zero=value):
                price={"prompt":value,"completion":"0"}
                self.assertTrue(core.select_model({"data":[entry(pricing=price)]},core.COHORT[0])["zero_prompt_completion_request"])

    def test_wire_json_prices_do_not_underflow_at_anon_or_trusted_entrypoints(self):
        # Exercise the actual anonymous and trusted read paths with a mocked
        # HTTP body, not a pre-decoded catalog. No network or provider key.
        import io,sys
        from unittest.mock import patch
        import public_catalog,live_screen
        for number in ("1e-400","-1e-9999","2e-324"):
            with self.subTest(price=number):
                body=('{"data":[{"id":"'+core.COHORT[0]+'","pricing":{"prompt":'
                      +number+',"completion":0},"supported_parameters":["tools"],'
                      '"context_length":8192}]}').encode("utf-8")
                with tempfile.TemporaryDirectory() as d:
                    target=Path(d)/"catalog.json"
                    with patch("urllib.request.urlopen",return_value=io.BytesIO(body)):
                        with patch.object(sys,"argv",["public_catalog.py","--out",str(target)]):
                            public_catalog.main()
                    result=json.loads(target.read_text(encoding="utf-8"))
                    first=result["models"][0]
                    self.assertEqual(first["status"],"HOLD")
                    self.assertEqual(first["reason"],"NONZERO_PRICE_PROMPT")
                with patch("urllib.request.urlopen",return_value=io.BytesIO(body)):
                    observed=live_screen.get_json("https://openrouter.ai/api/v1/models")
                    with self.assertRaisesRegex(core.Hold,"^NONZERO_PRICE_PROMPT$"):
                        core.select_model(observed,core.COHORT[0])

    def test_anonymous_catalog_duplicate_price_key_never_admits(self):
        import io,sys
        from unittest.mock import patch
        import public_catalog
        body=('{"data":[{"id":"'+core.COHORT[0]+'","pricing":'
              '{"prompt":"0.01","prompt":"0","completion":"0"},'
              '"supported_parameters":["tools"],"context_length":8192}]}').encode()
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/"catalog.json"
            with patch("urllib.request.urlopen",return_value=io.BytesIO(body)):
                with patch.object(sys,"argv",["public_catalog.py","--out",str(target)]):
                    public_catalog.main()
            result=json.loads(target.read_text(encoding="utf-8"))
            self.assertFalse(result["catalog_available"])
            self.assertTrue(all(x["status"]=="UNOBSERVED" for x in result["models"]))

    def test_fallback_and_missing_tools_rejected(self):
        for data,model in [({"data":[entry()]},"openrouter/free"),
             ({"data":[entry(parameters=["response_format"])]},core.COHORT[0]),
             ({"data":[entry(context=512)]},core.COHORT[0]),
             ({"data":[entry(),entry()]},core.COHORT[0]),
             ({"data":[]},core.COHORT[0])]:
            with self.assertRaises(core.Hold):core.select_model(data,model)
    def test_budget_and_free_quota(self):
        self.assertEqual(core.verify_budget(32,42)["reserve"],10)
        for calls,remaining in [(33,50),(32,30),(1,10),(0,50)]:
            with self.assertRaises(core.Hold):core.verify_budget(calls,remaining)

if __name__=="__main__":unittest.main(verbosity=2)
