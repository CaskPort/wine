"""Produce unverified native diagnostics only. No downloads, extraction or execution."""
from collections import Counter
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tarfile


def sha(file):
    with file.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def require(condition, name):
    if not condition:
        raise ValueError(f'invalid diagnostic input: {name}')


def package(base, patch):
    root = Path(__file__).resolve().parents[2]
    head = subprocess.check_output(['git', '-C', root, 'rev-parse', 'HEAD'], text=True).strip()
    scripts = ['.github/workflows/teb57.yml', 'scripts/ci/teb57-pack.py',
               'scripts/ci/teb57.py', 'scripts/ci/teb57.c', 'scripts/ci/teb57.sh']
    subprocess.run(['git', '-C', root, 'diff', '--exit-code', '--quiet', 'HEAD', '--',
                    *scripts, patch], check=True)
    stage = Path('stage')
    require(not stage.is_symlink() and stage.is_dir(), stage)
    probe = Path('probe.exe')
    tests = Path('candidate/dlls/ntdll/tests')
    suite = tests / 'i386-windows/ntdll_test.exe'
    thread = tests / 'thread.c'
    for file in [probe, suite, thread]:
        require(file.resolve(strict=True) == file.absolute() and file.is_file() and
                file.stat().st_size > 0 and file.stat().st_nlink == 1, file)
    library, = stage.glob('usr/lib*/wine/i386-unix/ntdll.so')
    for file in [stage / 'usr/bin/wine', stage / 'usr/bin/wineserver', library]:
        require(file.resolve(strict=True).is_relative_to(stage.absolute()) and
                file.is_file() and file.stat().st_size > 0, file)
    require(not list(stage.rglob('x86_64-unix')), 'wrong architecture')
    lines = [i for i, line in enumerate(thread.read_text().splitlines(), 1)
             if 'Multiple threads have TEB' in line and 'ok(' in line]
    require(len(lines) == 3, thread)
    manifest = {'status': 'pre-smoke only', 'base': base, 'head': head,
                'run': os.environ['GITHUB_RUN_ID'], 'runner': 'ubuntu-24.04 x64 with i386',
                'patch_sha256': sha(patch), 'thread_source_sha256': sha(thread),
                'thread_assertions': lines, 'source_sha256': {p: sha(root / p) for p in scripts},
                'entries': {}}
    members = sorted(stage.rglob('*'))
    links = Counter()
    for path in members:
        st = path.lstat()
        if stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
            links[st.st_dev, st.st_ino, st.st_nlink] += 1
    require(all(count == key[2] for key, count in links.items()), 'external hard link')
    with tarfile.open('teb57.tar.gz', 'x:gz', compresslevel=1, dereference=False) as tar:
        for path in [stage, *members, probe, suite]:
            name = str(path)
            info = tar.gettarinfo(str(path), arcname=name)
            require(info and not (info.mode & 0o6000), name)
            if info.islnk():
                # Expand stage-internal hard links to independent, verified bytes.
                st = path.lstat()
                require(stat.S_ISREG(st.st_mode), name)
                info.type, info.size, info.linkname = tarfile.REGTYPE, st.st_size, ''
            info.mode &= 0o7777
            info.uid = info.gid = info.mtime = 0
            info.uname = info.gname = ''
            entry = manifest['entries'][name] = {'mode': info.mode}
            if info.isreg():
                with path.open('rb') as f:
                    tar.addfile(info, f)
                entry['sha256'] = sha(path)
            elif info.issym():
                require(not os.path.isabs(info.linkname) and
                        path.resolve(strict=True).is_relative_to(stage.absolute()), name)
                entry['symlink'] = info.linkname
                tar.addfile(info)
            else:
                require(info.isdir(), name)
                tar.addfile(info)
        data = json.dumps(manifest, sort_keys=True).encode()
        info = tarfile.TarInfo('manifest.json')
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    # Read back actual archive bytes before allowing upload.
    verify(Path('teb57.tar.gz'), manifest)


def verify(archive, manifest):
    with tarfile.open(archive, 'r|gz') as tar:
        expected = iter([*manifest['entries'], 'manifest.json'])
        for item in tar:
            name = item.name
            require(next(expected, None) == name, name)
            if name == 'manifest.json':
                require(item.isreg() and json.load(tar.extractfile(item)) == manifest, name)
                continue
            entry = manifest['entries'][name]
            require(item.mode == entry['mode'], name)
            if 'sha256' in entry:
                require(item.isreg() and hashlib.file_digest(tar.extractfile(item), 'sha256').hexdigest()
                        == entry['sha256'], name)
            elif 'symlink' in entry:
                require(item.issym() and item.linkname == entry['symlink'], name)
            else:
                require(item.isdir(), name)
        require(next(expected, None) is None, 'incomplete archive')


if __name__ == '__main__':
    package(sys.argv[1], Path(sys.argv[2]))
