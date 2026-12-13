"""Unpack only the exact three files in our archived Wine CI inputs."""
import hashlib
from pathlib import Path
import re
import sys
import zipfile

def require(ok, text):
    if not ok:
        raise ValueError(text)

def stage(zip_path, destination, expected_sha, source, workflow_run):
    with zip_path.open('rb') as f:
        require(hashlib.file_digest(f, 'sha256').hexdigest() == expected_sha, 'Artifact digest mismatch')
    expected = {'BUILD-INFO.txt', 'SHA256SUMS', 'wine-wow64.tar.zst'}
    with zipfile.ZipFile(zip_path) as package:
        require(len(package.namelist()) == 3 and set(package.namelist()) == expected, 'Unrecognized package layout')
        require(all(0 < package.getinfo(s).file_size <= (1 << 30) for s in expected), 'Unexpected package member size')
        require(all(package.getinfo(s).file_size <= 4096 for s in expected if s.endswith('.txt') or s == 'SHA256SUMS'), 'Oversized provenance')
        records = package.read('BUILD-INFO.txt').decode().splitlines()
        require(records.count(f'source_sha={source}') == 1, 'Source mismatch')
        require(records.count(f'run_id={workflow_run}') == 1, 'Originating run mismatch')
        claim = re.fullmatch(r'([0-9a-f]{64})  wine-wow64\.tar\.zst\n', package.read('SHA256SUMS').decode())
        require(claim is not None, 'Invalid archive checksum entry')
        destination.mkdir(mode=0o700)
        digest = hashlib.sha256()
        with package.open('wine-wow64.tar.zst') as origin, (destination / 'wine-wow64.tar.zst').open('xb') as out:
            for chunk in iter(lambda: origin.read(1024 * 1024), b''):
                digest.update(chunk)
                out.write(chunk)
        require(digest.hexdigest() == claim[1], 'Inner checksum mismatch')
        (destination / 'BUILD-INFO.txt').write_text('\n'.join(records) + '\n')
        (destination / 'SHA256SUMS').write_text(claim[0])
        print(f'verified {workflow_run} {source} {claim[1]}')

if __name__ == '__main__':
    stage(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:])
