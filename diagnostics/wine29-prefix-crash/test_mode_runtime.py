#!/usr/bin/env python3
"""Synthetic oracle mutations and actual old boot receipt (local and hosted)."""
import argparse,copy,io,json,struct,tarfile,tempfile,unittest,zipfile
from pathlib import Path
import mode_archive as archive,mode_oracle as oracle
HERE=Path(__file__).resolve().parent
PINS=json.loads((HERE/'mode_pins.json').read_text())
BITS=64
PID='b8'
def value(w,h,r=0,f=60):
    b=bytearray(148)
    struct.pack_into('<Iii',b,0,0x1c0020,0,0)
    for o,v in [(96,32),(100,w),(104,h),(112,f)]:struct.pack_into('<I',b,o,v)
    b[116:]=bytes([r])*32
    return b
def fixture(role='candidate',original_frequency=60,restored_frequency=60):
    rows=[f'MODE_PID {BITS} {PID}',f'MODE_DISPLAY original {BITS} 1280 800 32 {original_frequency} 0 0',
          f'MODE_DISPLAY advertised_change {BITS} 800 600 32 60 0 0',
          f'MODE_DISPLAY advertised_restore {BITS} 1280 800 32 60 0 0',
          f'MODE_DISPLAY changed {BITS} 800 600 32 60 0 0']
    for r in (1,2):
        old={'Current':value(800,600),'Registry':value(1280,800)}
        seed={};post={}
        for key,v in old.items():rows.append(f'MODE_RECORD before {BITS} {r} {key} {v.hex()}')
        for which,key in enumerate(('Current','Registry'),1):
            s=bytearray(old[key]);s[30:34]=bytes((0xc1,BITS,r,which));s[116:]=bytes((0xa0+r+which,))*32
            if which==2:struct.pack_into('<ii',s,4,17+r,23+r)
            seed[key]=s;rows.append(f'MODE_RECORD seed {BITS} {r} {key} {s.hex()}')
            a=bytearray(s);struct.pack_into('<ii',a,4,0,0);a[116:]=bytes([0 if role=='candidate' else 0x79])*32
            post[key]=a
        rows.extend([f'MODE_TAG REFRESH_BEGIN {BITS} {r}',f'00{PID}:00f0:trace:x11drv:X11DRV_UpdateDisplayDevices via "XRandR 1.2"',
                     f'00{PID}:00f0:trace:system:add_modes current test, host_modes_count 1, host_modes ptr, param ptr',
                     f'MODE_TAG REFRESH_END {BITS} {r}'])
        for key,a in post.items():rows.append(f'MODE_RECORD after {BITS} {r} {key} {a.hex()}')
        rows.append(f'MODE_DISPLAY refresh{r} {BITS} 800 600 32 60 0 0')
    rows.extend([f'MODE_DISPLAY restored {BITS} 1280 800 32 {restored_frequency} 0 0',f'MODE_RECORD restored {BITS} 0 Current {value(1280,800,f=restored_frequency).hex()}',f'MODE_TAG DONE {BITS} 0'])
    return ('\n'.join(rows)+'\n').encode()
def mutate(raw,phase,r,key,offset,data):
    lines=raw.decode().splitlines()
    prefix=f'MODE_RECORD {phase} {BITS} {r} {key} '
    found=0
    for i,line in enumerate(lines):
        if line.startswith(prefix):
            b=bytearray.fromhex(line[len(prefix):]);b[offset:offset+len(data)]=data;lines[i]=prefix+b.hex();found+=1
    assert found==1
    return ('\n'.join(lines)+'\n').encode()
class RuntimeOracle(unittest.TestCase):
    def test_positive_and_baseline_limitation(self):
        a=oracle.probe(fixture(),BITS,'candidate');self.assertEqual(len(a['rounds']),4)
        self.assertEqual(oracle.probe(fixture('baseline'),BITS,'baseline')['status'],'BASELINE_NONZERO_TAIL_OBSERVED')
        self.assertEqual(oracle.probe(fixture(),BITS,'baseline')['status'],'BASELINE_NONZERO_TAIL_NOT_REPRODUCED')
    def test_cold_init_and_noop_not_green(self):
        raw=fixture()
        for x in (mutate(raw,'after',1,'Current',30,b'\0'*4),
                  mutate(raw,'after',2,'Registry',30,b'\0'*4),
                  mutate(raw,'after',1,'Registry',116,bytes([0xa3])*32)):
            with self.assertRaises(ValueError):oracle.probe(x,BITS,'candidate')
    def test_tail_and_legitimate_fields(self):
        raw=fixture()
        for x in (mutate(raw,'after',2,'Current',116,b'\x09'),
                  mutate(raw,'after',1,'Current',100,struct.pack('<I',1280)),
                  mutate(raw,'after',2,'Registry',4,struct.pack('<i',19)),
                  mutate(raw,'seed',2,'Registry',96,struct.pack('<I',16))):
            with self.assertRaises(ValueError):oracle.probe(x,BITS,'candidate')
    def test_refresh_trace_wrong_pid_or_missing(self):
        raw=fixture()
        for x in (raw.replace(b'00b8:00f0:trace:system:add_modes',b'00b9:00f0:trace:system:add_modes',1),
                  raw.replace(b'00b8:00f0:trace:x11drv:X11DRV_UpdateDisplayDevices',b'other',1),
                  raw.replace(b'MODE_TAG REFRESH_BEGIN 64 2',b'MODE_TAG REFRESH_BEGIN 64 1')):
            with self.assertRaises(ValueError):oracle.probe(x,BITS,'candidate')
    def test_public_mode_control_and_shape(self):
        raw=fixture()
        for x in (raw.replace(b'MODE_DISPLAY changed 64 800 600',b'MODE_DISPLAY changed 64 1280 800'),
                  raw.replace(b'MODE_DISPLAY restored 64 1280 800',b'MODE_DISPLAY restored 64 800 600'),
                  raw.replace(b'MODE_TAG DONE 64 0\n',b''),
                  raw+b'MODE_TAG DONE 64 0\n',
                  raw.replace(b'MODE_PID 64 b8',b'MODE_PID 32 b8'),
                  raw+b'PROBE_FAIL test\n'):
            with self.assertRaises(ValueError):oracle.probe(x,BITS,'candidate')
    def test_xvfb_frequency_and_advertised_modes(self):
        for f in (0,60):
            x=oracle.probe(fixture(original_frequency=0,restored_frequency=f),BITS,'candidate')
            self.assertEqual(x['restored'][3],f)
        raw=fixture(original_frequency=0)
        for x in (fixture(original_frequency=59),fixture(original_frequency=60,restored_frequency=0),
                  fixture(original_frequency=0,restored_frequency=75),
                  raw.replace(b'advertised_change 64 800 600 32 60',b'advertised_change 64 800 600 16 60'),
                  raw.replace(b'advertised_restore 64 1280 800 32 60',b'advertised_restore 64 1280 800 32 0'),
                  raw.replace(b'MODE_DISPLAY changed 64 800 600 32 60',b'MODE_DISPLAY changed 64 800 600 32 0'),
                  mutate(raw,'before',1,'Current',112,struct.pack('<I',0)),
                  mutate(raw,'restored',0,'Current',112,struct.pack('<I',0))):
            with self.assertRaises(ValueError):oracle.probe(x,BITS,'candidate')
    def test_topology(self):
        raw=b'Screen 0: minimum 1 x 1, current 1280 x 800, maximum 1280 x 800\nscreen connected 1280x800+0+0 0mm x 0mm\n'
        self.assertEqual(oracle.topology(raw),'screen')
        for x in (raw.replace(b'current 1280 x 800',b'current 800 x 600'),
                  raw+b'screen2 connected 1280x800+0+0\n',
                  raw.replace(b'1280x800+0+0',b'1280x800+2+0')):
            with self.assertRaises(ValueError):oracle.topology(x)
class ArchiveTests(unittest.TestCase):
    def test_baseline_and_unfilled_candidate(self):
        archive.validate(PINS['baseline'],'baseline')
        if PINS['candidate'] is None:
            with self.assertRaises(ValueError):archive.read_pins(HERE/'mode_pins.json')
        else:archive.read_pins(HERE/'mode_pins.json')
        for k in ('head','applied_sysparams_sha','run','pr'):
            p=copy.deepcopy(PINS['baseline']);p[k]='' if isinstance(p[k],str) else 10
            with self.assertRaises(ValueError):archive.validate(p,'baseline')
    def test_candidate_exact_seal_and_inner_size(self):
        pin=PINS['candidate']
        self.assertEqual(pin['inner_size'],521115899)
        archive.validate(pin,'candidate')
        for k in ('head','merge','patch_tree','series_sha','outer_size','outer_sha','inner_size','inner_sha','artifact','run','pr'):
            bad=copy.deepcopy(pin);bad[k]='0'*len(bad[k]) if isinstance(bad[k],str) else 1
            with self.assertRaises(ValueError):archive.validate(bad,'candidate')
        for k in ('artifact','size','sha'):
            bad=copy.deepcopy(pin);bad['boot'][k]='0'*64 if k=='sha' else 1
            with self.assertRaises(ValueError):archive.validate(bad,'candidate')
        for n in (0,pin['outer_size'],600*1024**2+1):
            class Entry:
                file_size=n
            class Z:
                def getinfo(self,name):
                    assert name=='wine-wow64.tar.zst'
                    return Entry()
            with self.assertRaises(ValueError):archive.inner_member_size(Z(),pin)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'synthetic.zip'
            with zipfile.ZipFile(path,'w') as out:out.writestr('wine-wow64.tar.zst',b'abc')
            with zipfile.ZipFile(path) as z:
                with self.assertRaises(ValueError):archive.inner_member_size(z,pin)
                self.assertEqual(archive.inner_member_size(z,{**pin,'inner_size':3}),3)
                with self.assertRaises(ValueError):archive.inner_member_size(z,PINS['baseline'])
        bad=copy.deepcopy(PINS['baseline']);bad['inner_size']=None
        with self.assertRaises(ValueError):archive.validate(bad,'baseline')
    def test_metadata_guard(self):
        p=PINS['baseline']
        m=dict(id=p['artifact'],name='wow64-candidate-'+p['merge']+'-1',
               size_in_bytes=p['outer_size'],digest='sha256:'+p['outer_sha'],expired=False,
               workflow_run=dict(id=p['run'],repository_id=archive.REPO_ID,
                   head_repository_id=archive.REPO_ID,head_sha=p['head'],head_branch=p['branch']))
        archive.meta_ok(m,p)
        for field,val in [('expired',True),('digest','sha256:'+'0'*64),('id',1),('name','unsealed')]:
            bad=copy.deepcopy(m);bad[field]=val
            with self.assertRaises(ValueError):archive.meta_ok(bad,p)
        for field,val in [('head_sha','0'*40),('head_repository_id',0),('id',1),('head_branch','other')]:
            bad=copy.deepcopy(m);bad['workflow_run'][field]=val
            with self.assertRaises(ValueError):archive.meta_ok(bad,p)
        with self.assertRaises(ValueError):archive.meta_ok(m,p,True)
    def test_tar_guard(self):
        with tempfile.TemporaryDirectory() as d:
            def mk(name,mal=None):
                p=Path(d)/name
                with tarfile.open(p,'w') as t:
                    root=tarfile.TarInfo('.');root.type=tarfile.DIRTYPE;t.addfile(root)
                    f=tarfile.TarInfo('./file');f.size=1;t.addfile(f,io.BytesIO(b'x'))
                    l=tarfile.TarInfo('./link');l.type=tarfile.SYMTYPE;l.linkname=mal or 'file';t.addfile(l)
                return p
            archive.check_tar(mk('okay.tar'))
            for i,bad in enumerate(('../escape','/absolute','missing','link')):
                with self.assertRaises(ValueError):archive.check_tar(mk(f'bad{i}.tar',bad))
def source_checks(source):
    import hashlib,re
    c=(source/'dlls/win32u/sysparams.c').read_text()
    h=(source/'include/ntuser.h').read_text()
    x=(source/'dlls/winex11.drv/display.c').read_text()
    randr=(source/'dlls/winex11.drv/xrandr.c').read_text()
    assert hashlib.sha256((source/'dlls/win32u/sysparams.c').read_bytes()).hexdigest() in (archive.BASE,archive.FIX)
    for path,digest in {
        'include/ntuser.h':'a2ab86efc32fc2596d667f1ee4e90e1328f7aa9f4fc6181f8dc502d54bb14894',
        'include/wingdi.h':'7b2ef011171769457253034c9e209fa37445b3e19b5decb91e15ee564ddaa59c',
        'dlls/winex11.drv/display.c':'bd3b3d39832c81f6749c0e85093761c952f7eaa3f86d079d8972dea3e70601f3',
        'dlls/winex11.drv/xrandr.c':'c1c5a2aa258ac7461c6d6f32000ca0f616ba8d30d86d8e4f07b38acd935bc46a',
        'dlls/win32u/win32u.spec':'0e5a9df86292aafc97054849e4cbb74add377a2d90fb4aed53b4de859fdfcc5c',
    }.items():assert hashlib.sha256((source/path).read_bytes()).hexdigest()==digest,path
    enum=re.search(r'/\* NtUserCallNoParam codes, not compatible with Windows \*/\s*enum\s*\{(.*?)\};',h,re.S)[1]
    assert enum.split(',')[6].strip()=='NtUserCallNoParam_DisplayModeChanged'
    assert 'case NtUserCallNoParam_DisplayModeChanged:\n        display_mode_changed( FALSE );' in c
    assert 'if (!update_display_cache( TRUE ))' in c and 'if (!(status = update_display_devices( &ctx )))' in c
    assert 'device_manager->add_modes( &current_mode, mode_count, &modes->mode, param );' in x
    assert 'NtUserCallNoParam( NtUserCallNoParam_DisplayModeChanged );' in randr
    assert 'source->key = reg_create_ascii_key( NULL, source->path, REG_OPTION_VOLATILE, NULL );' in c
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--boot',type=Path);p.add_argument('--candidate-boot',type=Path);p.add_argument('--source',type=Path)
    a=p.parse_args()
    if a.boot:print('actual old boot receipt',archive.boot_receipt(a.boot,PINS['baseline']))
    if a.candidate_boot:print('actual #83 boot receipt',archive.boot_receipt(a.candidate_boot,PINS['candidate']))
    if a.source:source_checks(a.source);print('exact source opcode, backend route, volatile key proof OK')
    unittest.main(argv=['test_mode_runtime.py'],verbosity=2)
