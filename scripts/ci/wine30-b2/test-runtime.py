#!/usr/bin/env python3
"""Synthetic policy controls only; no Wine or baseline data manufactured."""
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

import runtime as r
import bundle as b


class Cases(unittest.TestCase):
    def test_windows_path(self):
        self.assertEqual(r.windows_path(Path("/tmp/first/test.xml")),"Z:\\tmp\\first\\test.xml")

    def test_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"list"
            p.write_text("Valid test names:\n    input\n    msg\n    other\n")
            self.assertEqual(r.inventory(p,"user32"),["input","msg","other"])
            p.write_text("Valid test names:\n    input\n")
            with self.assertRaises(ValueError):
                r.inventory(p,"user32")
            p.write_text("Valid test names:\n    xinput\n    other\n")
            with self.assertRaises(ValueError):
                r.inventory(p,"xinput1_3")

    def test_raw_exact_and_mutations(self):
        rows={k:{"incomplete":[],"failures":0,"tests":4,"skipped":0} for k in r.cmp.EXPECTED}
        raw="\n".join(f"{key} start file.c\n01ab:{key}:0 4 tests executed (0 marked as todo, 0 as flaky, 0 failures), 0 skipped.\n{key}:01ab done (0) in 0s 8B" for key in sorted(rows))+"\n"
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"log"
            p.write_text(raw)
            r.raw_check(p,rows,0)
            for bad,rc in ((raw,3),(raw.replace("user32:input start","foo:bar start"),0),
                           (raw.replace("user32:input:01ab done (0)","user32:input:01ab done (1)"),0),
                           (raw+"user32:input start file.c\n",0),
                           (raw.replace("0 skipped.\n","0 skipped.\nSilenced 0 todos, 1 skips and 0 traces.\n",1),0),
                           (raw.replace("4 tests executed","3 tests executed",1),0),
                           (raw.replace("0 skipped.","1 skipped.",1),0)):
                p.write_text(bad)
                with self.assertRaises(ValueError):
                    r.raw_check(p,rows,rc)
            p.write_text(raw)
            rows["user32:input"]["incomplete"]=["skip"]
            with self.assertRaises(ValueError):
                r.raw_check(p,rows,0)

    def test_real_direct_child_exit_and_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            self.assertEqual(r.run([sys.executable,"-c","print('actual child');raise SystemExit(3)"],
                                   os.environ,p/"a",2,allowed=(0,3)),3)
            self.assertIn("actual child",(p/"a").read_text())
            with self.assertRaises(ValueError):
                r.run([sys.executable,"-c","import time;time.sleep(5)"],os.environ,p/"b",.2)
            # Output cap is checked even when child exits fast.
            old=r.CAP
            r.CAP=128
            try:
                with self.assertRaises(ValueError):
                    r.run([sys.executable,"-c","print('x'*1000)"],os.environ,p/"c",2)
            finally:
                r.CAP=old

    def test_archive_reject_path_type_duplicate_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for i,kind in enumerate(("traversal","link","duplicate","missing")):
                archive=root/f"{i}.tar.gz"
                with tarfile.open(archive,"w:gz") as t:
                    name="../bad" if kind=="traversal" else "metadata/source.txt"
                    ti=tarfile.TarInfo(name)
                    if kind=="link":
                        ti.type=tarfile.SYMTYPE
                        ti.linkname="/tmp/no"
                        t.addfile(ti)
                    else:
                        ti.size=1
                        t.addfile(ti,io.BytesIO(b"x"))
                        if kind=="duplicate":
                            t.addfile(ti,io.BytesIO(b"x"))
                with self.subTest(kind=kind),self.assertRaises(ValueError):
                    b.archive_verify(archive,root/f"o{i}")
            self.assertFalse((root/"bad").exists())

    def test_wrong_pe_abi(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"not-exe"
            p.write_bytes(b"not executable")
            with self.assertRaises(ValueError):
                r.pe(p,32)

if __name__=="__main__":
    unittest.main(verbosity=2)
