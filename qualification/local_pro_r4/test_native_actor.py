#!/usr/bin/env python3
import hashlib,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parent
SCRIPT=ROOT/"native_actor.py"
class NativeBoundary(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.workspace=Path(self.tmp.name)
        (self.workspace/"README.md").write_text("Public readme\n")
        p=self.workspace/"docs/RETRY.md";p.parent.mkdir()
        p.write_text("A normative source\n")
        self.child=self.workspace/"child.py"
        self.child.write_text("import hashlib,json,os,sys\n"
          "x=sys.stdin.read()\n"
          "print('CHILD_FIXTURE='+json.dumps({'length':len(x),'sha256':hashlib.sha256(x.encode()).hexdigest(),"
          "'model':os.getenv('MODEL_SPELUNKER_MODEL'),"
          "'has_dummy_key':os.getenv('OPENROUTER_API_KEY')=='TEST_ONLY_NOT_REAL',"
          "'unapproved_key_present':bool(os.getenv('OTHER_PROVIDER_KEY'))},sort_keys=True))\n")
    def tearDown(self):self.tmp.cleanup()
    def call(self,mode,model="recursive/flint-v1.1:free",key="TEST_ONLY_NOT_REAL"):
        env={"PATH":os.environ.get("PATH",""),"HOME":str(self.workspace),
             "OPENROUTER_API_KEY":key,"MODEL_SPELUNKER_MODEL":"openrouter:"+model,
             "MODEL_SPELUNKER_TASK_ID":"boundary-bugfix-v0",
             "MODEL_SPELUNKER_PREP_MODE":mode,"OTHER_PROVIDER_KEY":"SHOULD_NOT_PASS",
             "PYTHONDONTWRITEBYTECODE":"1"}
        return subprocess.run([sys.executable,str(SCRIPT),sys.executable,str(self.child)],
            input="Repair original.\n",text=True,cwd=self.workspace,env=env,capture_output=True,timeout=8)
    def test_native_unprepared_forwards_exact_original(self):
        r=self.call("none");self.assertEqual(r.returncode,0,r.stderr)
        lines=r.stdout.splitlines();self.assertEqual(len(lines),2)
        audit=json.loads(lines[0].removeprefix("R4_PREP="))
        child=json.loads(lines[1].removeprefix("CHILD_FIXTURE="))
        self.assertEqual(audit["mode"],"none")
        self.assertEqual(child["sha256"],hashlib.sha256(b"Repair original.\n").hexdigest())
        self.assertTrue(child["has_dummy_key"])
        self.assertFalse(child["unapproved_key_present"])
        self.assertNotIn("TEST_ONLY_NOT_REAL",r.stdout)
    def test_native_prepared_adds_only_source_index(self):
        r=self.call("source-index");self.assertEqual(r.returncode,0,r.stderr)
        a,b=[json.loads(line.split("=",1)[1]) for line in r.stdout.splitlines()]
        self.assertEqual(a["mode"],"source-index")
        self.assertGreater(a["context_bytes"],100)
        self.assertEqual(len(a["files"]),2)
        self.assertGreater(b["length"],len("Repair original.\n"))
        self.assertTrue(b["has_dummy_key"])
    def test_wrong_model_or_missing_key_cannot_launch(self):
        for kwargs in ({"mode":"none","model":"openrouter/free"},
                       {"mode":"none","model":"recursive/flint-v1.1"},
                       {"mode":"none","key":""}):
            r=self.call(**kwargs)
            self.assertEqual(r.returncode,2)
            self.assertNotIn("CHILD_FIXTURE",r.stdout)
            self.assertIn("R4_BOUNDARY",r.stderr)

if __name__=="__main__":unittest.main(verbosity=2)
