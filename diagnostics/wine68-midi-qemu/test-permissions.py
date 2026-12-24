"""Local synthetic archive mode witness, not a Wine runtime or user access test."""
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import tarfile
import tempfile

with tempfile.TemporaryDirectory(prefix='midi-permission-unit-') as temporary:
    root = Path(temporary)
    src = root/'src'
    (src/'bin').mkdir(parents=True)
    (src/'lib/wine').mkdir(parents=True)
    exe = src/'bin/wine'
    exe.write_bytes(b'#!/bin/sh\nexit 0\n')
    exe.chmod(0o755)
    lib = src/'lib/wine/library.so'
    lib.write_bytes(b'non-executable test fixture')
    lib.chmod(0o644)
    source_hashes = {str(p.relative_to(src)): hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in (exe,lib)}
    (src/'bin/link').symlink_to('../lib/wine/library.so')
    archive = root/'fixture.tar'
    with tarfile.open(archive, 'w') as t:
        t.add(src,arcname='.')
    old = os.umask(0o077)
    try:
        dest = root/'install68'
        dest.mkdir()
        with tarfile.open(archive) as t:
            t.extractall(dest,filter='data')
    finally:
        os.umask(old)
    copied = root/'guest-install68'
    subprocess.run(['cp','-a',str(dest),str(copied)],check=True)
    mode = lambda p: stat.S_IMODE(p.stat().st_mode)
    assert all(mode(copied/n)==0o700 for n in ('.','bin','lib','lib/wine'))
    print('ARCHIVE_PRIVATE_ANCESTORS_REPRODUCED')
    # Ownership cannot be changed to root by this local unprivileged runner.
    # Exercise identical mode transforms and verify exact group bits + actual
    # current non-root UID read/execute and write denial.
    try:
        for kind, perm in [('d','0550'),('f','u=rX,g=rX,o=')]:
            subprocess.run(['find','-P',str(copied),'-xdev','-type',kind,
                            '-exec','chmod',perm,'{}','+'],check=True)
        assert all(mode(copied/n)==0o550 for n in ('.','bin','lib','lib/wine','bin/wine'))
        assert mode(copied/'lib/wine/library.so')==0o440
        assert (copied/'bin/link').is_symlink()
        assert os.readlink(copied/'bin/link')=='../lib/wine/library.so'
        for p in (copied, copied/'bin',copied/'lib',copied/'lib/wine',
                  copied/'bin/wine',copied/'lib/wine/library.so'):
            assert os.access(p,os.R_OK) and not os.access(p,os.W_OK)
        assert os.access(copied/'bin/wine',os.X_OK)
        assert not os.access(copied/'lib/wine/library.so',os.X_OK)
        assert source_hashes=={n:hashlib.sha256((copied/n).read_bytes()).hexdigest()
                              for n in source_hashes}
        print('SYNTHETIC_MODE_ACCESS_HASH_PASS')
    finally:
        # Restore only local temporary fixture permissions for cleanup.
        subprocess.run(['find','-P',str(copied),'-xdev','-type','d',
                        '-exec','chmod','u+w','{}','+'],check=True)
