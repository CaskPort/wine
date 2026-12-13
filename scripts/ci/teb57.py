"""Hosted-only native i386 proof, not a WoW64 smoke test."""
import os
from pathlib import Path
import re
import subprocess as sp
import sys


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
        with sp.Popen([wine, work / 'probe.exe'], env=env, stdin=sp.PIPE,
                      stdout=sp.PIPE, text=True) as child:
            try:
                require(child.stdout.readline().strip() == 'READY', 'native startup failed')
                verify_maps(child.pid, stage, library)
                child.communicate('Y\n', timeout=20)
                require(child.returncode == 0, 'probe exit failed')
            finally:
                if child.poll() is None:
                    child.kill()
        result = sp.run([wine, test, 'thread'], env=env, text=True, stdout=sp.PIPE,
                        stderr=sp.STDOUT, timeout=120)
        print(result.stdout)
        result.check_returncode()
        check_thread(Path('candidate/dlls/ntdll/tests/thread.c').read_text(), result.stdout)
        sp.run([server, '-w'], env=env, check=True, timeout=30)
        require('#arch=win32' in (prefix / 'system.reg').read_text().splitlines(),
                "wrong prefix")
    finally:
        sp.run([server, '-k'], env=env, timeout=10)
    print('PASS native-only. x64 and new WoW64 NOT TESTED.')


if __name__ == '__main__':
    main(sys.argv[1])
