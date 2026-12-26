#!/usr/bin/env python3
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('golden_diff',
    Path(__file__).resolve().parents[1]/'golden-diff.py')
golden=importlib.util.module_from_spec(spec)
spec.loader.exec_module(golden)
FIXTURE=Path(__file__).with_name('fixtures')/'golden-0092-reduced.json'

class RegionTests(unittest.TestCase):
    def test_known_misplacement_and_restoration(self):
        f=json.loads(FIXTURE.read_text())
        pieces=[f[k].encode() for k in golden.SNAPSHOTS]
        self.assertIn('Reduced exact hunk',f['label'])
        self.assertEqual(pieces[0],pieces[2])
        self.assertEqual(pieces[2],pieces[3])
        self.assertNotEqual(pieces[0],pieces[1])
        self.assertEqual(golden.compare_regions(*pieces)['classification'],'diverged')
        self.assertEqual(golden.compare_regions(*pieces[:3],pieces[1])['classification'],'clean')
    def test_drift_and_conflict(self):
        ob=b'begin\nx=1;\nkeep;\ny=2;\nend\n'
        oa=ob.replace(b'x=1;',b'x=3;')
        cb=ob.replace(b'y=2;',b'y=4;')
        expected=oa.replace(b'y=2;',b'y=4;')
        self.assertEqual(golden.compare_regions(ob,oa,cb,expected)['classification'],'drift-only')
        self.assertEqual(golden.compare_regions(ob,oa,cb,cb)['classification'],'diverged')
        overlap=ob.replace(b'x=1;',b'x=9;')
        self.assertEqual(golden.compare_regions(ob,oa,overlap,overlap)['classification'],'conflicted')
    def test_unpairable_region(self):
        for raw in (b'begin\nx\n',b'begin\nend\nend\n',
                    b'begin\n#if FOO\nx\n#endif\nend\n',
                    b'begin\n<<<<<<< ours\nend\n'):
            with self.assertRaises(golden.Invalid):
                golden.region(raw,'begin','end')
    def test_no_origin_effect_is_unpairable(self):
        unchanged=b'begin\nkeep;\nend\n'
        with self.assertRaises(golden.Invalid):
            golden.compare_regions(unchanged,unchanged,unchanged,unchanged)
    def test_duplicate_manifest(self):
        with self.assertRaises(golden.Invalid):
            golden.strict_object(b'{"version": 1, "version": 2}')

class ContractTests(unittest.TestCase):
    def setup(self,root):
        def write(name,data):
            (root/name).write_bytes(data)
            return dict(path=name,sha256=golden.sha(data))
        ob=b'begin\nx=1;\nkeep;\ny=2;\nend\n'
        oa=ob.replace(b'x=1;',b'x=3;')
        cb=ob.replace(b'y=2;',b'y=4;')
        ca=oa.replace(b'y=2;',b'y=4;')
        snapshots={k:write(k+'.c',v) for k,v in zip(golden.SNAPSHOTS,(ob,oa,cb,ca))}
        prefix=b'a'*64+b'  patches/001-first.patch\n'
        p=write('candidate-prefix.txt',prefix)
        order=write('candidate-order.txt',prefix+b'e'*64+b'  patches/002-target.patch\n')
        return dict(version=1,
            origin=dict(repository='https://github.com/ValveSoftware/wine',base='a'*40,
                        ref='b'*40,method='git-parent',target='b'*40),
            candidate=dict(repository='https://github.com/CaskPort/wine',base='c'*40,
                           ref='d'*40,method='strict-apply',target='patches/002-target.patch',
                           target_sha256='e'*64,prefix=p,prefix_count=1,order=order),
            region=dict(path='file.c',start='begin',end='end'),snapshots=snapshots)
    def test_contract_and_negatives(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();m=self.setup(root)
            result=golden.evaluate(root,m)
            invalid=copy.deepcopy(m);invalid['version']=True
            self.assertEqual(golden.evaluate(root,invalid)['classification'],'unpairable')
            self.assertEqual(result['classification'],'drift-only')
            self.assertEqual(result,golden.evaluate(root,m))
            self.assertEqual(result['candidate_prefix_count'],1)
            for side,key,bad in [('origin','base','short'),('origin','method','hunk-fixture'),
                                 ('candidate','prefix_count',0),('candidate','target','patches/001-first.patch'),
                                 ('candidate','target_sha256','bad'),('candidate','target_sha256','f'*64)]:
                x=copy.deepcopy(m);x[side][key]=bad
                self.assertEqual(golden.evaluate(root,x)['classification'],'unpairable')
            # A self-consistent prefix digest still fails if file order is wrong.
            x=copy.deepcopy(m);wrong=root/'wrong-order.txt'
            raw=b'e'*64+b'  patches/002-target.patch\n'+b'a'*64+b'  patches/001-first.patch\n'
            wrong.write_bytes(raw);x['candidate']['order']=dict(path=wrong.name,sha256=golden.sha(raw))
            self.assertEqual(golden.evaluate(root,x)['classification'],'unpairable')
            x=copy.deepcopy(m);del x['snapshots']['origin_before']
            self.assertEqual(golden.evaluate(root,x)['classification'],'unpairable')
            x=copy.deepcopy(m);x['snapshots']['origin_before']['path']=42
            self.assertEqual(golden.evaluate(root,x)['classification'],'unpairable')
            file=root/'origin_before.c';file.write_bytes(b'tampered\n')
            self.assertEqual(golden.evaluate(root,m)['classification'],'unpairable')
            file.unlink();file.symlink_to(root/'origin_after.c')
            self.assertEqual(golden.evaluate(root,m)['classification'],'unpairable')
    def test_cli_determinism_and_exit(self):
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();m=self.setup(root);p=root/'manifest.json'
            p.write_text(json.dumps(m))
            run=lambda:subprocess.run([sys.executable,str(Path(golden.__file__)),str(p)],
                                       stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            a=run();b=run()
            self.assertEqual(a.returncode,0)
            self.assertEqual(a.stdout,b.stdout)
            self.assertEqual(json.loads(a.stdout)['classification'],'drift-only')
            m['origin']={'method':'reduced-hunk'};p.write_text(json.dumps(m))
            a=run()
            self.assertEqual(a.returncode,1)
            self.assertEqual(json.loads(a.stdout)['classification'],'unpairable')
    def test_missing_source_scope_stays_unpairable(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();m=self.setup(root)
            m['origin']={'method':'reduced-hunk'}
            self.assertEqual(golden.evaluate(root,m)['classification'],'unpairable')

if __name__=='__main__':
    unittest.main()
