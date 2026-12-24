#!/usr/bin/env python3
"""Local synthetic archive + PE export mutations, no network or Wine build."""
import copy
import hashlib
import importlib.util
import io
import json
import struct
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

path=Path(__file__).resolve().parent
script=path.parent/"compare-install.py" if path.name=="tests" else path/"compare-install.py"
spec=importlib.util.spec_from_file_location("compare_install",script)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


def pe_image(bits=64,name="First",forward="OTHER.Func",ordinal=10):
    """Small PE image with one named code export and one ordinal-only forwarder."""
    b=bytearray(0x600)
    def w(fmt,off,*v):struct.pack_into("<"+fmt,b,off,*v)
    b[:2]=b"MZ";w("I",60,0x80);b[0x80:0x84]=b"PE\0\0"
    o=0x98;sz=0xF0 if bits==64 else 0xE0
    w("HH",0x84,0x8664 if bits==64 else 0x14c,1);w("H",0x94,sz)
    w("H",o,0x20b if bits==64 else 0x10b);dd=112 if bits==64 else 96
    w("I",o+dd-4,16);w("II",o+dd,0x1000,0x180)
    w("4I",o+sz+8,0x400,0x1000,0x400,0x200)
    w("6I",0x210,ordinal,2,1,0x1040,0x1048,0x104c)
    w("2I",0x240,0x1200,0x1100);w("I",0x248,0x1140);w("H",0x24c,0)
    b[0x300:0x300+len(forward)+1]=forward.encode()+b"\0"
    b[0x340:0x340+len(name)+1]=name.encode()+b"\0"
    return bytes(b)


def pin():
    return dict(source_sha="a"*40,source_ref="refs/heads/test",repository="CaskPort/wine",
                workflow="CaskPort/wine/.github/workflows/build.yml@refs/heads/test",run_id=1,run_attempt=1,
                patch_tree_sha="b"*40,series_sha256="c"*64,runtime_gate="not_run",outer_sha256="d"*64,
                inner_sha256="e"*64,outer_bytes=1,inner_bytes=1)


def file(name,data):
    t=tarfile.TarInfo(name);t.size=len(data);t.mode=0o644;return t,data


def directory(name):
    t=tarfile.TarInfo(name);t.type=tarfile.DIRTYPE;t.mode=0o755;return t,b""


def link(name,target,hard=False):
    t=tarfile.TarInfo(name);t.type=tarfile.LNKTYPE if hard else tarfile.SYMTYPE;t.linkname=target;return t,b""


def seal(path,rows,*,manifest_bad=False,duplicate_zip=False):
    tar=io.BytesIO()
    with tarfile.open(fileobj=tar,mode="w") as t:
        for info,data in rows:t.addfile(info,io.BytesIO(data) if info.isreg() else None)
    inner=subprocess.run(["zstd","-q","-c"],input=tar.getvalue(),stdout=subprocess.PIPE,check=True).stdout
    p=pin();p.update(inner_sha256=hashlib.sha256(inner).hexdigest(),inner_bytes=len(inner))
    with zipfile.ZipFile(path,"w") as z:
        z.writestr("BUILD-INFO.txt",b"bad" if manifest_bad else m.manifest(p))
        z.writestr("SHA256SUMS",f'{p["inner_sha256"]}  wine-wow64.tar.zst\n')
        z.writestr("wine-wow64.tar.zst",inner)
        if duplicate_zip:z.writestr("BUILD-INFO.txt",m.manifest(p))
    p.update(outer_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),outer_bytes=path.stat().st_size)
    return p


class TestInstall(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
    def test_exports_and_arch(self):
        for bits,machine in ((32,0x14c),(64,0x8664)):
            actual,table=m.pe(pe_image(bits))
            self.assertEqual(actual,machine)
            self.assertEqual(table,{10:{"names":["First"],"forward":None},11:{"names":[],"forward":"OTHER.Func"}})
    def test_real_archive_export_changes(self):
        a,b=self.root/"a.zip",self.root/"b.zip"
        ap=seal(a,[directory("."),file("x.dll",pe_image())])
        for name,forward,ordinal,count in (("Changed","OTHER.Func",10,1),("First","OTHER.Alt",10,1),("First","OTHER.Func",11,3)):
            bp=seal(b,[directory("."),file("x.dll",pe_image(name=name,forward=forward,ordinal=ordinal))])
            result=m.compare(m.scan(a,ap),m.scan(b,bp))
            self.assertEqual(len(result["export_diff"]),count)
            self.assertEqual(result["changed"],["x.dll"])
    def test_paths_modes_links(self):
        a,b=self.root/"a.zip",self.root/"b.zip"
        mutable=file("file",b"v");mutable[0].mode=0o600
        ap=seal(a,[directory("."),file("file",b"v"),file("gone",b"v"),link("sym","file")])
        bp=seal(b,[directory("."),mutable,file("new",b"v"),link("sym","new")])
        r=m.compare(m.scan(a,ap),m.scan(b,bp))
        self.assertEqual(r["added"],["new"]);self.assertEqual(r["removed"],["gone"])
        self.assertEqual(r["type_mode_or_target"],["file","sym"])
    def test_bad_pe(self):
        for b in (b"",b"MZ",b"junk",pe_image()[:0x200]):
            with self.subTest(b=len(b)),self.assertRaises((ValueError,struct.error)):m.pe(b)
    def test_invalid_tar(self):
        for rows in ([file("x",b"v")],[directory("."),file("../x",b"v")],
                     [directory("."),file("x",b"v"),file("./x",b"w")],
                     [directory("."),link("x","../outside")],[directory("."),link("x","foo\\bar")],
                     [directory("."),link("x","missing")],[directory("."),link("x","x")],
                     [directory("."),file("x",b"v"),file("X",b"v")],
                     [directory("."),file("x/y",b"v")],[directory("."),link("x",".",True)],
                     [directory("."),file("x.dll",b"invalid")]):
            with self.subTest(rows=[x.name for x,_ in rows]):
                p=self.root/"bad.zip";pins=seal(p,rows)
                with self.assertRaises((ValueError,struct.error)):m.scan(p,pins)
    def test_outer_manifest_and_duplicate_zip(self):
        path=self.root/"x.zip";rows=[directory("."),file("x",b"v")]
        p=seal(path,rows);self.assertEqual(len(m.scan(path,p)[0]),2)
        for k,v in (("outer_sha256","f"*64),("inner_sha256","a"*64),("outer_bytes",1),("inner_bytes",1),("run_id",2),("source_sha","b"*40)):
            with self.subTest(k=k),self.assertRaises(ValueError):m.scan(path,p|{k:v})
        for kw in ({"manifest_bad":True},{"duplicate_zip":True}):
            p=seal(path,rows,**kw)
            with self.assertRaises(ValueError):m.scan(path,p)
    def test_pin_schema(self):
        p=pin();m.validate_pin(p)
        for change in ({"unexpected":1},{"run_id":True},{"source_ref":"refs/heads/../x"},
                       {"workflow":"https://other/"},{"runtime_gate":"pass"},{"outer_bytes":600_100_001}):
            with self.subTest(change=change),self.assertRaises(ValueError):m.validate_pin(p|change)
        f=self.root/"pins.json";f.write_text(json.dumps({"schema":1,"baseline":p,"candidate":p}))
        self.assertEqual(m.load_pins(f),(p,p))
        f.write_text('{"schema":1,"schema":1,"baseline":{},"candidate":{}}')
        with self.assertRaises(ValueError):m.load_pins(f)


if __name__=="__main__":unittest.main(verbosity=2)
