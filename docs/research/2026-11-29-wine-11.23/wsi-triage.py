#!/usr/bin/env python3
"""Read-only lexical triage, not an equivalence test or a patch generator."""
import collections, csv, hashlib, json, pathlib, re
import argparse
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("workspace", nargs="?", default=".", type=pathlib.Path)
root = parser.parse_args().workspace.resolve()
audit = root / 'wine-11.23-kernel-context-audit'
old = audit / 'graphics-hunks.tsv'
patch = audit / 'patches/valve-graphics-wsi/0001-valve-graphics-wsi.patch'
sources = [root / 'wine-clean-baseline-11.23', root / 'wine-11.23-check', audit / 'graphics-shadow']
entries = list(csv.reader(old.open(), delimiter='\t'))
def match(hay, needle):
    if not needle:
        return None
    return sum(hay[i:i+len(needle)] == needle for i, line in enumerate(hay) if line == needle[0])
rows = []
i = 0
for section in re.split(r'(?=^diff --git )', patch.read_text(errors='surrogateescape'), flags=re.M):
    if not section.startswith('diff --git '):
        continue
    for chunk in re.split(r'(?=^@@ )', section, flags=re.M)[1:]:
        head, *lines = chunk.splitlines()
        state, path, expected = entries[i]
        i += 1
        assert expected == head and section.splitlines()[0].split()[2] == 'a/' + path
        if state not in {'unresolved', 'ambiguous'}:
            continue
        files = [(d / path).read_text(errors='surrogateescape').splitlines() if (d/path).is_file() else [] for d in sources]
        blocs = [b for b in re.split(r'(?m)^ [^\n]*\n?', '\n'.join(lines)) if b.strip()]
        blocks = []
        for block in blocs:
            ls = block.splitlines()
            before = [l[1:] for l in ls if l.startswith('-')]
            after = [l[1:] for l in ls if l.startswith('+')]
            if not before and not after:
                continue
            matches = [[match(f, before), match(f, after)] for f in files]
            blocks.append(matches)
        cs = [b[-1] for b in blocks]
        # Only replacement blocks can be classified directionally; repeats are deliberately untrusted.
        if cs and all(b == [1, 0] for b in cs):
            triage = 'unique-before-replacement'
        elif cs and all(b == [0, 1] for b in cs):
            triage = 'unique-after-replacement'
        else:
            triage = 'manual'
        rows.append(dict(index=i, path=path, header=head, prior=state, triage=triage, exact_block_counts=blocks))
assert i == len(entries)
print(json.dumps(dict(patch_sha256=hashlib.sha256(patch.read_bytes()).hexdigest(),
    base_order=['WineHQ 11.23', 'fork merge pre-WSI', 'cumulative pre-WSI'], hunk_count=i,
    counts=collections.Counter(x['triage'] for x in rows), pending=rows), indent=2))
