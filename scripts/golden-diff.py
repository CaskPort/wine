#!/usr/bin/env python3
"""Conservative four-snapshot textual comparator for a declared region.

This is a comparison contract, not the GE/candidate patch application engine.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import sys

SHA1=re.compile(r'[0-9a-f]{40}\Z')
SHA256=re.compile(r'[0-9a-f]{64}\Z')
SNAPSHOTS=('origin_before','origin_after','candidate_before','candidate_after')
MARKERS=re.compile(rb'^(?:<{7}|>{7}|\|{7}|={7})(?: |$)',re.M)

class Invalid(ValueError):
    pass

def req(ok, reason):
    if not ok:
        raise Invalid(reason)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def strict_object(raw):
    def unique(pairs):
        obj={}
        for k,v in pairs:
            req(k not in obj,'duplicate JSON key '+k)
            obj[k]=v
        return obj
    return json.loads(raw,object_pairs_hook=unique)

def read_file(root,ts):
    req(isinstance(ts,dict) and set(ts)=={'path','sha256'},'invalid source receipt')
    req(isinstance(ts['path'],str) and ts['path'] and immutable(ts['sha256'],SHA256),
        'invalid receipt path or digest')
    rel=Path(ts['path'])
    req(not rel.is_absolute() and '..' not in rel.parts,'path escapes receipt directory')
    path=root/rel
    req(path.is_file() and not path.is_symlink() and path.resolve()==path.absolute(),
        'missing or symlinked receipt file')
    req(path.stat().st_size<=32*1024*1024,'receipt file too large')
    raw=path.read_bytes()
    req(len(raw)<=32*1024*1024 and sha(raw)==ts['sha256'],'receipt byte mismatch')
    return raw

def immutable(value, pattern):
    return isinstance(value,str) and bool(pattern.fullmatch(value)) and set(value)!={'0'}

def prefix_check(raw):
    """Receipt format: one SHA256 + relative patch path per line, in applied order."""
    rows=[]
    for line in raw.decode('utf-8').splitlines():
        m=re.fullmatch(r'([0-9a-f]{64})  ([^\r\n]+\.patch)',line)
        req(m is not None,'malformed ordered prefix receipt')
        digest,path=m.groups()
        p=Path(path)
        req(not p.is_absolute() and '..' not in p.parts and immutable(digest,SHA256),
            'unsafe or invalid prefix record')
        rows.append((digest,path))
    req(len(rows)==len({path for _,path in rows}),'duplicate prefix patch path')
    return rows

def verify_side(root,side,kind):
    """Checks immutable identifiers and receipt consistency, not their remote authenticity."""
    req(isinstance(side,dict),'missing application side')
    method=side.get('method')
    req(isinstance(side.get('repository'),str) and re.fullmatch(
        r'https://[A-Za-z0-9.-]+/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',side['repository']),
        'missing repository identity')
    req(immutable(side.get('base'),SHA1) and immutable(side.get('ref'),SHA1),
        'missing immutable base/ref')
    if method=='git-parent' and kind=='origin':
        req(side['base']!=side['ref'],'origin commit equals parent')
        req(set(side)=={'repository','base','ref','method','target'},'unexpected git-parent fields')
        req(immutable(side.get('target'),SHA1) and side['target']==side['ref'],
            'origin target differs from commit')
        return None
    expected='pp-check-fuzz' if kind=='origin' else 'strict-apply'
    req(method==expected,'unexpected application method')
    req(set(side)=={'repository','base','ref','method','target','target_sha256','prefix','prefix_count','order'},
        'missing or extra application receipt fields')
    req(isinstance(side['target'],str) and side['target'].endswith('.patch') and
        not Path(side['target']).is_absolute() and '..' not in Path(side['target']).parts and
        immutable(side['target_sha256'],SHA256),'missing immutable patch receipt')
    rows=prefix_check(read_file(root,side['prefix']))
    order=prefix_check(read_file(root,side['order']))
    req(type(side['prefix_count']) is int and side['prefix_count']==len(rows) and
        len(order)>len(rows) and rows==order[:len(rows)] and
        order[len(rows)]==(side['target_sha256'],side['target']),
        'prefix count, resolved order or target boundary mismatch')
    return len(rows)

def region(raw,start,end):
    """Exact, inclusive line anchors; ambiguous/conditional region is unpairable."""
    req(isinstance(start,str) and isinstance(end,str) and start!=end and '\n' not in start+end,
        'invalid region anchors')
    lines=raw.splitlines(keepends=True)
    starts=[i for i,x in enumerate(lines) if x.rstrip(b'\r\n')==start.encode()]
    ends=[i for i,x in enumerate(lines) if x.rstrip(b'\r\n')==end.encode()]
    req(len(starts)==len(ends)==1 and starts[0]<ends[0],
        'region missing, moved or ambiguous')
    result=b''.join(lines[starts[0]:ends[0]+1])
    req(result.endswith(b'\n') and b'\0' not in result and
        not re.search(rb'^\s*#\s*(?:if|ifdef|ifndef|elif|else|endif)\b',result,re.M) and
        not MARKERS.search(result),'conditional, binary, or conflicted region')
    return result

def compare_regions(ob,oa,cb,ca):
    """Three-way transport of a textual origin effect onto the candidate prefix."""
    for value in (ob,oa,cb,ca):
        req(value and value.endswith(b'\n') and not MARKERS.search(value),
            'empty/incomplete/conflicted input region')
    req(ob!=oa, 'origin effect absent from declared region')
    # No whitespace/comment stripping: keep exact bytes and state conservative
    # textual results rather than alleging semantic equivalence.
    with tempfile.TemporaryDirectory(prefix='wine-golden-region-') as d:
        root=Path(d)
        for filename,content in (('current',cb),('base',ob),('other',oa)):
            (root/filename).write_bytes(content)
        result=subprocess.run(['git','merge-file','--diff3','-p',
                               '-L','CANDIDATE_BEFORE','-L','ORIGIN_BEFORE',
                               '-L','ORIGIN_AFTER',str(root/'current'),
                               str(root/'base'),str(root/'other')],
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
    if result.returncode!=0:
        req(1<=result.returncode<=127 and b'<<<<<<< CANDIDATE_BEFORE\n' in result.stdout and
            b'>>>>>>> ORIGIN_AFTER\n' in result.stdout,'merge tool failed without conflict evidence')
        return dict(classification='conflicted',reason='overlapping source effect and prefix drift')
    expected=result.stdout
    if expected!=ca:
        classification='diverged'
    elif ob!=cb:
        classification='drift-only'
    else:
        classification='clean'
    return dict(classification=classification,
                origin_effect=ob!=oa,candidate_effect=cb!=ca,
                expected_sha256=sha(expected),actual_sha256=sha(ca))

def evaluate(root,manifest):
    result=dict(comparator='region-merge-v1',scope='textual-region-only',
                authentication='supplied-receipts-only')
    try:
        req(isinstance(manifest,dict) and type(manifest.get('version')) is int and manifest['version']==1,'unknown manifest version')
        req(set(manifest)=={'version','origin','candidate','region','snapshots'},
            'missing/extra comparison input')
        result['origin_prefix_count']=verify_side(root,manifest['origin'],'origin')
        result['candidate_prefix_count']=verify_side(root,manifest['candidate'],'candidate')
        s=manifest['snapshots']
        req(isinstance(s,dict) and set(s)==set(SNAPSHOTS),'missing before/after snapshots')
        target=manifest['region']
        req(isinstance(target,dict) and set(target)=={'path','start','end'},'invalid region contract')
        req(isinstance(target['path'],str) and target['path'] and not Path(target['path']).is_absolute()
            and '..' not in Path(target['path']).parts,'invalid source path')
        values={key:read_file(root,s[key]) for key in SNAPSHOTS}
        result['snapshot_sha256']={key:sha(value) for key,value in values.items()}
        pieces=[region(values[key],target['start'],target['end']) for key in SNAPSHOTS]
        result['region_sha256']={key:sha(piece) for key,piece in zip(SNAPSHOTS,pieces)}
        result.update(compare_regions(*pieces))
    except (Invalid,OSError,UnicodeError,subprocess.SubprocessError) as exc:
        result.update(classification='unpairable',reason=str(exc))
    return result

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    args=parser.parse_args(argv)
    try:
        path=args.manifest.absolute()
        req(path.resolve()==path and path.is_file(),'missing/symlinked manifest')
        raw=path.read_bytes()
        req(len(raw)<=1024*1024,'manifest too large')
        result=evaluate(path.parent,strict_object(raw))
    except (Invalid,OSError,UnicodeError,ValueError) as exc:
        result=dict(classification='unpairable',reason=str(exc))
    print(json.dumps(result,sort_keys=True,indent=2))
    return 0 if result['classification'] in ('clean','drift-only') else 1

if __name__=='__main__':
    sys.exit(main())
