#!/usr/bin/env python3
import copy,hashlib,io,json,runpy,tempfile,unittest,zipfile
from pathlib import Path
path=Path(__file__).resolve().parent
m=runpy.run_path(str(path.parent/"compare-prefix.py" if path.name=="tests" else path/"compare-prefix.py"))

def encoded(v):return json.dumps(v).encode()
def fixtures(lanes=("old","new")):
    hive=b'WINE REGISTRY Version 2\n#arch=win64\n[Software] 1\n#time=12345678\n"x"=dword:00000001\n'
    export='Windows Registry Editor Version 5.00\r\n[HKEY_CURRENT_USER\\Software]\r\n@="x"\r\n'.encode("utf-16")
    inv={n:{"type":"directory","mode":493,"mtime_ns":0} for n in
         ("drive_c","drive_c/windows","drive_c/windows/system32","drive_c/windows/syswow64")}
    for n in m["HIVES"]:inv[n]={"type":"file","mode":420,"mtime_ns":0,"size":len(hive),"sha256":hashlib.sha256(hive).hexdigest()}
    reg={n:m["registry"](hive,"hive") for n in m["HIVES"]}
    reg.update({n:m["registry"](export,"export") for n in m["EXPORTS"]})
    top=dict(hives=dict.fromkeys(m["HIVES"],"file"),entries=[{"name":n,"type":"file"} for n in m["HIVES"]])
    out={"results/status.json":encoded(dict.fromkeys(lanes))}
    if lanes[0].endswith("control"):
        out["results/status.json"]=encoded({"old":"hive missing system.reg","new":"hive missing system.reg",**dict.fromkeys(lanes)})
    for aid in (1,2):
        out[f"{aid}.json"]=encoded(dict(id=aid,digest="sha256:"+"a"*64,size_in_bytes=5,
                                      name="wow64-candidate-"+"b"*40+"-1",
                                      workflow_run=dict(id=aid,repository_id=1389904798,head_repository_id=1389904798,head_sha="c"*40)))
    for lane in lanes:
        p=f"results/{lane}/"
        out.update({p+n:hive for n in m["HIVES"]})
        out.update({p+n+".reg":export for n in m["EXPORTS"]})
        for n in ("top-after-explicit-flush.json","top-after-shutdown.json"):out[p+n]=encoded(top)
        for bits in (32,64):out[p+f"probe-{bits}.log"]=f"wow64-probe-ok:{bits}\n".encode()
        out.update({p+"version.log":b"wine-test",p+"flush.log":b"PREFIX_FLUSH HKLM=0 HKCU=0 HKU_DEFAULT=0 OPEN=0\n",
            p+"quiesced.json":encoded({"normal_wait":True}),p+"snapshot.json":encoded({"registry":reg,"inventory":inv}),
            p+"status.json":encoded({"lane":lane,"flush_control":True,"success":True,"error":None})})
    return out

class TestPrefix(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"result.zip"
    def make(self,files,extra=None):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as z:
            for n,b in files.items():z.writestr(n,b)
            if extra:z.writestr(*extra)
        with zipfile.ZipFile(self.path,"w") as z:z.writestr("prefix-evidence.zip",buf.getvalue())
        return hashlib.sha256(self.path.read_bytes()).hexdigest(),self.path.stat().st_size
    def check(self,files,historical=False,extra=None):
        sha,size=self.make(files,extra)
        return m["consume"](self.path,sha,size,[1,2],historical)
    def test_current_explicit_flush(self):
        r=self.check(fixtures())
        self.assertEqual(r["comparison"]["files"],{})
    def test_historical_controls_keep_red(self):
        f=fixtures(("old-flush-control","new-flush-control"))
        r=self.check(f,True)
        self.assertIn("hive missing",r["statuses"]["old"])
        with self.assertRaises((ValueError,KeyError)):self.check(f)
    def test_witness_mutations(self):
        for n,v in (("flush.log",b"PREFIX_FLUSH HKLM=1 HKCU=0 HKU_DEFAULT=0 OPEN=0"),
                    ("quiesced.json",encoded({"cleanup_wait":True})),
                    ("system.reg",b"bad"),("HKLM.reg",b"bad"),("probe-32.log",b""),
                    ("top-after-explicit-flush.json",encoded({"hives":dict.fromkeys(m["HIVES"],"missing")})),
                    ("status.json",encoded({"lane":"old","flush_control":False,"success":True,"error":None}))):
            f=fixtures();f["results/old/"+n]=v
            with self.subTest(n=n),self.assertRaises((ValueError,KeyError)):self.check(f)
    def test_inventory_hash_and_parent(self):
        for key,value in (("sha256","0"*64),("size",1)):
            f=fixtures();d=json.loads(f["results/old/snapshot.json"]);d["inventory"]["system.reg"][key]=value
            f["results/old/snapshot.json"]=encoded(d)
            with self.assertRaises(ValueError):self.check(f)
        f=fixtures();d=json.loads(f["results/old/snapshot.json"]);del d["inventory"]["drive_c"]
        f["results/old/snapshot.json"]=encoded(d)
        with self.assertRaises(ValueError):self.check(f)
    def test_registry_value_changes(self):
        f=fixtures();p="results/new/";raw=f[p+"system.reg"].replace(b"00000001",b"00000002")
        f[p+"system.reg"]=raw;d=json.loads(f[p+"snapshot.json"])
        d["registry"]["system.reg"]=m["registry"](raw,"hive")
        d["inventory"]["system.reg"]["sha256"]=hashlib.sha256(raw).hexdigest()
        f[p+"snapshot.json"]=encoded(d);r=self.check(f)
        self.assertTrue(r["comparison"]["registry"]["system.reg"]["key_or_value_diff"])
    def test_archive_and_metadata_rejection(self):
        f=fixtures()
        for extra in (("results/old/boot.log",b"x"),("../escaped",b"x"),("results/old/flush.log",b"duplicate")):
            if extra[0].endswith("boot.log"):continue # allowed optional log
            with self.assertRaises(ValueError):self.check(f,extra=extra)
        sha,size=self.make(f)
        with self.assertRaises(ValueError):m["consume"](self.path,"0"*64,size,[1,2])
        with self.assertRaises(ValueError):m["consume"](self.path,sha,size,[1,1])
        bad=copy.deepcopy(f);meta=json.loads(bad["1.json"]);meta["workflow_run"]["repository_id"]=0;bad["1.json"]=encoded(meta)
        with self.assertRaises(ValueError):self.check(bad)
if __name__=="__main__":unittest.main(verbosity=2)
