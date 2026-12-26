#!/usr/bin/env python3
import copy
import io
import unittest
import zipfile
import replay

class ReplayTests(unittest.TestCase):
    def fixture(self):
        aid,size,digest=replay.PINS['candidate']
        return dict(id=aid,size_in_bytes=size,digest='sha256:'+digest,expired=False,
                    workflow_run=dict(id=int(replay.RUN),head_sha=replay.HEAD,
                                      repository_id=1389904798,head_repository_id=1389904798,
                                      head_branch='dot/diag-wine68-native-i386-v4'))
    def test_outer(self):
        aid,size,digest=replay.PINS['candidate']
        m=self.fixture()
        replay.check_outer('candidate',m,size,digest)
        for target,key,bad in (('', 'id', 1),('', 'expired',True),('', 'digest','sha256:bad'),
                               ('workflow_run','head_sha','bad'),('workflow_run','id',2),
                               ('workflow_run','repository_id',1),('workflow_run','head_repository_id',1),
                               ('workflow_run','head_branch','wrong')):
            x=copy.deepcopy(m)
            (x[target] if target else x)[key]=bad
            with self.subTest(key=key),self.assertRaises(RuntimeError):
                replay.check_outer('candidate',x,size,digest)
        for n,d in ((size-1,digest),(size,'bad')):
            with self.assertRaises(RuntimeError):
                replay.check_outer('candidate',m,n,d)
    def test_zip(self):
        def make(names):
            b=io.BytesIO()
            with zipfile.ZipFile(b,'w') as z:
                for n in names:z.writestr(n,'abc')
            return zipfile.ZipFile(b)
        self.assertEqual(replay.regular_zip(make(['a','b']),6),{'a','b'})
        for names in (['../a'],['/a'],['a/'],['a\\b'],['a','a']):
            with self.subTest(names=names),self.assertRaises(RuntimeError):
                replay.regular_zip(make(names),100)
        with self.assertRaises(RuntimeError):
            replay.regular_zip(make(['a']),2)
    def test_receipt(self):
        replay.check_flush(replay.RECEIPT+'\n')
        for out in ('', replay.RECEIPT.replace('OPEN=0','OPEN=5'),
                    replay.RECEIPT+'\n'+replay.RECEIPT,
                    replay.RECEIPT+'\nPREFIX_FLUSH HKLM=5'):
            with self.subTest(out=out),self.assertRaises(RuntimeError):
                replay.check_flush(out)
    def test_hive_gate(self):
        good={name:dict(present=True, header=True, arch=True) for name in replay.HIVES}
        self.assertTrue(replay.valid_hives(good))
        for name,key in (('system.reg','arch'),('system.reg','present'),
                         ('user.reg','header'),('userdef.reg','present')):
            x=copy.deepcopy(good); x[name][key]=False
            self.assertFalse(replay.valid_hives(x))
    def test_pe(self):
        class Fake:
            def __init__(self,data):self.data=data
            def read_bytes(self):return self.data
        raw=bytearray(128);raw[:2]=b'MZ';raw[60:64]=(64).to_bytes(4,'little')
        raw[64:70]=b'PE\0\0\x4c\x01';raw[88:90]=b'\x0b\x01'
        replay.pe32(Fake(raw))
        for off,bad in ((0,0),(68,0x64),(88,0x0b),(89,2)):
            x=raw[:];x[off]=bad
            if x==raw:continue
            with self.assertRaises(RuntimeError):replay.pe32(Fake(x))

if __name__=='__main__':
    unittest.main()
