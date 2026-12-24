#!/bin/bash
# Archive-only combined #68 runtime: no builds, no releases.
set -euo pipefail
[[ $# == 3 && ( "$1" == h264 || "$1" == seek ) ]]
lane=$1
install=$(realpath "$2")
probes=$(realpath "$3")
[[ "$RUNNER_ENVIRONMENT" == github-hosted && "$GITHUB_REPOSITORY" == CaskPort/wine &&
   "$GITHUB_REPOSITORY_ID" == 1389904798 && "$GITHUB_EVENT_NAME" == push &&
   "$GITHUB_REF" == refs/heads/dot/diag-wine68-combined-media-replay && "$GITHUB_RUN_ATTEMPT" == 1 &&
   "$(git rev-parse HEAD)" == "$GITHUB_SHA" &&
   "$(git rev-parse HEAD^)" == a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b &&
   "$install" == "$RUNNER_TEMP/combined-media-install" &&
   -s "$RUNNER_TEMP/combined-media-evidence/archive-seal.json" ]] 
[[ -z "$(git -C "$probes" status --porcelain)" ]]
if [[ "$lane" == h264 ]]; then
    [[ "$(git -C "$probes" rev-parse HEAD)" == cc18010e138eb2e3c7fe24bf094fd204db257ff3 ]]
else
    [[ "$(git -C "$probes" rev-parse HEAD)" == fce4e6f5e68d8120f09306c8d9b48773e481efc0 ]]
fi
probe_dir="$probes/diagnostics/wine68-format-batch"
variant_source="$(git rev-parse --show-toplevel)/scripts/ci/wine68-combined-h264-variant.py"
work=$(mktemp -d "$RUNNER_TEMP/combined-media.$lane.XXXXXX")
evidence="$RUNNER_TEMP/combined-media-evidence/$lane"
mkdir -m 700 "$evidence"
trap 'rm -rf -- "$work"' EXIT
printf 'INCOMPLETE: %s replay not yet validated\n' "$lane" >"$evidence/summary.md"
[[ -x "$install/bin/wine" && -x "$install/bin/wineserver" &&
   -s "$install/lib/wine/x86_64-unix/winewayland.so" ]]
readelf -d "$install/lib/wine/x86_64-unix/winedmo.so" >"$evidence/elf.txt"
grep -F libavcodec.so.60 "$evidence/elf.txt"
grep -F libavformat.so.60 "$evidence/elf.txt"

if [[ "$lane" == h264 ]]; then
mkdir "$work/observers"
cp "$probe_dir/"* "$work/observers/"
(
    cd "$work/observers"
    bash compile.sh
    python3 verify.py --self-test
    python3 negative.py
) > "$evidence/observers.log" 2>&1

run_lane() {
    local lane=$1 entry=$2 code=0
    mkdir "$work/$lane" "$evidence/$lane" || return
    cp "$probe_dir/"* "$work/$lane/" || return
    cp "$work/observers/"{ds32.exe,ds64.exe,mf32.exe,mf64.exe} "$work/$lane/" || return
    (
        cd "$work/$lane" || exit
        ln -s "$evidence/$lane" results || exit
        if [[ "$entry" == extra.py ]]; then
            # Prior additional matrix used an independent longer timeout. Do not modify original24.
            python3 - <<'PY_EXTRA' || exit
from pathlib import Path
p=Path("batch.py"); s=p.read_text()
assert s.count('"2","14"')==s.count('timeout=20)')==1
p.write_text(s.replace('"2","14"','"2","26"').replace("timeout=20)","timeout=31)"))
PY_EXTRA
        elif [[ "$entry" == trace.py ]]; then
            # Only change the final oracle of the pinned diagnostic: regression now must pass.
            python3 - <<'PY_TRACE' || exit
from pathlib import Path
p=Path("trace.py"); s=p.read_text()
a='assert all(r["ids"]==list(range(10)) for r in rows if r["api"]=="DS"), "DS reproduction changed"'
b='assert all(r["status"]=="PASS" for r in rows if r["api"]=="DS"), "DS H264 MKV still loses frames"'
assert s.count(a)==1 and s.count('sys.exit(1)')==1
s=s.replace(a,b).replace('sys.exit(1)','return').replace('H264_MKV_REPRODUCED_WITH_TRACE','H264_MKV_IDS_PRESENT_WITH_TRACE')
s=s.replace('H264/MKV DirectShow loss reproduced (both tails, PE32 and PE64), MF 4/4 control passed. Raw graph/decoder traces retained. Product gate remains failed.',
            'H264/MKV DS and MF 8/8 returned expected frame IDs; strict time/EOF gate runs separately. Raw graph/decoder traces retained.')
p.write_text(s)
PY_TRACE
            python3 trace.py --instrument || exit
            bash compile.sh || exit
        elif [[ "$entry" == variant.py ]]; then
            cp "$variant_source" variant.py || exit
            cp "$evidence/trace/fixture-tail0-copy1.mkv" source.mkv || exit
        fi
        sed "s/python3 -u batch.py/python3 -u $entry/" run.sh > run-lane.sh || exit
        env -i PATH=/usr/bin:/bin LC_ALL=C HOME="$PWD" RUNNER_ENVIRONMENT="$RUNNER_ENVIRONMENT" \
            xvfb-run -a -s "-screen 0 640x480x24 -nolisten tcp" bash run-lane.sh "$install"
    ) > "$evidence/$lane/run.log" 2>&1 || code=$?
    printf '%s\t%s\n' "$lane" "$code" >> "$evidence/lane-status.tsv"
    rm -rf -- "$work/$lane"
    return "$code"
}
bad=0
run_lane baseline batch.py || bad=1
run_lane extra extra.py || bad=1
run_lane trace trace.py || bad=1
run_lane variant variant.py || bad=1

# Beyond the pinned original/extra oracles, prove the targeted fix actually drained the DMO
# (not an alternate decoder or a coincidental different frame path).
python3 - "$evidence" <<'PY_GATE' || bad=1
import hashlib,json,re,sys,collections
from pathlib import Path
out=Path(sys.argv[1])
rows=json.loads((out/"trace/trace-matrix.json").read_text())
keys={(a,b,t) for a in ("DS","MF") for b in (32,64) for t in (0,1)}
assert len(rows)==8
assert {(r["api"],r["bits"],r["tail"]) for r in rows}==keys
assert all(r["status"]=="PASS" and r["rc"]==0 and r["ids"]==r["expected"] for r in rows)
def strict_times(output, api, source_pts, expected_ids):
    # Raw stdout, independently of the trace observer's earlier ID-only verdict.
    text=output.replace("\r","")
    assert len(source_pts)==12 and source_pts==list(range(0,4800000,400000))
    assert len(expected_ids)==12 and expected_ids in (list(range(12)),list(range(11))+[63])
    if api=="DS":
        pattern=r"^QUARTZ_FRAME index=(\d+) id=(\d+) pts=(-?\d+) end=(-?\d+)$"
        actual=[tuple(map(int,t)) for t in re.findall(pattern,text,re.M)]
        expected=[(i,b,p,p+400000) for i,(b,p) in enumerate(zip(expected_ids,source_pts))]
        assert actual==expected,("DS raw timestamp/frame interval mismatch",actual,expected)
        matches=re.findall(r"^QUARTZ_OBS event=(\d+) video=(\d+) vad=(\d+) vspan=(\d+) badv=(\d+) ",text,re.M)
        assert matches==[("1","12","11","4400000","0")],("DS EOF/ordering witness",matches)
    else:
        pattern=r"^FRAME (\d+) (\d+) (-?\d+)$"
        actual=[tuple(map(int,t)) for t in re.findall(pattern,text,re.M)]
        expected=[(i,b,p) for i,(b,p) in enumerate(zip(expected_ids,source_pts))]
        assert actual==expected,("MF raw timestamp/frame mismatch",actual,expected)
        assert re.findall(r"^EOS (\d+)$",text,re.M)==["12"]
    return [t[2] for t in actual]
witness=[]
for r in rows:
    name=f"{r['api'].lower()}{r['bits']}-tail{r['tail']}"
    source_pts=r["fixture"]["source_pts"]
    pts=strict_times((out/"trace"/(name+".stdout")).read_text(),r["api"],source_pts,r["expected"])
    raw=(out/"trace"/(name+".trace")).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==r["trace_sha256"]
    lines=raw.decode(errors="replace").splitlines()
    matched=[re.search(r":trace:dmo:transform_create created transform (\S+) codec=h264\s*$",l) for l in lines]
    identities=[m[1] for m in matched if m]
    assert len(identities)==1,(name,"transform identity")
    identity=re.escape(identities[0])
    # Independently derived packet order and presentation times. In particular
    # require true nonmonotonic PTS at the input, not a guessed output clock.
    packet_proof=json.loads((out/"trace"/f"fixture-tail{r['tail']}.json").read_text())
    assert packet_proof["status"]=="SEMANTIC_PROVENANCE_PASS"
    copies=packet_proof["copies"]
    assert len(copies)==2 and copies[0]["packets"]==copies[1]["packets"]
    assert copies[1]["fixture"]==r["fixture"]
    assert copies[1]["stream"]["time_base"]=="1/1000"
    expected_pts=[p["pts"]*10000 for p in copies[1]["packets"]]
    expected_dts=[p["dts"]*10000 if "dts" in p else -9223372036854775808 for p in copies[1]["packets"]]
    assert len(expected_pts)==12 and any(a>b for a,b in zip(expected_pts,expected_pts[1:]))
    pair_re=r":trace:quartz:winedmo_transform_push_input transform "+identity+r" data \S+ size \d+ pts (-?\d+) dts (-?\d+)$"
    pairs=[tuple(map(int,m.groups())) for l in lines if (m:=re.search(pair_re,l))]
    assert len(pairs)==12 and [p[0] for p in pairs]==expected_pts,(name,"packet presentation times",pairs,expected_pts)
    if r["api"]=="MF":
        assert [p[1] for p in pairs]==expected_dts,(name,"MF decode times",pairs,expected_dts)
    else:
        assert all(p[1]==-9223372036854775808 for p in pairs),(name,"DS unknown decode times",pairs)
    push=[i for i,l in enumerate(lines) if re.search(r":trace:dmo:transform_push_input transform "+identity+r" size ",l)]
    flags=[int(m[1],0) for i in push if (m:=re.search(r" flags (0x[0-9a-fA-F]+|0)$",lines[i]))]
    assert len(flags)==12 and all(bool(f&0x200)==(r["api"]=="DS") for f in flags),(name,"H264 DMO-only flag",flags)
    drain=[i for i,l in enumerate(lines) if re.search(r":trace:dmo:transform_drain transform "+identity+r"(?:\s|$)",l)]
    assert len(push)==12 and drain and push[-1]<drain[0],(name,"input/drain")
    if r["api"]=="DS":
        assert "{94297043-BD82-4DFD-B0DE-8177739C6D20}" in r["actual_graph"]
        assert any("dmo_wrapper_filter_Init" in l and "{62ce7e72-4c71-4d20-b15d-452831a87d9d}" in l for l in lines)
        eos=[i for i,l in enumerate(lines) if "sending EndOfStream" in l]
        discontinuity=[i for i,l in enumerate(lines) if ":trace:mfplat:media_object_Discontinuity " in l]
        assert len(eos)==1 and len(discontinuity)==2 and len(drain)==1
        assert discontinuity[0]<push[0]<push[-1]<eos[0]<discontinuity[1]<drain[0]
        terminal=[i for i,l in enumerate(lines) if i>drain[0] and "ProcessOutput() returned 0x1." in l]
        downstream=[i for i,l in enumerate(lines) if "sink_EndOfStream" in l and 'L"Video tap"' in l]
        assert terminal and len(downstream)==1 and terminal[0]<downstream[0],name
    witness.append(dict(case=name,inputs=len(push),drain_calls=len(drain),ids=r["ids"],pts=pts,packet_pts=expected_pts,packet_dts=[p[1] for p in pairs]))
(out/"h264-drain-witness.json").write_text(json.dumps(witness,indent=2))
base=json.loads((out/"baseline/matrix.json").read_text())
extra=json.loads((out/"extra/extra-matrix.json").read_text())
assert len(base)==24 and all(r["status"]=="PASS" and r["backend"]=="winedmo transform" for r in base)
assert len(extra)==48
# Previous independently verified supported lanes must not regress into skips.
prior_pass={("mpeg4","avi","DS"),("wmv2","asf","DS"),("wmv2","asf","MF"),("h264","mkv","MF")}
expected={(c,e,a,b,t) for c,e,a in prior_pass for b in (32,64) for t in (0,1)}
assert len({(r["codec"],r["ext"],r["api"],r["bits"],r["tail"]) for r in extra})==48
prior=[r for r in extra if (r["codec"],r["ext"],r["api"]) in prior_pass]
assert {(r["codec"],r["ext"],r["api"],r["bits"],r["tail"]) for r in prior}==expected
assert all(r["status"]=="PASS" and r["backend"]=="winedmo transform" for r in prior)

h264=[r for r in extra if (r["codec"],r["ext"])==("h264","mkv")]
assert len(h264)==len(rows)==8
assert {(r["api"],r["bits"],r["tail"]) for r in h264}==keys
assert not any(r["status"] not in {"PASS","UNSUPPORTED","UNATTRIBUTED"} for r in extra)
assert all(r["status"]=="PASS" and r["backend"]=="winedmo transform" for r in h264)
for lane,marker in (("baseline","BATCH_GATE_PASS"),("extra","EXTRA_GATE_PASS"),("trace","H264_MKV_IDS_PRESENT_WITH_TRACE")):
    assert marker in (out/lane/"run.log").read_text().splitlines(),lane
(out/"summary.md").write_text(f"Baseline 24/24 passed; extra {dict(collections.Counter(r['status'] for r in extra))}; H264/MKV DS+MF 8/8 exact timestamps, actual DMO drain witnessed.\n")
PY_GATE
if ((bad)); then
    cat "$evidence/lane-status.tsv" >&2
    printf 'FAILED or INCOMPLETE: see each lane and raw traces\n' >> "$evidence/summary.md"
    exit 1
fi
grep -Fx 'H264_VARIANT_RUNTIME_PASS 12/12' "$evidence/variant/run.log"
echo H264_DMO_CANDIDATE_RUNTIME_GATE_PASS | tee "$evidence/gate.txt"
else
[[ "$(git -C "$probes" rev-parse HEAD:diagnostics/wine68-format-batch/seek.py)" == f97de858bdeea412fafc93e5b8f57c3ffd7a0cb1 ]]
[[ "$(git -C "$probes" rev-parse HEAD:diagnostics/wine68-format-batch/ds.c)" == 1a3b3089b749e8396eb8be7732da79cf3706e33a ]]

# Baseline24 is independently required by the combined H264 lane.
bad=0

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
assert "ACTIVE_SEEK_GATE_PASS" in (out/"seek/run.log").read_text().splitlines()
(out/"eof-index-witness.json").write_text(json.dumps(checks,indent=2))
(out/"summary.md").write_text("Same-graph MPEG2 TS EOF-idle cached seek 2/2 (PE32 and PE64), exact visible IDs40..59/timestamps, actual no-read byte path and first paired key DTS witnessed. Unindexed/mixed/VFR/other seeks not certified.\n")
PY_GATE
if ((bad)); then
    cat "$evidence/lane-status.tsv" >&2
    printf 'FAILED or INCOMPLETE: see each lane and raw traces\n' >> "$evidence/summary.md"
    exit 1
fi
echo MPEG2_EOF_INDEX_CANDIDATE_RUNTIME_GATE_PASS | tee "$evidence/gate.txt"
fi
