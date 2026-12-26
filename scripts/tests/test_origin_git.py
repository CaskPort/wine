#!/usr/bin/env python3
import importlib.util
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('origin_git',
    Path(__file__).resolve().parents[1]/'origin-git.py')
origin=importlib.util.module_from_spec(spec)
spec.loader.exec_module(origin)

class RealGitTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='origin-git-test-')
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.repo=self.root/'repo';self.repo.mkdir()
        self.git('init','-q','-b','main')
        self.git('config','user.name','Fixture')
        self.git('config','user.email','fixture@example.invalid')
        (self.repo/'src').mkdir()
        self.file=self.repo/'src/a.c'
        self.before=b'int a = 1;\n'
        self.after=b'int a = 2;\n'
        self.file.write_bytes(self.before);self.parent=self.commit('before')
        self.file.write_bytes(self.after);self.target=self.commit('after')

    def git(self,*args):
        return subprocess.check_output(['git','-C',str(self.repo),*args],
                                       stderr=subprocess.PIPE).decode().strip()
    def commit(self,message):
        self.git('add','-A');self.git('commit','-qm',message)
        return self.git('rev-parse','HEAD')

    def test_export_reads_commit_not_dirty_worktree(self):
        self.file.write_bytes(b'dirty\n')
        g=origin.Git(self.repo)
        index=g.gitdir/'index';index_before=index.read_bytes()
        receipt,payloads=origin.authenticate(g,self.target,'src/a.c')
        self.assertEqual(receipt['origin_parent'],self.parent)
        self.assertEqual(payloads,dict(before=self.before,after=self.after))
        self.assertEqual(receipt['snapshots']['before']['blob_oid'],
                         self.git('rev-parse',self.parent+':src/a.c'))
        self.assertEqual(receipt['snapshots']['after']['sha256'],origin.sha(self.after))
        self.assertEqual(len(receipt['snapshots']['after']['tree_chain']),2)
        out=self.root/'output'
        origin.export(g,out,receipt,payloads)
        self.assertEqual((out/'before.source').read_bytes(),self.before)
        self.assertEqual((out/'after.source').read_bytes(),self.after)
        self.assertEqual(json.loads((out/'receipt.json').read_text()),receipt)
        self.assertEqual(index.read_bytes(),index_before)
        self.assertEqual(self.file.read_bytes(),b'dirty\n')
        with self.assertRaises(origin.Invalid):origin.export(g,out,receipt,payloads)
        with self.assertRaises(origin.Invalid):origin.export(g,self.repo/'new',receipt,payloads)
        self.assertFalse((self.repo/'new').exists())

    def test_short_wrong_parent_and_path(self):
        g=origin.Git(self.repo)
        for target,parent,path in [
            (self.target[:12],None,'src/a.c'),(self.target,self.target,'src/a.c'),
            (self.target,self.parent[:12],'src/a.c'),(self.target,None,'src/missing.c'),
            (self.target,None,'../src/a.c'),(self.target,None,'/src/a.c'),
            (self.target,None,'src//a.c'),(self.target,None,'src/./a.c'),
            (self.parent,None,'src/a.c')]:
            with self.subTest(target=target,parent=parent,path=path),self.assertRaises(origin.Invalid):
                origin.authenticate(g,target,path,parent)

    def test_symlinks_and_deleted_file(self):
        self.file.unlink();self.file.symlink_to('missing.c')
        symlink=self.commit('symlink')
        g=origin.Git(self.repo)
        with self.assertRaises(origin.Invalid):origin.authenticate(g,symlink,'src/a.c')
        self.file.unlink();deleted=self.commit('deleted')
        with self.assertRaises(origin.Invalid):origin.authenticate(g,deleted,'src/a.c')
        link=self.repo/'link';link.symlink_to('src',target_is_directory=True)
        target=self.commit('dir symlink')
        with self.assertRaises(origin.Invalid):origin.authenticate(g,target,'link/a.c')
        (self.repo/'unrelated').write_text('keep link');next_commit=self.commit('keep symlink')
        with self.assertRaisesRegex(origin.Invalid,'non-directory path component'):
            origin.authenticate(g,next_commit,'link/a.c')

    def test_merge_requires_explicit_direct_parent(self):
        self.git('checkout','-qb','side',self.parent)
        (self.repo/'other').write_text('side')
        side=self.commit('side')
        self.git('checkout','-q','main')
        self.git('merge','--no-ff','-qm','merge','side')
        merged=self.git('rev-parse','HEAD')
        g=origin.Git(self.repo)
        with self.assertRaises(origin.Invalid):origin.authenticate(g,merged,'src/a.c')
        receipt,payloads=origin.authenticate(g,merged,'src/a.c',side)
        self.assertEqual(receipt['all_parents'],[self.target,side])
        self.assertEqual(payloads,dict(before=self.before,after=self.after))
        with self.assertRaises(origin.Invalid):origin.authenticate(g,merged,'src/a.c',self.parent)

    def test_supplied_bytes_and_missing_local_blob(self):
        bf=self.root/'before';af=self.root/'after'
        bf.write_bytes(self.before);af.write_bytes(self.after)
        g=origin.Git(self.repo)
        missing=self.git('rev-parse',self.parent+':src/a.c')
        obj=g.common/'objects'/missing[:2]/missing[2:]
        self.assertTrue(obj.is_file());obj.unlink()  # disposable test repository only
        with self.assertRaisesRegex(origin.Invalid,'local blob export unavailable'):
            origin.authenticate(g,self.target,'src/a.c')
        receipt,payloads=origin.authenticate(g,self.target,'src/a.c',before=bf,after=af)
        self.assertEqual(receipt['byte_source'],'supplied-snapshot-matched-git-tree')
        self.assertEqual(payloads,dict(before=self.before,after=self.after))
        self.assertFalse(obj.exists())
        af.write_bytes(b'tampered\n')
        with self.assertRaises(origin.Invalid):origin.authenticate(g,self.target,'src/a.c',before=bf,after=af)
        af.unlink();af.symlink_to(bf)
        with self.assertRaises(origin.Invalid):origin.authenticate(g,self.target,'src/a.c',before=bf,after=af)
        with self.assertRaises(origin.Invalid):origin.authenticate(g,self.target,'src/a.c',before=bf)

    def test_replace_ref_ignored(self):
        self.git('replace',self.target,self.parent)
        g=origin.Git(self.repo)
        _,payloads=origin.authenticate(g,self.target,'src/a.c')
        self.assertEqual(payloads['after'],self.after)

    def test_cli_deterministic_and_fail_closed(self):
        cmd=[sys.executable,str(Path(origin.__file__)),'--repo',str(self.repo),
             '--commit',self.target,'--path','src/a.c']
        x=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        y=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        self.assertEqual(x.returncode,0)
        self.assertEqual(x.stdout,y.stdout)
        self.assertEqual(json.loads(x.stdout)['origin_commit'],self.target)
        bad=subprocess.run(cmd+['--parent',self.target],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        self.assertEqual(bad.returncode,1);self.assertFalse(bad.stdout)
        self.assertEqual(json.loads(bad.stderr)['status'],'UNVERIFIED')

    def test_raw_rehash_rejects_mismatched_bytes(self):
        g=origin.Git(self.repo);wanted=origin.git_hash('blob',self.before)
        def fake(*args):
            if args[:2]==('cat-file','-t'):return b'blob\n'
            if args[:2]==('cat-file','-s'):return str(len(self.after)).encode()+b'\n'
            return self.after
        from unittest.mock import patch
        with patch.object(g,'run',side_effect=fake),self.assertRaisesRegex(origin.Invalid,'hash mismatch'):
            g.object('blob',wanted)

    def test_sha256_repo_rejected(self):
        other=self.root/'sha256'
        subprocess.run(['git','init','-q','--object-format=sha256',str(other)],check=True)
        with self.assertRaises(origin.Invalid):origin.Git(other)

if __name__=='__main__':
    unittest.main()
