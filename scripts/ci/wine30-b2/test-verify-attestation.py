import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("seal", Path(__file__).with_name("verify-attestation.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
p = dict(repository_id=123, workflow_id=124, run_id=125, attempt=2, build_job_id=126,
         sign_job_id=127, artifact_id=128, artifact_bytes=100, subject_bytes=90,
         workflow_sha="a"*40, zip_sha256="b"*64, subject_sha256="c"*64)
uri = f"https://github.com/{m.REPO}/{m.WORKFLOW}@{m.SOURCE_REF}"
cert = dict(issuer="https://token.actions.githubusercontent.com", subjectAlternativeName=uri,
            buildSignerURI=uri, buildSignerDigest=p["workflow_sha"],
            sourceRepositoryURI=f"https://github.com/{m.REPO}", sourceRepositoryIdentifier="123",
            sourceRepositoryDigest=p["workflow_sha"], sourceRepositoryRef=m.SOURCE_REF,
            buildConfigURI=uri, buildConfigDigest=p["workflow_sha"],
            runInvocationURI=f"https://github.com/{m.REPO}/actions/runs/125/attempts/2",
            buildTrigger="push", runnerEnvironment="github-hosted",
            sourceRepositoryVisibilityAtSigning="public")
signed = [{"verificationResult": {"signature": {"certificate": cert}, "verifiedTimestamps": ["synthetic"],
          "statement": {"predicateType": m.PREDICATE, "subject": [{"name": m.SUBJECT,
                        "digest": {"sha256": p["subject_sha256"]}}]}}}]
run = dict(id=125, run_attempt=2, workflow_id=124, head_sha=p["workflow_sha"],
           head_branch=m.SOURCE_REF.removeprefix("refs/heads/"), path=m.WORKFLOW, event="push",
           conclusion="success", status="completed", repository={"id":123})
def job(name, jid, names):
    return dict(id=jid, name=name, run_id=125, run_attempt=2, head_sha=p["workflow_sha"],
                status="completed", conclusion="success",
                steps=[dict(name=n, conclusion="success") for n in names])
jobs = dict(total_count=2,jobs=[
    job("Build and test pristine Wine",126,["Check immutable pristine checkout","Build unpatched WOW64",
          "Run pristine JUnit reports","Upload pristine bundle","Record artifact ID and digest"]),
    job("Attest pristine bundle",127,["Download exact producer artifact","Check sealed pristine bundle",
                                    "Attest pristine bundle"])])
artifact = dict(id=128, expired=False, name=f"b2-pristine-{p['workflow_sha']}-2",
                size_in_bytes=100, digest="sha256:"+p["zip_sha256"],
                workflow_run=dict(id=125, head_sha=p["workflow_sha"], repository_id=123))


class Policy(unittest.TestCase):
    def test_valid_metadata_model(self):
        m.verify_metadata(m.checked_pins(p), run, jobs, artifact)

    def test_wrong_run_job_artifact(self):
        for obj, keys in ((run, list(run)), (artifact, list(artifact))):
            for key in keys:
                other = copy.deepcopy(obj)
                other[key] = None
                with self.subTest(key=key), self.assertRaises(ValueError):
                    m.verify_metadata(p, other if obj is run else run, jobs,
                                      other if obj is artifact else artifact)
        for key in jobs["jobs"][0]:
            other = copy.deepcopy(jobs)
            other["jobs"][0][key] = [] if key == "steps" else None
            with self.subTest(key=key), self.assertRaises(ValueError):
                m.verify_metadata(p, run, other, artifact)

    def test_synthetic_cert_model(self):
        # This only exercises policy after a hypothetical gh verification;
        # no certificate or cryptographic test result is fabricated.
        m.verify_signed_cert(p, signed)

    def test_each_signed_field(self):
        for key in cert:
            bad = copy.deepcopy(signed)
            bad[0]["verificationResult"]["signature"]["certificate"][key] = "wrong"
            with self.subTest(key=key), self.assertRaises(ValueError):
                m.verify_signed_cert(p, bad)

    def test_no_timestamp_wrong_subject_or_predicate(self):
        for key in ("name", "digest", "predicate", "timestamp"):
            bad = copy.deepcopy(signed)
            result = bad[0]["verificationResult"]
            if key == "timestamp": result["verifiedTimestamps"] = []
            elif key == "predicate": result["statement"]["predicateType"] = "wrong"
            else: result["statement"]["subject"][0][key] = "wrong"
            with self.subTest(key=key),self.assertRaises(ValueError):
                m.verify_signed_cert(p,bad)

    def test_null_pins(self):
        for key in p:
            with self.subTest(key=key), self.assertRaises(ValueError):
                m.checked_pins({**p, key:None})

if __name__ == "__main__":
    unittest.main(verbosity=2)
