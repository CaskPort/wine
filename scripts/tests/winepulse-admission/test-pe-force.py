"""Separate native prerequisites, seal metadata and exact receipt inventory."""
import contextlib,copy,io,os
from pathlib import Path
import tempfile,unittest,zipfile
from unittest.mock import patch
import pe_force_replay as p
import seal_admission as s

def fake_run():
    run=dict(id=s.RUN,workflow_id=s.WID,head_sha=s.HEAD,head_branch=s.BRANCH,event="push",run_attempt=1,
             path=s.WP,repository={"id":s.RID},head_repository={"id":s.RID},status="completed",conclusion="failure")
    steps=[]
    for label,result in (
        ("Exact sealed producer parent and isolated candidate scope","success"),
        ("Source and independent oracle/model controls","success"),("Sole full Wine build","success"),
        ("Install and seal unverified candidate","success"),("Upload unverified candidate only (not release)","success"),
        ("Install isolated runtime test dependencies and compile probes","success"),
        ("Actual native and PE32/64 normal force pause reset rate gates","failure"),
        ("Bound evidence inventory","success"),("Upload bounded source and actual runtime receipts","success")):
        steps.append(dict(name=label,status="completed",conclusion=result))
    job=dict(id=s.JOB,name="candidate",run_id=s.RUN,run_attempt=1,head_sha=s.HEAD,status="completed",conclusion="failure",steps=steps)
    return run,dict(total_count=1,jobs=[job])
def fake_meta(k):
    return dict(id=s.IDS[k],name=s.NAMES[k],digest="sha256:"+s.DIGESTS[k],size_in_bytes=s.SIZES[k],
        expired=False,expires_at=s.EXPIRES[k],workflow_run=dict(id=s.RUN,head_sha=s.HEAD,
        head_branch=s.BRANCH,repository_id=s.RID,head_repository_id=s.RID))

class Controls(unittest.TestCase):
    def test_exact_previous_red_seal_metadata(self):
        run,jobs=fake_run()
        s.run_verify(run,jobs)
        for k,v in (("head_sha","0"*40),("run_attempt",2),("conclusion","success")):
            bad=copy.deepcopy(run);bad[k]=v
            with self.assertRaises(ValueError):s.run_verify(bad,jobs)
        bad=copy.deepcopy(jobs);bad["jobs"][0]["steps"][2]["conclusion"]="failure"
        with self.assertRaises(ValueError):s.run_verify(run,bad)
        s.commit_verify(dict(sha=s.HEAD,tree={"sha":s.TREE},parents=[{"sha":s.PARENT}]))
        with self.assertRaises(ValueError):s.commit_verify(dict(sha=s.HEAD,tree={"sha":s.TREE},parents=[]))
        for kind in s.IDS:
            m=fake_meta(kind);s.artifact_meta(kind,m)
            for key,value in (("id",1),("digest","sha256:"+"0"*64),("expired",True),("size_in_bytes",1)):
                bad=copy.deepcopy(m);bad[key]=value
                with self.assertRaises(ValueError):s.artifact_meta(kind,bad)
    def test_zip_path_and_duplicate_rejected(self):
        for names in (("a","b"),("../unsafe",),("same","same")):
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,"w") as z:
                for name in names:z.writestr(name,b"x")
            with zipfile.ZipFile(buf) as z:
                if names==("a","b"):self.assertEqual(len(s.entries(z,"evidence")),2)
                else:
                    with self.assertRaises(ValueError):s.entries(z,"evidence")
    def test_native_prerequisite_separation(self):
        self.assertEqual(p.NATIVE,("reference","force-prewarm"))
        self.assertEqual(p.PE,((32,"plain"),(32,"pause-prewarm"),(64,"plain"),(64,"pause-prewarm")))
        for fail in ("none","reference","force-prewarm","unknown"):
            with tempfile.TemporaryDirectory() as d:
                root=Path(d).resolve();(root/"results").mkdir();calls=[]
                def native(mode,root,work,trace):
                    calls.append(mode)
                    if fail!="unknown":(work/"unknown-lane-state").unlink()
                    if fail in (mode,"unknown"):raise ValueError("example")
                def pe(bits,mode,root,work,trace):
                    calls.append((bits,mode));(work/"unknown-lane-state").unlink()
                with patch.dict(os.environ,RUNNER_ENVIRONMENT="github-hosted",GITHUB_REPOSITORY="CaskPort/wine",RUNNER_TEMP=str(root)),patch.object(p,"native_lane",side_effect=native),patch.object(p,"run_pe",side_effect=pe):
                    with contextlib.redirect_stdout(io.StringIO()):rc=p.main()
                self.assertEqual(rc,int(fail!="none"))
                if fail=="none":self.assertEqual(calls,list(p.NATIVE)+list(p.PE))
                elif fail=="reference":self.assertEqual(calls,list(p.NATIVE))
                elif fail=="force-prewarm":self.assertEqual(calls,list(p.NATIVE)+[(32,"plain"),(64,"plain")])
                else:self.assertEqual(calls,["reference"])
if __name__=="__main__":unittest.main()
