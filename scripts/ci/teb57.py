"""Hosted-only native i386 proof, not a WoW64 smoke test."""
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import signal
import tempfile
import time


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
                require(size <= 4194304, 'unexpectedly large output')
                result = os.pread(output.fileno(), size, 0).decode(errors='replace')
            except BaseException:
                print(f"FAIL {label} pid={child.pid} rc={child.poll()}", flush=True)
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


def main(test):
    work = Path.cwd()
    stage = work / 'stage/usr'
    wine = stage / 'bin/wine'
    server = stage / 'bin/wineserver'
    prefix = work / 'fresh'
    require(not prefix.exists() and not list(stage.rglob('x86_64-unix')), "not isolated")
    library, = stage.glob('lib*/wine/i386-unix/ntdll.so')
    env = {k: v for k, v in os.environ.items() if k in
           ('DISPLAY', 'XAUTHORITY', 'HOME', 'PATH', 'LC_ALL')}
    env.update(WINEARCH='win32', WINEPREFIX=str(prefix), WINELOADER=str(wine),
               WINESERVER=str(server), WINEDEBUG='-all', WINETEST_REPORT_SUCCESS='1', WINETEST_REPORT_FLAKY='1')
    try:
        run_stage('fresh wineboot', [wine, 'wineboot.exe', '-i'], env, 80)
        run_stage('native probe', [wine, work / 'probe.exe'], env, 35,
                  lambda pid: verify_maps(pid, stage, library))
        result = run_stage('ntdll thread', [wine, test, 'thread'], env, 120)
        print(result[-4096:], flush=True)
        check_thread(Path('candidate/dlls/ntdll/tests/thread.c').read_text(), result)
        run_stage('server wait', [server, '-w'], env, 30)
        require('#arch=win32' in (prefix / 'system.reg').read_text().splitlines(),
                "wrong prefix")
    finally:
        sp.run([server, '-k'], env=env, timeout=10)
    print('PASS native-only. x64 and new WoW64 NOT TESTED.')


if __name__ == '__main__':
    main(sys.argv[1])
