#!/usr/bin/env python3
"""Generate/check active patchset origin declarations, not semantic fidelity."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from urllib.parse import urlsplit

NAME = re.compile(r'[_A-Za-z0-9][_A-Za-z0-9.+@-]*\Z')
SHA = re.compile(r'[0-9a-f]{40}\Z')
FIELDS = ('Origin-Repo', 'Origin-SHA', 'Origin-Range', 'Origin-Base-SHA')

class Invalid(ValueError):
    pass

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def require(ok, reason):
    if not ok:
        raise Invalid(reason)

def full_sha(value):
    return bool(SHA.fullmatch(value) and value != '0'*40)

def repo_url(value):
    try:
        parts=urlsplit(value)
        return (parts.scheme=='https' and bool(parts.hostname) and
                re.fullmatch(r'[A-Za-z0-9.-]+',parts.netloc) is not None and
                '.' in parts.hostname and not parts.query and not parts.fragment and
                re.fullmatch(r'/(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]+',parts.path) and
                all(part not in ('.','..') for part in parts.path.split('/')[1:]))
    except ValueError:
        return False

def origin_fields(name, raw):
    fields={}
    features=[]
    for line in raw.decode('utf-8').splitlines():
        # Only column-one explicit schema keys are declarations. Catch
        # misspelled/case-variant/indented Origin-* keys rather than silently
        # treating a malformed pin as unknown.
        if re.match(r'^\s*origin-', line, re.I):
            match=re.fullmatch(r'(Origin-[A-Za-z-]+): ([^\r\n]+)',line)
            require(match is not None, f'{name}: malformed Origin-* line')
            key,value=match.groups()
            require(key in FIELDS, f'{name}: unknown origin field {key}')
            require(key not in fields, f'{name}: duplicate {key}')
            require(value==value.strip(),f'{name}: whitespace in {key}')
            fields[key]=value
        if line.startswith('Feature:'):
            features.append(line.removeprefix('Feature:').strip())
    require(features==[name], f'{name}: missing/duplicate/mismatched Feature')
    if not fields:
        return None
    require(set(fields)==set(FIELDS), f'{name}: expected all four Origin-* fields')
    require(repo_url(fields['Origin-Repo']),f'{name}: Origin-Repo must be HTTPS repository URL')
    sha=fields['Origin-SHA']
    require(full_sha(sha),f'{name}: Origin-SHA must be full nonzero lowercase SHA-1')
    require(full_sha(fields['Origin-Base-SHA']),
            f'{name}: Origin-Base-SHA must be full nonzero lowercase SHA-1')
    range_=fields['Origin-Range']
    if range_!='none':
        endpoints=range_.split('..')
        require(len(endpoints)==2 and all(full_sha(s) for s in endpoints)
                and endpoints[0]!=endpoints[1] and endpoints[1]==sha,
                f'{name}: Origin-Range requires distinct full START..Origin-SHA or none')
    return {key:fields[key] for key in FIELDS}

def generate(series, read_definition):
    active=[]
    seen=set()
    for lineno,line in enumerate(series.decode('utf-8').splitlines(),1):
        name=line.split('#',1)[0].strip()
        if not name:
            continue
        require(NAME.fullmatch(name),f'series.conf:{lineno}: malformed patchset name')
        require(name not in seen,f'series.conf:{lineno}: duplicate active {name}')
        seen.add(name)
        raw=read_definition(name)
        pin=origin_fields(name,raw)
        active.append(dict(patchset=name,definition_sha256=digest(raw),
                           origin=pin,status='DECLARED_UNVERIFIED' if pin else 'UNKNOWN'))
    require(active,'series.conf has no active entries')
    declared=sum(entry['origin'] is not None for entry in active)
    payload=dict(schema=1,series_sha256=digest(series),
                 counts=dict(active=len(active),declared_unverified=declared,
                             unknown=len(active)-declared),entries=active)
    return (json.dumps(payload,ensure_ascii=False,indent=2)+'\n').encode('utf-8')

def check(actual, expected):
    require(actual==expected,
            'patches/origins.lock is stale or malformed; run --generate and review the diff')

def no_symlink(path):
    require(path.absolute()==path.resolve(strict=False),f'symlink path forbidden: {path}')

def read_regular(path):
    no_symlink(path)
    require(stat.S_ISREG(path.lstat().st_mode),f'not a regular file: {path}')
    return path.read_bytes()

def write_lock(path, content):
    no_symlink(path)
    if path.exists():
        require(stat.S_ISREG(path.lstat().st_mode),f'not a regular lock: {path}')
    # Create in the same checked directory; replace only after a full write.
    # No write or temporary file is used by check mode.
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.origins-',
                                         delete=False) as out:
            temporary=Path(out.name)
            out.write(content)
            os.fchmod(out.fileno(),0o644)
        no_symlink(path)
        os.replace(temporary,path)
        temporary=None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    group=ap.add_mutually_exclusive_group(required=True)
    group.add_argument('--generate',action='store_true',help='atomically regenerate the lock')
    group.add_argument('--check',action='store_true',help='read-only exact lock check')
    ap.add_argument('--root',type=Path,default=Path(__file__).resolve().parent.parent)
    args=ap.parse_args(argv)
    try:
        root=args.root.absolute()
        no_symlink(root)
        patches=root/'patches'
        no_symlink(patches)
        require(patches.is_dir(),'missing patches directory')
        content=generate(read_regular(patches/'series.conf'),
                         lambda name:read_regular(patches/name/'definition'))
        lock=patches/'origins.lock'
        if args.generate:
            write_lock(lock,content)
        else:
            check(read_regular(lock),content)
        counts=json.loads(content)['counts']
        print('origin-lock: '+json.dumps(counts,sort_keys=True)+
              ' (declarations only; no source or fidelity authentication)')
        return 0
    except (OSError,UnicodeError,Invalid) as exc:
        print(f'origin-lock: {exc}',file=sys.stderr)
        return 1

if __name__=='__main__':
    sys.exit(main())
