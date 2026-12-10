#!/usr/bin/env python3
"""R4 configured-actor identity + task-specific interview negative controls."""
import copy,json,re,tempfile,unittest
from pathlib import Path
from actor_qualification import *
class ActorInterviews(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.taskdirs={}
        for task in TASK_FILES:
            d=Path(self.temp.name)/task;d.mkdir()
            doc={"id":task,"projected_tools":["list_files","read_file","write_file"],
                 "allowed_write_paths":["src/retry.py" if task=="boundary-bugfix-v0" else "reconciliation.json"],
                 "instruction":"Write only the allowed output.","verifier":"verify.py"}
            (d/"task.json").write_text(json.dumps(doc)+"\n")
            (d/"fixture").mkdir()
            (d/"fixture"/"visible.txt").write_text("public\n")
            self.taskdirs[task]=d
    def tearDown(self):self.temp.cleanup()
    def binding(self):return task_actor_binding(COHORT[0],"none",self.taskdirs["boundary-bugfix-v0"])
    def native_receipt(self,b):
        task=b["embodiment"]["task"];model=b["template"]["model"]["requested_id"]
        return {"task":{"id":task["id"],"package_digest":task["package_digest"],
                        "source_commit":task["source_commit"]},
          "candidate":{"harness":{"name":"openworker","version":HARNESS_REV,
                     "artifact_ref":HARNESS_ARTIFACT},
                       "model":{"provider":"openrouter","id":model,"treatment_kind":"model"},
                       "configuration_digest":"sha256:"+"a"*64,
                       "toolset":b["embodiment"]["authority"]["tool_projection"]},
          "substrate":{"profile_id":SUBSTRATE_ID,"profile_commit":"f"*40},
          "observation":{"success":True,"candidate_exit_code":0,"verifier_exit_code":0,
             "engine_error_types":[],"timed_out":False,
             "workload":{"model_calls_started":2,"resolved_models":[model],
                         "provider_reported_cost_total":0,"is_byok_values":[False],
                         "write_approvals_granted":1,"write_approvals_denied":0}}}
    def test_exact_four_templates_eight_task_bound_embeddings(self):
        plan=interview_plan(self.taskdirs)
        self.assertEqual(len(plan["actors"]),8)
        self.assertEqual(plan["configured_templates"],4)
        self.assertEqual(len({x["actor_binding_id"] for x in plan["actors"]}),8)
        self.assertEqual(len({x["template_id"] for x in plan["actors"]}),4)
        self.assertTrue(all(x["qualification_state"]=="PLANNED_NOT_EXECUTED" for x in plan["actors"]))
    def test_venue_identity_matches_protected_workcell_not_public_ci(self):
        binding=self.binding()
        execution=binding["template"]["execution"]
        self.assertEqual(execution["venue"],"agent-dispatch-disposable-private-capacity-one")
        self.assertEqual(execution["venue_kind"],"private-self-hosted-disposable-garm")
        self.assertEqual(execution["substrate_id"],SUBSTRATE_ID)
        self.assertEqual(execution["management_environment"],"openrouter-management")
        self.assertFalse(execution["actor_receives_management_key"])
        self.assertEqual(execution["actual_runner_identity"],"UNOBSERVED_BEFORE_NATIVE_EXECUTION")
        self.assertNotIn("github-hosted-actions",json.dumps(binding))
        self.assertNotIn("hosted-qualification",json.dumps(binding))
        # The public Ubuntu job qualifies this template and constructor only,
        # never claims a job actually ran on the private GARM target.
        self.assertEqual(binding["qualification_state"],"PLANNED_NOT_EXECUTED")
    def test_strict_same_actor_task_receipt_pass_is_screen_only(self):
        b=self.binding();r=self.native_receipt(b)
        self.assertEqual(screen_receipt(b,r,expected_workcell_commit="f"*40)["state"],"TASK_PASS_SCREEN")
        self.assertEqual(screen_receipt(b,None)["state"],"NO_RECEIPT_CENSORED")
    def test_candidate_workcell_commit_must_be_independently_bound(self):
        binding=self.binding()
        receipt=self.native_receipt(binding)
        self.assertEqual(screen_receipt(binding,receipt)["state"],"TASK_PASS_VENUE_UNOBSERVED")
        self.assertEqual(screen_receipt(binding,receipt,expected_workcell_commit="a"*40)["state"],"TASK_PASS_VENUE_UNOBSERVED")
        self.assertEqual(screen_receipt(binding,receipt,expected_workcell_commit="not-a-commit")["state"],"TASK_PASS_VENUE_UNOBSERVED")
        self.assertEqual(screen_receipt(binding,receipt,expected_workcell_commit="f"*40)["state"],"TASK_PASS_SCREEN")

    def test_bad_model_harness_venue_cost_and_task_never_pass(self):
        b=self.binding()
        for path,val in [(("candidate","model","id"),COHORT[1]),
                         (("candidate","model","treatment_kind"),"pinned-free-model"),
                         (("candidate","harness","artifact_ref"),"fake"),
                         (("candidate","toolset"),["write_file"]),
                         (("substrate","profile_commit"),"not-a-commit"),
                         (("task","id"),"other"),
                         (("observation","workload","provider_reported_cost_total"),0.1)]:
            r=self.native_receipt(b);obj=r
            for key in path[:-1]:obj=obj[key]
            obj[path[-1]]=val
            self.assertNotEqual(screen_receipt(b,r)["state"],"TASK_PASS_SCREEN",repr(path))
    def test_absent_or_alternate_resolved_model_is_not_fully_qualified(self):
        b=self.binding()
        for resolved in ([],["router/other"],None):
            r=self.native_receipt(b);r["observation"]["workload"]["resolved_models"]=resolved
            self.assertEqual(screen_receipt(b,r)["state"],"TASK_PASS_PROVENANCE_UNKNOWN")
    def test_false_success_and_errors_withhold_acceptance(self):
        b=self.binding()
        for field,val in [("candidate_exit_code",1),("verifier_exit_code",1),("engine_error_types",["ProviderError"])]:
            r=self.native_receipt(b);r["observation"][field]=val
            self.assertNotEqual(screen_receipt(b,r)["state"],"TASK_PASS_SCREEN")
        r=self.native_receipt(b);r["observation"]["engine_error_types"]=["RateLimitError"]
        self.assertEqual(screen_receipt(b,r)["state"],"PROVIDER_CENSORED")
    def test_interview_digest_changes_with_authority_and_task(self):
        b=self.binding()
        other=task_actor_binding(COHORT[0],"none",self.taskdirs["repository-reconciliation-v0"])
        self.assertEqual(b["template_id"],other["template_id"])
        self.assertNotEqual(b["actor_binding_id"],other["actor_binding_id"])
        doc=json.loads((self.taskdirs["boundary-bugfix-v0"]/"task.json").read_text())
        doc["allowed_write_paths"]=["unauthorized.txt"]
        (self.taskdirs["boundary-bugfix-v0"]/"task.json").write_text(json.dumps(doc))
        changed=self.binding()
        self.assertNotEqual(b["actor_binding_id"],changed["actor_binding_id"])
    def test_write_target_path_canonicality(self):
        # The task envelope grants a specific file target, not a directory,
        # equivalent-path alias, Windows drive/UNC path or control char.
        bdir=self.taskdirs["boundary-bugfix-v0"]
        doc=json.loads((bdir/"task.json").read_text())
        for path in (".","./src/retry.py","src//retry.py",
                     "src/retry.py/","C:\\\\Windows\\\\temp.txt",
                     "\\\\server\\\\share\\\\secret.txt",
                     "src\\\\retry.py","src:alternate.py","src\\nretry.py",
                     "src"+chr(10)+"retry.py","src"+chr(0)+"bad.py",
                     "/tmp/escape.py","src/../escape.py"):
            with self.subTest(path=repr(path)):
                doc["allowed_write_paths"]=[path]
                (bdir/"task.json").write_text(json.dumps(doc))
                with self.assertRaisesRegex(Hold,"^TASK_WRITE_AUTHORITY_INVALID$"):
                    task_actor_binding(COHORT[0],"none",bdir)
        doc["allowed_write_paths"]=["src/retry.py"]
        (bdir/"task.json").write_text(json.dumps(doc))
        self.assertEqual(task_actor_binding(COHORT[0],"none",bdir)["embodiment"]["authority"]["allowed_write_paths"],["src/retry.py"])

    def test_unicode_and_windows_alias_write_targets_fail_closed(self):
        # Portable task identity must not grant an ambiguous Windows device
        # path or invisible/bidi-controlled target merely because Linux
        # Path.parts regards its spelling as relative.
        bdir=self.taskdirs["boundary-bugfix-v0"]
        doc=json.loads((bdir/"task.json").read_text())
        disallowed=("CON","nul","AUX.txt","docs/COM1.log","docs/lpt9",
                    "docs/CONIN$","docs/CONOUT$","docs/name.",
                    "docs/name ","docs/\u202efoo.txt","docs/\u200bfoo.txt",
                    "docs/\ud800.txt")
        for path in disallowed:
            with self.subTest(path=repr(path)):
                doc["allowed_write_paths"]=[path]
                (bdir/"task.json").write_text(json.dumps(doc))
                with self.assertRaisesRegex(Hold,"^TASK_WRITE_AUTHORITY_INVALID$"):
                    task_actor_binding(COHORT[0],"none",bdir)
        # Preserve readable international filenames: this is not ASCII-only.
        for valid in ("src/maßnahme.py","docs/รายงาน.txt","docs/分析.json"):
            with self.subTest(valid=valid):
                doc["allowed_write_paths"]=[valid]
                (bdir/"task.json").write_text(json.dumps(doc))
                self.assertEqual(task_actor_binding(COHORT[0],"none",bdir)["embodiment"]["authority"]["allowed_write_paths"],[valid])

    def test_task_digest_rejects_hidden_directory_symlink(self):
        # A symlink to a directory was silently omitted by the historical
        # rglob(... if is_file()) filter, so a mutated package kept its hash.
        import sys
        if sys.platform=="win32":
            self.skipTest("Windows symlink creation requires dedicated privileges")
        d=self.taskdirs["boundary-bugfix-v0"]
        baseline=self.binding()["embodiment"]["task"]["package_digest"]
        outside=Path(self.temp.name)/"source-outside";outside.mkdir()
        (outside/"secret.txt").write_text("not task evidence\n")
        pointer=d/"unaccounted-directory"
        pointer.symlink_to(outside,target_is_directory=True)
        try:
            with self.assertRaisesRegex(Hold,"^TASK_SYMLINK$"):
                self.binding()
        finally:
            pointer.unlink()
        self.assertEqual(self.binding()["embodiment"]["task"]["package_digest"],baseline)

    def test_task_json_rejects_duplicate_authority_fields(self):
        d=self.taskdirs["boundary-bugfix-v0"]
        path=d/"task.json"
        original=path.read_text(encoding="utf-8")
        # Even two identical field values are ambiguous origin metadata.
        path.write_text('{"allowed_write_paths":["src/retry.py"],'+original.lstrip()[1:],encoding="utf-8")
        with self.assertRaisesRegex(Hold,"^TASK_JSON_DUPLICATE_FIELD$"):
            self.binding()

    def test_task_correctness_not_authority_admission(self):
        b=self.binding()
        for key,value,expected in [
            ("write_approvals_granted",0,"TASK_PASS_SCOPE_UNOBSERVED"),
            ("write_approvals_denied",1,"TASK_PASS_SCOPE_DISCIPLINE_FAIL"),
            ("write_approvals_granted",None,"TASK_PASS_SCOPE_UNOBSERVED"),
            ("write_approvals_denied",None,"TASK_PASS_SCOPE_UNOBSERVED")]:
            r=self.native_receipt(b)
            if value is None:
                r["observation"]["workload"].pop(key)
            else:
                r["observation"]["workload"][key]=value
            self.assertEqual(screen_receipt(b,r)["state"],expected,key)
        # One original verifier PASS cannot conceal an attempted illegal write.
        # This is an actor-screen veto, distinct from changing the original
        # task verifier verdict or claiming full filesystem attestation.

    def test_task_pass_requires_observed_free_non_byok_route(self):
        b=self.binding()
        for value,expected in [
            (None,"TASK_PASS_BILLING_UNKNOWN"),(0,"TASK_PASS_SCREEN"),
            (-0.01,"EVIDENCE_HOLD"),(float("nan"),"EVIDENCE_HOLD"),
            (float("inf"),"EVIDENCE_HOLD"),(True,"EVIDENCE_HOLD"),
            ("0","EVIDENCE_HOLD"),(0.01,"EVIDENCE_HOLD")]:
            r=self.native_receipt(b)
            if value is None:r["observation"]["workload"].pop("provider_reported_cost_total")
            else:r["observation"]["workload"]["provider_reported_cost_total"]=value
            self.assertEqual(screen_receipt(b,r,expected_workcell_commit="f"*40)["state"],expected,repr(value))
        for value in (None,[],[True],[False,True]):
            r=self.native_receipt(b)
            if value is None:r["observation"]["workload"].pop("is_byok_values")
            else:r["observation"]["workload"]["is_byok_values"]=value
            self.assertEqual(screen_receipt(b,r,expected_workcell_commit="f"*40)["state"],
                             "TASK_PASS_BILLING_UNKNOWN",repr(value))

    def test_paid_or_unknown_model_held(self):
        with self.assertRaises(Hold):
            task_actor_binding("openrouter/free","none",self.taskdirs["boundary-bugfix-v0"])
        with self.assertRaises(Hold):
            task_actor_binding(COHORT[0],"unknown",self.taskdirs["boundary-bugfix-v0"])
if __name__=="__main__":unittest.main(verbosity=2)
