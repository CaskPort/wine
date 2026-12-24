"""Hosted-only native i386 proof, not a WoW64 smoke test."""
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import signal
import tempfile
import time
import json

EVIDENCE = None

def snapshot_session(pid):
    rows=[]
    for p in Path('/proc').iterdir():
        if not p.name.isdigit(): continue
        try:
            raw=(p/'stat').read_text();end=raw.rfind(')'); fields=raw[end+2:].split()
            if int(fields[3])!=pid and int(p.name)!=pid: continue
            name=raw[raw.index('(')+1:end]
            rows.append((int(p.name),int(fields[1]),fields[0],name[:80]))
        except (OSError,ValueError,IndexError): pass
    return sorted(rows)

def bounded_stream(label, output, errors):
    if EVIDENCE is None: return
    name=re.sub(r'[^a-z0-9]+','-',label.lower()).strip('-')
    for key,stream in [('stdout',output),('stderr',errors)]:
        size=os.fstat(stream.fileno()).st_size
        cap=131072
        (EVIDENCE/(name+'-'+key+'.log')).write_bytes(os.pread(stream.fileno(),cap,max(0,size-cap)))
        print(f'{label} {key} bytes={size} retained={min(cap,size)}',flush=True)


def require(cond, message):
    if not cond:
        raise RuntimeError(message)


def check_thread(src, output):
    lines = [i for i, line in enumerate(src.splitlines(), 1)
             if 'Multiple threads have TEB' in line and 'ok(' in line]
    require(len(lines) == 3, "unique TEB assertions changed")
    for n in lines:
        require(re.search(rf'thread\.c:{n}:\s*Test succeeded$', output, re.M),
                f"no passing TEB assertion on line {n}")
    require('Tests skipped:' not in output and 'Test failed:' not in output and
            re.search(r':thread:.* tests executed .* 0 failures\), 0 skipped\.', output),
            "thread test incomplete, failed or skipped")


def verify_maps(pid, stage, library):
    proc = Path('/proc') / str(pid)
    exe = (proc / 'exe').resolve(strict=True)
    require(exe.is_relative_to(stage) and exe.name in ('wine', 'wine-preloader'),
            f"unexpected loader {exe}")
    for path in [exe, library]:
        with path.open('rb') as f:
            header = f.read(20)
        require(header[:6] == b'\x7fELF\x01\x01' and header[18:] == b'\x03\x00',
                f"not ELF32 i386: {path}")
    st = library.stat()
    for row in (proc / 'maps').read_text().splitlines():
        data = row.split(None, 5)
        if len(data) != 6 or not data[-1].endswith('/ntdll.so') or 'x' not in data[1]:
            continue
        device = tuple(int(x, 16) for x in data[3].split(':'))
        require(Path(data[5]) == library and int(data[4]) == st.st_ino and
                device == (os.major(st.st_dev), os.minor(st.st_dev)), "foreign ntdll")
        print("live staged mapping:", exe, row, flush=True)
        return
    raise RuntimeError("no executable staged ntdll mapping")


def run_stage(label, argv, env, seconds, inspect=None):
    # Descendants may inherit standard handles. Never wait for a pipe's EOF.
    print(f"BEGIN {label} ({seconds}s)", flush=True)
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        with sp.Popen(argv, env=env, stdin=sp.PIPE if inspect else sp.DEVNULL,
                      stdout=output, stderr=errors if inspect else sp.STDOUT,
                      start_new_session=True) as child:
            try:
                if inspect:
                    deadline = time.monotonic() + seconds
                    while True:
                        data = os.pread(output.fileno(), 128, 0)
                        if b'\n' in data:
                            require(data.splitlines()[0] == b'READY', 'unexpected probe output')
                            break
                        require(child.poll() is None, f"exit {child.returncode} before READY")
                        require(time.monotonic() < deadline, 'READY timed out')
                        time.sleep(.05)
                    print("READY; checking live mapping", flush=True)
                    inspect(child.pid)
                    print("mapping passed; waiting for probe exit", flush=True)
                    child.stdin.write(b'Y\n')
                    child.stdin.close()
                    seconds = 15
                rc = child.wait(timeout=seconds)
                require(rc == 0, f"{label} exit {rc}")
                size = os.fstat(output.fileno()).st_size
                require(label != 'ntdll thread' or size <= 4194304, 'unexpectedly large thread output')
                cap=4194304 if label=='ntdll thread' else 131072
                result = os.pread(output.fileno(), cap, max(0,size-cap)).decode(errors='replace')
                bounded_stream(label,output,errors)
            except BaseException:
                print(f"FAIL {label} pid={child.pid} rc={child.poll()}", flush=True)
                bounded_stream(label,output,errors)
                (EVIDENCE/'failed-session.json').write_text(json.dumps(snapshot_session(child.pid)))
                prefix = Path(env['WINEPREFIX'])
                print("prefix, system.reg, drive_c:", prefix.is_dir(),
                      (prefix / 'system.reg').is_file(), (prefix / 'drive_c').is_dir(), flush=True)
                for name, stream in [('stdout', output), ('stderr', errors)]:
                    pos = max(0, os.fstat(stream.fileno()).st_size - 4096)
                    print(name, repr(os.pread(stream.fileno(), 4096, pos)), flush=True)
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                raise
    print(f"END {label}", flush=True)
    return result.replace('\r\n', '\n')


def main(evidence):
    global EVIDENCE
    EVIDENCE=Path(evidence).resolve(); EVIDENCE.mkdir(parents=True,exist_ok=True)
    require(os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted','hosted only')
    work = Path.cwd().resolve()
    seal=json.loads((work/'seal.json').read_text())
    require(seal['status']=='PRE_RUNTIME_UNVERIFIED' and seal['head']==os.environ['GITHUB_SHA'] and seal['run']==os.environ['GITHUB_RUN_ID'],'wrong archive seal')
    test=work/'ntdll_test.exe'
    stage = work / 'stage/usr'
    wine = stage / 'bin/wine'
    server = stage / 'bin/wineserver'
    prefix = work / 'fresh'
    require(not prefix.exists() and not list(stage.rglob('x86_64-unix')), "not isolated")
    library, = stage.glob('lib*/wine/i386-unix/ntdll.so')
    home=work/'home';home.mkdir(mode=0o700)
    env = {k: v for k, v in os.environ.items() if k in ('DISPLAY','XAUTHORITY')}
    require(env.get('DISPLAY','').startswith(':') and Path(env['XAUTHORITY']).is_file(),'private X display required')
    env.update(HOME=str(home),PATH='/usr/bin:/bin',LC_ALL='C',WINEARCH='win32',WINEPREFIX=str(prefix),WINELOADER=str(wine),
               WINESERVER=str(server),WINEDEBUG='-all',WINEDLLOVERRIDES='mscoree,mshtml,winemenubuilder.exe=d',
               WINETEST_REPORT_SUCCESS='1',WINETEST_REPORT_FLAKY='1')
    print('NATIVE_OFFLINE_BOOT_OVERRIDES',env['WINEDLLOVERRIDES'],flush=True)
    print('Baseline cold boot had no such overrides; Mono timeout cause unproved.',flush=True)
    try:
        run_stage('fresh wineboot', [wine, 'wineboot.exe', '-i'], {**env,'WINEDEBUG':'-all,+wineboot,+setupapi,+mscoree'}, 80)
        require('#arch=win32' in (prefix/'system.reg').read_text().splitlines(),'wrong initialized architecture')
        print('NATIVE_COLD_BOOT_PASS',flush=True)
        run_stage('native probe', [wine, work / 'probe.exe'], env, 35,
                  lambda pid: verify_maps(pid, stage, library))
        print('NATIVE_PE32_TIB_AND_LIVE_ELF32_PASS',flush=True)
        result = run_stage('ntdll thread', [wine, test, 'thread'], env, 120)
        print(result[-4096:], flush=True)
        check_thread((work/'thread.c').read_text(), result)
        print('NATIVE_THREAD_TEB_ASSERTIONS_PASS',flush=True)
        require('#arch=win32' in (prefix / 'system.reg').read_text().splitlines(),
                "wrong prefix")
    finally:
        for action in ('-k','-w'):
            r=sp.run([server,action],env=env,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=30,check=False)
            print('NATIVE_SERVER_CLEANUP',action,r.returncode,flush=True)
            (EVIDENCE/('cleanup'+action+'.log')).write_bytes(r.stdout[-16384:])
            require(r.returncode==0,'native server cleanup failed')
    print('PASS native-only. x64 and new WoW64 NOT TESTED.')


if __name__ == '__main__':
    main(sys.argv[1])
