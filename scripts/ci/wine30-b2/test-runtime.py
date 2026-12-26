#!/usr/bin/env python3
"""Synthetic policy controls only; no Wine or baseline data manufactured."""
import io
import os
from pathlib import Path
import subprocess
import stat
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

    def test_quiescence_idle_exit_and_real_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            prefix=root/"prefix"
            prefix.mkdir(mode=0o700)
            base=root/"wine-locks"
            base.mkdir(mode=0o700)
            st=prefix.stat()
            server_dir=base/f"server-{st.st_dev:x}-{st.st_ino:x}"
            server_dir.mkdir(mode=0o700)
            lock=server_dir/"lock"
            lock.write_bytes(b"preserved fixture bytes")
            lock.chmod(0o600)
            # Script controls actual child exit values; not a Wine runtime.
            shim=root/"wineserver"
            shim.write_text("#!"+sys.executable+"\nimport sys\nraise SystemExit(1 if sys.argv[1]=='-k' else 0)\n")
            shim.chmod(0o700)
            proof=lambda p:r.lock_quiescent(p,base)
            q=r.quiesce_server(shim,os.environ,root,prefix,"idle",[],proof)
            self.assertEqual(q,dict(tag="idle",kill_exit=1,wait_exit=0,lock_unowned=True,owned_groups_gone=True))
            self.assertEqual(lock.read_bytes(),b"preserved fixture bytes")
            self.assertEqual(stat.S_IMODE(lock.stat().st_mode),0o600)
            # Another real process holds the exact kernel fcntl byte.
            holder=subprocess.Popen([sys.executable,"-c",
                "import fcntl,sys;f=open(sys.argv[1],'r+b');fcntl.lockf(f,fcntl.LOCK_EX,1);print('held',flush=True);sys.stdin.readline()",str(lock)],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
            try:
                self.assertEqual(holder.stdout.readline(),"held\n")
                with self.assertRaisesRegex(ValueError,"lock still held"):
                    r.quiesce_server(shim,os.environ,root,prefix,"held",[],proof)
            finally:
                holder.communicate("\n",timeout=5)
            q=r.quiesce_server(shim,os.environ,root,prefix,"released",[],proof)
            self.assertTrue(q["lock_unowned"])
            # Other exit codes must fail regardless of lock state.
            for tag,kill,wait in (("badkill",2,0),("badwait",1,3)):
                shim.write_text("#!"+sys.executable+f"\nimport sys\nraise SystemExit({kill} if sys.argv[1]=='-k' else {wait})\n")
                with self.assertRaises(ValueError):
                    r.quiesce_server(shim,os.environ,root,prefix,tag,[],proof)
            lock.unlink()
            with self.assertRaises(FileNotFoundError):
                proof(prefix)
            target=root/"target"
            target.write_bytes(b"untouched")
            lock.symlink_to(target)
            with self.assertRaises(ValueError):
                proof(prefix)
            self.assertEqual(target.read_bytes(),b"untouched")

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
