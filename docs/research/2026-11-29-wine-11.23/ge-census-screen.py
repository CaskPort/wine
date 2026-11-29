"""Read-only whole-stack candidate matching against a pinned GE source zip."""
import csv
import hashlib
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

if len(sys.argv) != 4:
    raise SystemExit("usage: ge-census-screen.py CASKPORT_SOURCE_ZIP GE_SOURCE_ZIP OUTPUT_TSV")
candidate, ge = map(ZipFile, sys.argv[1:3])
croot, groot = (z.namelist()[0].split('/')[0] for z in (candidate, ge))
assert croot.endswith('93257c3235124f797abb16200b183ab642aea29b')
assert groot.endswith('50e528a245e02a3d32b5635b06b4558f2be4729d')
series = candidate.read(croot + '/patches/series.conf').decode('utf-8').splitlines()
groups = [line.split('#', 1)[0].strip() for line in series]
inventory = {g: [] for g in groups if g}
for name in candidate.namelist():
    parts = PurePosixPath(name).parts
    if len(parts) == 4 and parts[1] == 'patches' and parts[2] in inventory and name.endswith('.patch'):
        inventory[parts[2]].append('/'.join(parts[1:]))
for paths in inventory.values():
    paths.sort()
assert len(inventory) == 106 and sum(map(len, inventory.values())) == 650
sha_line = re.compile(rb'^(?:From|commit) ([0-9a-f]{40})(?:[ \t]|$)', re.M)
hunk_header = re.compile(rb'^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@')
def source_id(blob):
    m = sha_line.search(blob[:7000])
    return m[1].decode() if m and m[1] != b'0'*40 else ''
def edits(blob):
    out = defaultdict(list)
    file = b''
    old = new = 0
    for line in blob.splitlines():
        m = hunk_header.match(line)
        if m:
            if old or new or not file: return None
            old, new = [int(x) if x is not None else 1 for x in m.groups()]
        elif old or new:
            if not line or line.startswith(b' '):
                old-=1; new-=1
            elif line.startswith(b'-'):
                old-=1; out[file].append((b'-',line[1:].strip()))
            elif line.startswith(b'+'):
                new-=1; out[file].append((b'+',line[1:].strip()))
            elif not line.startswith(b'\\ No newline'):
                return None
            if old < 0 or new < 0: return None
        elif line.startswith(b'+++ '):
            file=line[4:].split(b'\t',1)[0]
            if file.startswith(b'b/'): file=file[2:]
            if file==b'/dev/null': file=deleted
        elif line.startswith(b'--- '):
            deleted=line[4:].split(b'\t',1)[0]
            if deleted.startswith(b'a/'): deleted=deleted[2:]
    return out if out and not old and not new else None
assert edits(b'From a\nReviewed-by: x\n') is None
assert edits(b'--- a/a\n+++ b/a\n@@ -1 +1 @@\n-x\n+y\n-- \n2.40\n') == {b'a':[(b'-',b'x'),(b'+',b'y')]}
assert edits(b'--- a/a\n+++ b/a\n@@ -1,2 +1 @@\n-x\n+y\n') is None

origins={}
by_source=defaultdict(list)
by_name=defaultdict(list)
for full in ge.namelist():
    if full.startswith(groot+'/patches/') and full.endswith('.patch'):
        short=full.removeprefix(groot+'/')
        if '/disabled/' in short: continue
        b=ge.read(full)
        origins[short]=(b,source_id(b))
        by_name[PurePosixPath(short).name].append(short)
        if origins[short][1]: by_source[origins[short][1]].append(short)
families={
    'ge-wine-wayland':'patches/wine-hotfixes/wine-wayland/',
    'ge-wineland-child-rendering':'patches/wine-hotfixes/wineland-child-rendering/',
    'ge-ds5-haptic':'patches/proton-ds5-haptic/',
    'ge-video-rework':'patches/ge-video-rework/',
    'ge-em-fixups':'patches/wine-hotfixes/em-fixups/',
    'ge-qcap-dshow':'patches/wine-hotfixes/qcap-dshow-fixes/',
    'ge-winepipewire':'patches/wine-hotfixes/winepipewire/',
    'ge-staging-winex11-fixed-scancodes':'patches/wine-hotfixes/wine-staging/winex11-Fixed-scancodes/',
}
def expected(g):
    if g.startswith('ge-pending-'): return 'patches/wine-hotfixes/pending/'
    if g.startswith('ge-game-'): return 'patches/game-patches/'
    if g.startswith('ge-llvm-libc-'): return 'patches/wine-hotfixes/llvm-libc/'
    return families.get(g,'')
def match(g,path,blob):
    name=PurePosixPath(path).name
    family=expected(g)
    oid=source_id(blob)
    named=by_name[name]
    ids=by_source[oid] if oid else []
    both=sorted(set(named)&set(ids))
    if len(both)==1: return both[0],'same-name+nonzero-ID'
    if len(ids)==1: return ids[0],'unique-nonzero-ID'
    if family:
        ff=[x for x in named if x.startswith(family)]
        if len(ff)==1: return ff[0],'family+same-name'
    if len(named)==1: return named[0],'same-name'
    if ids or named: return '','ambiguous'
    # Only the project definition may attest to a renamed file. Do not fuzzy-match.
    d=candidate.read(f'{croot}/patches/{g}/definition').decode('utf-8','replace')
    files=re.findall(r'\b([A-Za-z0-9_.-]+\.patch)\b',d)
    paths=sorted({p for n in files for p in by_name[n] if not family or p.startswith(family)})
    if len(inventory[g])==1 and len(paths)==1: return paths[0],'definition+name'
    return '','no-match'
totals=Counter()
group=defaultdict(Counter)
with Path(sys.argv[3]).open('w', encoding='utf-8', newline='') as f:
    writer=csv.writer(f,delimiter='\t',lineterminator='\n')
    writer.writerow(['candidate_group','candidate_path','source_path_at_50e528a','match_confidence','source_blob_sha','source_id','raw_edit_screen'])
    for g,paths in inventory.items():
        if not g.startswith('ge-'): continue
        for p in paths:
            b=candidate.read(croot+'/'+p)
            origin,how=match(g,p,b)
            digest=''
            if not origin: status=how
            else:
                a,oid=origins[origin]
                digest=hashlib.sha1(f'blob {len(a)}\0'.encode()+a).hexdigest()
                if a==b: status='byte-identical'
                else:
                    u,v=edits(a),edits(b)
                    status='unparseable' if not u or not v else 'edit-lines-equal' if u==v else 'edit-lines-differ'
            writer.writerow([g,p,origin,how,digest,source_id(b),status])
            totals[(how,status)]+=1
            group[g][status]+=1
print('Total',sum(totals.values()))
for (how,result),n in totals.most_common(): print(how,result,n)
for g,vals in sorted(group.items(),key=lambda x:-sum(x[1].values()))[:6]: print(g, dict(vals))
