"""Source-derived host directory controls and authentic prior two-lane red."""
import hashlib,io,json,os,subprocess,tempfile,unittest,zipfile
from pathlib import Path
import idle_startup as s,passive,history
class Startup(unittest.TestCase):
    def test_minimal_drive_c_only(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            self.assertEqual(s.prepare(p),dict.fromkeys(s.PATHS,False)|{'drive_c':True})
            self.assertEqual(sorted(x.name for x in p.iterdir()),['drive_c'])
            self.assertFalse(s.server_ready(p))
            (p/'drive_c/windows/system32').mkdir(parents=True)
            self.assertFalse(s.server_ready(p))
            (p/'drive_c/windows/syswow64').mkdir()
            self.assertTrue(s.server_ready(p))
    def test_reject_preexisting_or_symlink_layout(self):
        with tempfile.TemporaryDirectory() as d,tempfile.TemporaryDirectory() as e:
            p=Path(d)
            (p/'user.reg').write_text('old')
            with self.assertRaises(ValueError):s.prepare(p)
            (p/'user.reg').unlink();(p/'drive_c').symlink_to(e)
            with self.assertRaises(ValueError):s.directory_state(p)
    def test_client_roles_are_not_guessed(self):
        self.assertEqual(s.client_roles({'active':[]}),[])
        a=[dict(role='client',staged=True,pid=2**30,start='0')]
        self.assertEqual(s.client_roles({'active':a})[0]['role'],'UNREADABLE_OR_DEPARTED')

def actual(path):
    raw=path.read_bytes()
    assert len(raw)==380468 and hashlib.sha256(raw).hexdigest()=='a7e9b3115316ce7164dc37ba30893cb1b3392c4bdff86a4c60b91275ff55712d'
    with zipfile.ZipFile(io.BytesIO(raw)) as out:
        assert out.namelist()==['idle-evidence.zip']
        with zipfile.ZipFile(io.BytesIO(out.read('idle-evidence.zip'))) as z:
            a=json.loads(z.read('ordinary/result.json'));b=json.loads(z.read('foreground_idle45/result.json'))
            for r in (a,b):
                assert r['cleanup_proven'] and r['forced_cleanup'] and r['frozen_before_cleanup'] and r['observation_bound_reached']
                assert r['archive_sha256']=='98476603b5a6dfbeb38ddcdd24ee3b8b1d7972421b041c2546b9e98eed45decf'
                assert r['commands'][-1]['rc']==0 and not r['samples'][-1]['crash']
            assert a['status']=='HELD_VALID_AT_BOUND' and a['samples'][-1]['process']['clients']==11
            assert passive.valid(a['samples'][-1]['hives'])
            for name,h in a['samples'][-1]['hives'].items():
                assert hashlib.sha256(z.read('ordinary/'+name)).hexdigest()==h['sha256']
            assert b['status']=='HELD_HIVES_MISSING_AT_BOUND' and b['samples'][-1]['process']['clients']==2
            assert all(h=={'present':False} for h in b['samples'][-1]['hives'].values())
            assert b['commands'][0]['args']==['-f','-d1','-p45'] and b['commands'][-1]['args']==['wineboot.exe','--init']
            assert z.read('ordinary/frozen-boot.log').count(b'could not open working directory')==0
            assert z.read('foreground_idle45/frozen-boot.log').count(b'could not open working directory')==3
            m=json.loads(z.read('foreground_idle45/frozen-server-stream.json'))
            assert m['raw_bytes']==23976638 and m['complete_lines']==272632 and not m['error'] and not m['eof'] and not m['source_sigsegv_message']
            assert z.read('foreground_idle45/frozen-server.log')==f"wineserver: starting (pid={b['owner']['pid']})\n".encode()
    print('authenticated prior ordinary held-valid and empty foreground held-missing, exact warning contrast')

def source_probe(root):
    # Exact locally retrieved old source; registry has authenticated Valve
    # overlay applied using the literal relevant file path.
    def blob(p):
        return subprocess.check_output(['git','hash-object',str(p)],text=True).strip()
    r=root/'server/registry.c';client=root/'dlls/ntdll/unix/server.c'
    assert blob(r)=='9ee6eb946543ac956896fbed3bf9ec6df7e26019'
    assert blob(client)=='17848a112ccec93468557d229cfb1282dfa77a2a'
    c=client.read_text()
    assert c.index('mkdir( "dosdevices"')<c.index('mkdir( "drive_c"')<c.index('symlink( "../drive_c"')
    connect=c.split('static int server_connect(void)',1)[1]
    assert connect.index('setup_config_dir();')<connect.index('start_server(')
    t=r.read_text();block=t.split('/* create windows directories */',1)[1].split('/* go back to the server dir */',1)[0]
    assert 'mkdir( "drive_c/windows", 0777 )' in block
    with tempfile.TemporaryDirectory() as d:
        p=Path(d);src=p/'mkdir.c';exe=p/'mkdir'
        src.write_text('#include <sys/stat.h>\n#define IMAGE_FILE_MACHINE_I386 0x14c\n#define IMAGE_FILE_MACHINE_ARMNT 0x1c4\nint main(void){unsigned i,supported_machines_count=2,supported_machines[]={0x8664,0x14c};'+block+'return 0;}\n')
        subprocess.run(['gcc','-Wall','-Wextra','-Werror',str(src),'-o',str(exe)],check=True)
        a=p/'empty';a.mkdir();subprocess.run([exe],cwd=a,check=True)
        assert not any(s.directory_state(a).values())
        # The later client mkdir creates drive_c only, not missing Windows dirs.
        (a/'drive_c').mkdir();assert not s.server_ready(a)
        b=p/'minimal';b.mkdir();s.prepare(b)
        subprocess.run([exe],cwd=b,check=True);assert s.server_ready(b)
    print('actual extracted init_registry mkdir block: missing-parent negative and one-directory positive PASS')
if __name__=='__main__':
    import argparse,sys
    p=argparse.ArgumentParser();p.add_argument('--actual',type=Path);p.add_argument('--source',type=Path);a=p.parse_args()
    if a.actual:actual(a.actual)
    if a.source:source_probe(a.source)
    unittest.main(argv=['test_idle_startup.py'],verbosity=2)
