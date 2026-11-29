from collections import Counter, defaultdict
from zipfile import ZipFile
import csv,hashlib,json,re,sys
hunk_header = re.compile(rb'^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@')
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


def paths(filename):
    z=ZipFile(filename); pref=z.namelist()[0].split('/')[0]+'/'
    return {n.removeprefix(pref):z.read(n) for n in z.namelist() if n.startswith(pref+'patches/') and n.endswith('.patch')}
if len(sys.argv) != 7:
    raise SystemExit(
        "usage: ge-historical-census.py CASK_IMPORT_ZIP CASK_CURRENT_ZIP "
        "GE_HISTORICAL_ZIP GE_CURRENT_ZIP GE_CURRENT_SCREEN_TSV OUTPUT_TSV")
c0,c1,g0,g1=map(paths,sys.argv[1:5])
hits=defaultdict(list)
for p,b in g0.items(): hits[hashlib.sha256(b).digest()].append(p)
with open(sys.argv[5], encoding='utf-8') as source_screen:
    sc=list(csv.DictReader(source_screen,delimiter='\t'))
stats=Counter(); edits_by_group=Counter(); current_diff=Counter()
with open(sys.argv[6], 'w', encoding='utf-8', newline='') as out:
 w=csv.writer(out,delimiter='\t')
 w.writerow(['candidate','exact_source_at_107d34e','origin_sha256','attribution','latest_screen','historical_screen'])
 for s in sc:
    p=s['candidate_path']
    if p not in c0:
        stats['no-identical-path-at-initial-import']+=1
        continue
    h=hashlib.sha256(c0[p]); possible=hits[h.digest()]
    if len(possible)!=1:
        stats['no-exact-origin-match' if not possible else 'ambiguous-identical-origin']+=1
        continue
    o,=possible
    pchanged=c1[p]!=c0[p]
    gchanged=o in g1 and g1[o]!=g0[o]
    if o not in g1:
        state='port-changed-upstream-path-gone' if pchanged else 'unchanged-port-upstream-path-gone'
    elif pchanged and gchanged:
        state='both-changed'
    elif pchanged:
        state='only-port-bytes-changed'
    elif gchanged:
        state='only-GE-bytes-changed'
    else:
        state='neither-changed'
    stats[state]+=1
    a,b=edits(c1[p]),edits(g0[o])
    e='byte-identical' if not pchanged else 'unparseable' if not a or not b else 'edit-lines-equal' if a==b else 'edit-lines-differ'
    edits_by_group[(s['candidate_group'],e)]+=1
    if s['raw_edit_screen']=='edit-lines-differ': current_diff[(state,e)]+=1
    w.writerow([p,o,h.hexdigest(),state,s['raw_edit_screen'],e])
print(json.dumps(stats,indent=2,sort_keys=True))

print('edit changes:', dict(Counter({e:sum(x for (g,w),x in edits_by_group.items() if e==w) for e in {e for g,e in edits_by_group}})))
print('Current edit diff origins:',dict(current_diff))
for (g,e),n in sorted(edits_by_group.items(),key=lambda t:-t[1]):
 if e=='edit-lines-differ': print(g,n)
