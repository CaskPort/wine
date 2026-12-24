#!/bin/bash
# Diagnostic branch only: exact same-run archived package, never the staged tree.
set -euo pipefail
[[ $# == 4 ]]
original=$(realpath "$1")
downloaded=$(realpath "$2")
boot=$(realpath "$3")
probes=$(realpath "$4")
[[ "$RUNNER_ENVIRONMENT" == github-hosted && "$GITHUB_REPOSITORY" == CaskPort/wine &&
   "$GITHUB_REPOSITORY_ID" == 1389904798 && "$GITHUB_EVENT_NAME" == push &&
   "$GITHUB_REF" == refs/heads/dot/diag-wine68-seek-index && "$GITHUB_RUN_ATTEMPT" == 1 &&
   "$(git rev-parse HEAD)" == "$GITHUB_SHA" &&
   "$(git rev-parse HEAD^)" == 6718b7d3211c8323872fa8f286e3612cbddebe68 &&
   "$(git -C "$probes" rev-parse HEAD)" == fce4e6f5e68d8120f09306c8d9b48773e481efc0 ]]
[[ -z "$(git -C "$probes" status --porcelain)" ]]
probe_dir="$probes/diagnostics/wine68-format-batch"
work=$(mktemp -d "$RUNNER_TEMP/seek-index-replay.XXXXXX")
evidence="$RUNNER_TEMP/seek-index-product-evidence"
mkdir -m 700 "$evidence"
trap 'rm -rf -- "$work"' EXIT
printf 'INCOMPLETE: same-run archive not yet verified\n' > "$evidence/summary.md"
export PATCH_TREE_SHA SERIES_SHA256
PATCH_TREE_SHA=$(git rev-parse HEAD:patches)
SERIES_SHA256=$(sha256sum patches/series.conf | cut -d ' ' -f 1)
python3 - "$original" "$downloaded" "$boot" "$evidence" <<'PY_SEAL'
import hashlib,json,os,re,sys
from pathlib import Path
a,b,boot,out=map(Path,sys.argv[1:])
expected={"BUILD-INFO.txt","SHA256SUMS","wine-wow64.tar.zst"}
for p in (a,b):
    assert {x.name for x in p.iterdir()}==expected
    assert all(x.is_file() and not x.is_symlink() for x in p.iterdir())
    assert 0<(p/"wine-wow64.tar.zst").stat().st_size<=600_000_000
sums=(b/"SHA256SUMS").read_bytes()
assert re.fullmatch(rb"[0-9a-f]{64}  wine-wow64\.tar\.zst\n",sums)
assert sums==(a/"SHA256SUMS").read_bytes()==(boot/"tested-SHA256SUMS").read_bytes()
info=(b/"BUILD-INFO.txt").read_text()
assert info==(a/"BUILD-INFO.txt").read_text()
for key,value in {"source_sha":os.environ["GITHUB_SHA"],
                  "source_ref":os.environ["GITHUB_REF"],"repository":os.environ["GITHUB_REPOSITORY"],
                  "workflow":os.environ["GITHUB_WORKFLOW_REF"],"run_id":os.environ["GITHUB_RUN_ID"],
                  "run_attempt":os.environ["GITHUB_RUN_ATTEMPT"],"patch_tree_sha":os.environ["PATCH_TREE_SHA"],
                  "series_sha256":os.environ["SERIES_SHA256"],"runtime_gate":"not_run"}.items():
    assert [l for l in info.splitlines() if l.startswith(key+"=")]==[f"{key}={value}"],key
digest=sums.split()[0].decode()
for p in (a,b):
    with (p/"wine-wow64.tar.zst").open("rb") as f: assert hashlib.file_digest(f,"sha256").hexdigest()==digest
for bits in (32,64):
    assert (boot/f"pe{bits}.log").read_text().splitlines().count(f"wow64-probe-ok:{bits}")==1
    assert (boot/"boot-step.log").read_text().splitlines().count(f"PASS PE{bits} (fresh prefix)")==1
(out/"BUILD-INFO.txt").write_text(info)
(out/"SHA256SUMS").write_bytes(sums)
(out/"archive-seal.json").write_text(json.dumps(dict(inner=digest,size=(b/"wine-wow64.tar.zst").stat().st_size,
                                                 boot="PE32 PE64",probe_commit="fce4e6f5e68d8120f09306c8d9b48773e481efc0"),indent=2))
PY_SEAL
mkdir "$work/install"
timeout --kill-after=5s 120s zstd -dq -o "$work/install.tar" -- "$downloaded/wine-wow64.tar.zst"
timeout --kill-after=5s 90s python3 - "$work/install.tar" "$work/install" <<'PY_TAR'
import sys,tarfile
with tarfile.open(sys.argv[1],"r:") as t: t.extractall(sys.argv[2],filter="data")
PY_TAR
rm -- "$work/install.tar"
install="$work/install"
[[ -x "$install/bin/wine" && -x "$install/bin/wineserver" &&
   -s "$install/lib/wine/x86_64-unix/winewayland.so" ]]
readelf -d "$install/lib/wine/x86_64-unix/winedmo.so" > "$evidence/elf.txt"
grep -F libavcodec.so.60 "$evidence/elf.txt"
grep -F libavformat.so.60 "$evidence/elf.txt"

[[ "$(git -C "$probes" rev-parse HEAD:diagnostics/wine68-format-batch/seek.py)" == f97de858bdeea412fafc93e5b8f57c3ffd7a0cb1 ]]
[[ "$(git -C "$probes" rev-parse HEAD:diagnostics/wine68-format-batch/ds.c)" == 1a3b3089b749e8396eb8be7732da79cf3706e33a ]]

# Original 24 strict default playback cases as an independent regression lane.
mkdir "$work/baseline" "$evidence/baseline"
cp "$probe_dir/"* "$work/baseline/"
bad=0
baseline_rc=0
(
    cd "$work/baseline" || exit
    ln -s "$evidence/baseline" results || exit
    bash compile.sh || exit
    python3 verify.py --self-test || exit
    python3 negative.py || exit
    env -i PATH=/usr/bin:/bin LC_ALL=C HOME="$PWD" RUNNER_ENVIRONMENT="$RUNNER_ENVIRONMENT" \
        xvfb-run -a -s "-screen 0 640x480x24 -nolisten tcp" bash run.sh "$install"
) >"$evidence/baseline/run.log" 2>&1 || baseline_rc=$?
printf 'baseline\t%s\n' "$baseline_rc" >> "$evidence/lane-status.tsv"
if ((baseline_rc)); then bad=1; fi
rm -rf -- "$work/baseline"

# Same exact active-seek observer/fixture used on the failed official archive.
mkdir "$work/seek" "$evidence/seek"
cp "$probe_dir/"{ds.c,seek.py,run.sh} "$work/seek/"
seek_rc=0
(
    cd "$work/seek" || exit
    ln -s "$evidence/seek" results || exit
    python3 seek.py --selftest >results/oracle.txt || exit
    python3 seek.py --instrument || exit
    for bits in 32 64; do
        triplet=i686-w64-mingw32
        fmt=pei-i386
        if [[ "$bits" == 64 ]]; then triplet=x86_64-w64-mingw32; fmt=pei-x86-64; fi
        "$triplet-gcc" -std=c11 -Wall -Wextra -Werror -O2 ds.c -o ds$bits.exe \
            -lstrmiids -lole32 -lmfplat -lmfreadwrite -lmfuuid -luuid || exit
        "$triplet-objdump" -f ds$bits.exe | grep -F "file format $fmt" || exit
    done
    sed 's/python3 -u batch.py/python3 -u seek.py/' run.sh >run-seek.sh || exit
    env -i PATH=/usr/bin:/bin LC_ALL=C HOME="$PWD" RUNNER_ENVIRONMENT="$RUNNER_ENVIRONMENT" \
        xvfb-run -a -s "-screen 0 640x480x24 -nolisten tcp" bash run-seek.sh "$install"
) >"$evidence/seek/run.log" 2>&1 || seek_rc=$?
printf 'seek\t%s\n' "$seek_rc" >> "$evidence/lane-status.tsv"
if ((seek_rc)); then bad=1; fi
rm -rf -- "$work/seek"

# Preserve the bounded index decision witnesses even if visible seek output
# is wrong; no success marker is emitted from this diagnostic summary.
python3 - "$evidence" <<'PY_REASONS' || bad=1
import hashlib,json,re,sys
from pathlib import Path
out=Path(sys.argv[1])
reasons=[]
pattern=re.compile(r":trace:dmo:(?:mpeg2_eof_index_(?:create|record|finish|take) |demuxer_seek )(MPEG2 EOF index (?:created|declined|invalid|finish|take).*)$")
for bits in (32,64):
    path=out/"seek"/f"pe{bits}.trace"
    if not path.is_file():
        reasons.append(dict(bits=bits,status="trace_missing"))
        continue
    data=path.read_bytes()
    matches=[m[1] for line in data.decode(errors="replace").splitlines() if (m:=pattern.search(line))]
    reasons.append(dict(bits=bits,trace_sha256=hashlib.sha256(data).hexdigest(),count=len(matches),markers=matches[:24]))
(out/"seek/index-reasons.json").write_text(json.dumps(reasons,indent=2))
PY_REASONS
# Require actual narrow EOF-idle byte path rather than a lucky generic seek.
python3 - "$evidence" <<'PY_GATE' || bad=1
import hashlib,json,re,sys
from pathlib import Path
out=Path(sys.argv[1])
base=json.loads((out/"baseline/matrix.json").read_text())
assert len(base)==24 and all(r["status"]=="PASS" and r["backend"]=="winedmo transform" for r in base)
fixture=json.loads((out/"seek/fixture.json").read_text())
assert fixture["status"]=="FIXTURE_VERIFIED" and fixture["sha256"]=="73e83ce8ab9d8ab8d795dc86c8459087439bd1793cd8ec36eb6ec13ea978b3c4"
assert hashlib.sha256((out/"seek/seek.ts").read_bytes()).hexdigest()==fixture["sha256"]
assert fixture["absolute_ids"]==list(range(40,60)) and fixture["relative_negative_ids"]==list(range(41,60))
rows=json.loads((out/"seek/seek-matrix.json").read_text())
assert sorted(r["bits"] for r in rows)==[32,64]
checks=[]
for r in rows:
    bits=r["bits"]
    assert r["status"]=="PASS" and r["rc"]==0 and r["new_count"]==20 and r["old_count"]>=3
    data=(out/"seek"/f"pe{bits}.trace").read_bytes()
    assert hashlib.sha256(data).hexdigest()==r["trace_sha256"]
    lines=data.decode(errors="replace").replace("\r","").splitlines()
    def pos(pattern):return [i for i,l in enumerate(lines) if re.search(pattern,l)]
    request=pos(r"^SEEK_CONTROL request target=16400000 ")
    seek=pos(r":trace:dmo:demuxer_seek demuxer \S+, timestamp 0xfa3e80\s*$")
    cache=pos(r":trace:dmo:demuxer_seek EOF-idle MPEG2 TS indexed byte seek pts 147600 dts 144000 pos 19364\s*$")
    new=pos(r'sink_NewSegment .* L"Video tap":L"Input", start 1\.64,')
    prior=pos(r"dmo_demux_thread Demuxer reached end of file")
    created=pos(r":trace:dmo:mpeg2_eof_index_create MPEG2 EOF index created for original byte stream\.\s*$")
    finished=pos(r":trace:dmo:mpeg2_eof_index_finish MPEG2 EOF index finish status 0xc0000011 complete 1 keys 6\.\s*$")
    selected=pos(r":trace:dmo:mpeg2_eof_index_take MPEG2 EOF index take flags 0x1 valid 1 complete 1 keys 6 target 147600 last DTS 212400 selected 1\.\s*$")
    assert len(created)==len(finished)==len(selected)==1,(bits,"index source/coverage/EOF-idle proof")

    assert len(request)==len(seek)==len(cache)==len(new)==1,(bits,"unique byte path")
    assert any(i<request[0] for i in prior),(bits,"no prior full demux EOF witness")
    assert created[0]<finished[0]<request[0]<seek[0]<selected[0]<cache[0]<new[0]
    assert not any(":trace:quartz:read_callback " in l for l in lines[seek[0]:cache[0]+1]),(bits,"reader called during cached byte seek")
    assert not any("Indexed MPEG2 TS byte seek did not reach" in l for l in lines)
    identity=re.findall(r":trace:dmo:transform_create created transform (\S+) codec=mpeg2video\s*$", "\n".join(lines),re.M)
    assert len(identity)==1
    identity=re.escape(identity[0])
    pushes=[(i,m) for i,l in enumerate(lines[new[0]+1:],new[0]+1)
            if (m:=re.search(r":trace:dmo:transform_push_input transform "+identity+r" size \d+ pts (-?\d+) flags (0x[0-9a-fA-F]+|[0-9]+)$",l))]
    paired=[m for i,l in enumerate(lines[new[0]+1:],new[0]+1)
            if (m:=re.search(r":trace:quartz:winedmo_transform_push_input transform "+identity+r" data \S+ size \d+ pts (-?\d+) dts (-?\d+)\s*$",l))]
    assert pushes and paired and int(pushes[0][1][1])==0 and int(pushes[0][1][2],0)&0x101==0x101,(bits,"first compressed packet not paired key")
    assert tuple(map(int,paired[0].groups()))==(0,-400000),(bits,"first actual key DTS")
    checks.append(dict(bits=bits,first_key_pts=147600,first_key_dts=144000,first_key_pos=19364,
                       reader_callbacks_during_cache_seek=0,first_input_pts=0,first_input_dts=-400000,
                       old_demux_eof_before_seek=True,new_ids=[s["id"] for s in r["observations"] if s["segment"]==16400000 and not s["preroll"] and s["pts"]>=0]))
assert all(r["new_ids"]==list(range(40,60)) for r in checks)
assert "BATCH_GATE_PASS" in (out/"baseline/run.log").read_text().splitlines()
assert "ACTIVE_SEEK_GATE_PASS" in (out/"seek/run.log").read_text().splitlines()
(out/"eof-index-witness.json").write_text(json.dumps(checks,indent=2))
(out/"summary.md").write_text("Default playback 24/24 passed; same-graph MPEG2 TS EOF-idle cached seek 2/2 (PE32 and PE64), exact visible IDs40..59/timestamps, actual no-read byte path and first paired key DTS witnessed. Unindexed/mixed/VFR/other seeks not certified.\n")
PY_GATE
if ((bad)); then
    cat "$evidence/lane-status.tsv" >&2
    printf 'FAILED or INCOMPLETE: see each lane and raw traces\n' >> "$evidence/summary.md"
    exit 1
fi
echo MPEG2_EOF_INDEX_CANDIDATE_RUNTIME_GATE_PASS | tee "$evidence/gate.txt"
