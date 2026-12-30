import copy,datetime as dt,hashlib,importlib.util,json,tempfile,unittest,zipfile
from pathlib import Path
P=Path(__file__).resolve().parents[1]/'ci/wine88-clock-unit-seal.py'
S=importlib.util.spec_from_file_location('seal',P);seal=importlib.util.module_from_spec(S);S.loader.exec_module(seal)
NOW=dt.datetime(2026,12,30,tzinfo=dt.timezone.utc)
P2=Path(__file__).resolve().parents[1]/'ci/clock_unit_replay.py'
R=importlib.util.spec_from_file_location('replay',P2);replay=importlib.util.module_from_spec(R);R.loader.exec_module(replay)

def data():
    c=dict(schema=1,role='candidate',base=seal.HEAD68,head=seal.HEAD88,head_parent=seal.HEAD68,tree='2'*40,merge='3'*40,branch='dot/product-audio',pr=88,run=100,job=101,workflow_id=102,patch_tree='a'*40,series_sha256='b'*64,
           candidate=dict(id=103,bytes=1000,sha256='4'*64,expires='2027-01-02T00:00:00Z'),boot=dict(id=104,bytes=100,sha256='5'*64,expires='2027-01-02T00:00:00Z'),inner_bytes=5,inner_sha256=hashlib.sha256(b'inner').hexdigest())
    r=dict(id=c['run'],head_sha=c['head'],head_branch=c['branch'],workflow_id=c['workflow_id'],repository={'id':seal.RID},head_repository={'id':seal.RID},run_attempt=1,event='pull_request',path='.github/workflows/build.yml',status='completed',conclusion='success',pull_requests=[dict(number=c['pr'],head={'sha':c['head']},base={'sha':c['base']})])
    h=dict(sha=c['head'],tree={'sha':c['tree']},parents=[{'sha':c['base']}]);m=dict(sha=c['merge'],tree={'sha':c['tree']},parents=[{'sha':c['base']},{'sha':c['head']}])
    j=dict(id=c['job'],run_id=c['run'],run_attempt=1,head_sha=c['head'],name='WOW64 build (i386,x86_64)',status='completed',conclusion='success',steps=[dict(name=n,status='completed',conclusion='success') for n in seal.STEPS])
    a=dict(id=c['candidate']['id'],name=f"wow64-candidate-{c['merge']}-1",digest='sha256:'+c['candidate']['sha256'],size_in_bytes=c['candidate']['bytes'],expired=False,expires_at=c['candidate']['expires'],workflow_run=dict(id=c['run'],head_sha=c['head'],head_branch=c['branch'],repository_id=seal.RID,head_repository_id=seal.RID))
    return c,r,h,m,j,a
class Seal(unittest.TestCase):
    def test_null_and_valid_config(self):
        c,*_=data()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'cfg';p.write_text(json.dumps(c));self.assertEqual(seal.config(p),c)
            p.write_text(json.dumps(c|{'inner_bytes':None}));self.assertEqual(seal.config(p)['inner_bytes'],None)
            p.write_text(json.dumps(c|{'candidate':None,'boot':None}));self.assertRaises(ValueError,seal.config,p)
            for k,v in [('head',None),('role','old'),('head_parent','0'*40),('branch','master'),('inner_bytes',0),('inner_bytes',650000001),('inner_bytes',True),('boot',None),('tree','x'*40)]:
                p.write_text(json.dumps(c|{k:v}));self.assertRaises(ValueError,seal.config,p)
    def test_metadata_mutations(self):
        c,r,h,m,j,a=data();seal.metadata(r,h,m,j,c);seal.artifact(a,c,'candidate',NOW)
        for index,key,value in ((0,'event','push'),(0,'head_sha','9'*40),(0,'conclusion','failure'),(1,'parents',[]),(2,'parents',[{'sha':c['head']},{'sha':c['base']}]),(3,'steps',j['steps'][:-1])):
            args=copy.deepcopy([r,h,m,j]);args[index][key]=value;self.assertRaises(ValueError,seal.metadata,*args,c)
        for k,v in [('expired',True),('digest','sha256:'+'a'*64),('name','other')]:self.assertRaises(ValueError,seal.artifact,a|{k:v},c,'candidate',NOW)
    def test_zip_seal(self):
        c,*_=data()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);z=p/'c.zip'
            with zipfile.ZipFile(z,'w') as f:
                f.writestr('BUILD-INFO.txt',seal.info(c));f.writestr('SHA256SUMS',seal.sums(c));f.writestr(seal.ARCHIVE,b'inner')
            c['candidate']|={'bytes':z.stat().st_size,'sha256':seal.sha(z)};seal.extract(z,p/'package',c)
            seal.extract(z,p/'unknown-size',c|{'inner_bytes':None});seal.verify_package(p/'unknown-size',c|{'inner_bytes':None})
            self.assertRaises(ValueError,seal.verify_package,p/'unknown-size',c|{'inner_bytes':4})
            self.assertRaises(ValueError,seal.verify_package,p/'unknown-size',c|{'inner_bytes':None,'inner_sha256':'e'*64})
            self.assertRaises(ValueError,seal.extract,z,p/'wrong-outer',c|{'candidate':c['candidate']|{'sha256':'f'*64},'inner_bytes':None})
            (p/'package'/seal.ARCHIVE).write_bytes(b'alter');self.assertRaises(ValueError,seal.verify_package,p/'package',c)
            z2=p/'bad.zip'
            with zipfile.ZipFile(z2,'w') as f:
                f.writestr('BUILD-INFO.txt',seal.info(c));f.writestr('SHA256SUMS',seal.sums(c));f.writestr(seal.ARCHIVE,b'inner');f.writestr('../oops',b'x')
            c['candidate']|={'bytes':z2.stat().st_size,'sha256':seal.sha(z2)};self.assertRaises(ValueError,seal.extract,z2,p/'bad',c)
    def test_boot(self):
        c,*_=data()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'boot.zip'
            with zipfile.ZipFile(p,'w') as z:
                z.writestr('tested-SHA256SUMS',seal.sums(c));z.writestr('boot-step.log','PASS PE32 (fresh prefix)\nPASS PE64 (fresh prefix)\n');z.writestr('pe32.log','wow64-probe-ok:32\n');z.writestr('pe64.log','wow64-probe-ok:64\n')
            c['boot']|={'bytes':p.stat().st_size,'sha256':seal.sha(p)};seal.boot(p,c)
            with zipfile.ZipFile(p,'w') as z:
                z.writestr('tested-SHA256SUMS',seal.sums(c));z.writestr('boot-step.log','PASS PE32 (fresh prefix)\nPASS PE64 (fresh prefix)\n');z.writestr('pe32.log','wow64-probe-ok:32\n');z.writestr('pe64.log','not run\n')
            c['boot']|={'bytes':p.stat().st_size,'sha256':seal.sha(p)};self.assertRaises(ValueError,seal.boot,p,c)
class Clock(unittest.TestCase):
    def test_stopped_and_reset_mutations(self):
        for role,d in (('old',576000),('candidate',144000)):
            rows=[(i,576000,d,d,576000,0) for i in range(2)]
            self.assertTrue(replay.check_receipts(role,rows,(0,0,0,0)).startswith(('BASELINE','PASS')))
            for bad in [rows[:1],rows[::-1],[rows[0],(1,576000,d,d+1,576000,0)],[(0,576000,d,d,576000,1),rows[1]]]:
                self.assertRaises(ValueError,replay.check_receipts,role,bad,(0,0,0,0))
            for badreset in [(0,1,0,0),(1,0,0,0),(0,0,0,1)]:
                self.assertRaises(ValueError,replay.check_receipts,role,rows,badreset)
        self.assertRaises(ValueError,replay.check_receipts,'candidate',[(i,576000,576000,576000,576000,0) for i in range(2)],(0,0,0,0))
    def test_fixture_mutations_rejected(self):
        self.assertRaises(ValueError,replay.replace_exact,'x x',[('x','y')])
        self.assertRaises(ValueError,replay.replace_exact,'a',[('x','y')])
        self.assertRaises(ValueError,replay.make_sources,b'no',b'bad')
if __name__=='__main__':unittest.main(verbosity=2)
