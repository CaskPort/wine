"""Exact previously built admission candidate, previous runtime failure retained."""
import hashlib,json,os,shutil,stat,sys,zipfile
from pathlib import Path

REPO="CaskPort/wine";RID=1389904798;RUN=51976545055;WID=469371293;JOB=160703107668
HEAD="1e59d1c794f11afc6cb6406482bc66b2d1f71685";BRANCH="dot/diag-wine68-audio-admission";REF="refs/heads/"+BRANCH
TREE="37b07ac189466f29738dbbeda313f9d9ceaa4b8f"
PARENT="1e32350341d72d95cfe0eae9c074a612bc86b9b9";PATCHES="9347759230e735bd6161db346c60737b873829d7"
SERIES="e89e7375c47fb3872d5939b1f69de1b51441205897c6e6b713f0ea3bd70aecfe"
WP=".github/workflows/wine68-audio-admission.yml";ARCHIVE="wine-wow64.tar.zst"
INNER="bd39409da265d443113c3107a2d17e8bd0158a0604aa736ab39d4c33e7c0d521"
INFO=(f"source_sha={HEAD}\nsource_ref={REF}\nrepository={REPO}\nworkflow={REPO}/{WP}@{REF}\n"
      f"run_id={RUN}\nrun_attempt=1\npatch_tree_sha={PATCHES}\nseries_sha256={SERIES}\nruntime_gate=not_run\n").encode()
SUMS=f"{INNER}  {ARCHIVE}\n".encode()
HASHES=(b"a1572525674dc8cf119cbb10c959ae0886bdd59bc81af410da5781526c90d15a  bin/wine\n"
        b"40ca9adb58616ab30988735264ce5cfa53ed583778060f12b950432db93d27f1  bin/wineserver\n"
        b"1854bbdba33cbeb29701e5a1bbbde4fb5ce976954275bbb8cb04b19c9b8ef1e2  lib/wine/x86_64-unix/winepulse.so\n")
AFTER=b"bin/wine: OK\nbin/wineserver: OK\nlib/wine/x86_64-unix/winepulse.so: OK\n"
IDS={"candidate":17925757801,"evidence":17925214079}
SIZES={"candidate":521240809,"evidence":22871}
DIGESTS={"candidate":"afb8e0dab67cf0b67449934add0e5c18a51028c6d29d9a7bd1774b5f38f7125c",
         "evidence":"53c07fb8b8c46da98f48c9276004a923dc7a62a3713fb4f318e48a5ac7a6e8e0"}
NAMES={"candidate":f"wine68-audio-admission-unverified-{HEAD}-1","evidence":f"wine68-audio-admission-evidence-{RUN}"}
EXPIRES={"candidate":"2027-01-02T17:33:21Z","evidence":"2027-01-02T17:36:22Z"}

def req(ok,label):
    if not ok:raise ValueError("ADMISSION_SEAL: "+label)
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def commit_verify(c):
    req(c["sha"]==HEAD and c["tree"]["sha"]==TREE and [x["sha"] for x in c["parents"]]==[PARENT],"exact producer commit")
def run_verify(run,jobs):
    req(run["id"]==RUN and run["workflow_id"]==WID and run["head_sha"]==HEAD and run["head_branch"]==BRANCH and
        run["event"]=="push" and run["run_attempt"]==1 and run["path"]==WP and
        run["repository"]["id"]==run["head_repository"]["id"]==RID and
        run["status"]=="completed" and run["conclusion"]=="failure","exact previous runtime-red run")
    req(jobs["total_count"]==1 and len(jobs["jobs"])==1,"exact producer job count")
    j=jobs["jobs"][0]
    req(j["id"]==JOB and j["name"]=="candidate" and j["run_id"]==RUN and j["run_attempt"]==1 and
        j["head_sha"]==HEAD and j["status"]=="completed" and j["conclusion"]=="failure","exact producer job")
    for label,result in (
        ("Exact sealed producer parent and isolated candidate scope","success"),
        ("Source and independent oracle/model controls","success"),
        ("Sole full Wine build","success"),("Install and seal unverified candidate","success"),
        ("Upload unverified candidate only (not release)","success"),
        ("Install isolated runtime test dependencies and compile probes","success"),
        ("Actual native and PE32/64 normal force pause reset rate gates","failure"),
        ("Bound evidence inventory","success"),("Upload bounded source and actual runtime receipts","success")):
        s=[x for x in j["steps"] if x["name"]==label]
        req(len(s)==1 and s[0]["status"]=="completed" and s[0]["conclusion"]==result,"producer step "+label)
def artifact_meta(kind,m):
    w=m["workflow_run"]
    req(m["id"]==IDS[kind] and m["name"]==NAMES[kind] and m["digest"]=="sha256:"+DIGESTS[kind] and
        m["size_in_bytes"]==SIZES[kind] and m["expired"] is False and m["expires_at"]==EXPIRES[kind] and
        w["id"]==RUN and w["head_sha"]==HEAD and w["head_branch"]==BRANCH and
        w["repository_id"]==w["head_repository_id"]==RID,"artifact metadata "+kind)
def artifact_verify(kind,m,path):
    artifact_meta(kind,m)
    req(path.stat().st_size==SIZES[kind] and sha(path)==DIGESTS[kind],"outer ZIP "+kind)
def entries(z,kind):
    es=z.infolist()
    req(len({x.filename for x in es})==len(es) and len(es)<64,"unique bounded ZIP members")
    for x in es:
        req(not x.is_dir() and ((x.external_attr>>16)&0o170000) in (0,stat.S_IFREG) and not x.flag_bits&1 and
            0<x.file_size<=((522*1024*1024) if kind=="candidate" else 262144),"regular bounded ZIP member")
        req(not x.filename.startswith("/") and ".." not in x.filename.split("/") and "\\" not in x.filename,"safe ZIP name")
    return {x.filename:x for x in es}
def evidence_verify(p):
    with zipfile.ZipFile(p) as z:
        es=entries(z,"evidence")
        req(z.read("build-evidence/BUILD-INFO.txt")==INFO and z.read("build-evidence/SHA256SUMS")==SUMS,"producer manifest")
        req(z.read("build-evidence/installed-audio.sha256")==HASHES and z.read("results/installed-after.log")==AFTER,"same tested installed bytes")
        req(b"EXACT_APPLIED_ADMISSION_EXTRACTION_PASS" in z.read("build-evidence/admission-model.log"),"source-model receipt")
        for bits,mode in ((32,"hold"),(64,"prime")):
            lane=f"PE{bits}_WAVEOUT_{mode.upper()}_TRIVIAL"
            raw=z.read(f"results/pe{bits}-{mode}-trivial-audio.log").decode()
            req(raw.startswith("lane="+lane+"\n") and f"PLAYED PE{bits} " in raw and "route=sealed-winepulse" in raw and
                "prefix_cleanup=QUIESCED" in raw and raw.endswith(lane+"_STEREO_MATCH\n"),"actual previous ABI startup/playback")
        for bits in (32,64):
            req(z.read(f"results/pe{bits}-force-gate.log").decode()==
                f"lane=pe{bits}-force\nNOT_VERIFIED prerequisite_native_control_failed\n","previous force skipped")
        req(b"NOT_VERIFIED reason=ordered active PCM mismatch" in z.read("results/native-force-gate.log"),"native force prior red")
def package_verify(p,out):
    with zipfile.ZipFile(p) as z:
        es=entries(z,"candidate")
        req(set(es)=={"BUILD-INFO.txt","SHA256SUMS",ARCHIVE},"exact package members")
        req(z.read("BUILD-INFO.txt")==INFO and z.read("SHA256SUMS")==SUMS,"package manifest")
        out.mkdir(mode=0o700)
        with z.open(ARCHIVE) as src,(out/ARCHIVE).open("xb") as dst:shutil.copyfileobj(src,dst,1024*1024)
    req(sha(out/ARCHIVE)==INNER,"inner archive SHA")
def main():
    req(len(sys.argv)==5,"usage META DOWNLOAD PACKAGE RESULTS")
    e=os.environ
    req(e.get("GITHUB_REPOSITORY")==REPO and e.get("GITHUB_REPOSITORY_ID")==str(RID) and e.get("GITHUB_REF")==REF and
        e.get("RUNNER_ENVIRONMENT")=="github-hosted" and e.get("GITHUB_ACTIONS")=="true" and
        e.get("GITHUB_EVENT_NAME")=="push" and e.get("GITHUB_RUN_ATTEMPT")=="1","consumer context")
    meta,download,package,out=map(Path,sys.argv[1:])
    commit_verify(json.loads((meta/"commit.json").read_text()))
    run_verify(json.loads((meta/"run.json").read_text()),json.loads((meta/"jobs.json").read_text()))
    paths={k:download/f"{v}.zip" for k,v in IDS.items()}
    for k,p in paths.items():artifact_verify(k,json.loads((meta/f"{IDS[k]}.json").read_text()),p)
    evidence_verify(paths["evidence"]);package_verify(paths["candidate"],package)
    (out/"sealed-installed.sha256").write_bytes(HASHES)
    (out/"admission-seal.json").write_text(json.dumps(dict(head=HEAD,run=RUN,candidate=IDS["candidate"],
        outer=DIGESTS["candidate"],inner=INNER,prior_runtime="failure",prior_native_force="failure",
        prior_pe_force="not_run"),sort_keys=True,indent=2)+"\n")
    print("ADMISSION_EXACT_ARCHIVE_AND_PREVIOUS_ABI_RECEIPTS_SEALED")
if __name__=="__main__":main()
