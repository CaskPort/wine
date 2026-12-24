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
   "$GITHUB_REF" == refs/heads/dot/diag-wine68-h264-dmo && "$GITHUB_RUN_ATTEMPT" == 1 &&
   "$(git rev-parse HEAD)" == "$GITHUB_SHA" &&
   "$(git rev-parse HEAD^)" == 06d903cb5935890f35198068c3a34dff383fb543 &&
   "$(git -C "$probes" rev-parse HEAD)" == cc18010e138eb2e3c7fe24bf094fd204db257ff3 ]]
[[ -z "$(git -C "$probes" status --porcelain)" ]]
probe_dir="$probes/diagnostics/wine68-format-batch"
variant_source="$(git rev-parse --show-toplevel)/scripts/ci/h264-variant-replay.py"
work=$(mktemp -d "$RUNNER_TEMP/h264-dmo-replay.XXXXXX")
evidence="$RUNNER_TEMP/h264-dmo-product-evidence"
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
                                                 boot="PE32 PE64",probe_commit="cc18010e138eb2e3c7fe24bf094fd204db257ff3"),indent=2))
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
base=json.loads((out/"baseline/matrix.json").read_text())
extra=json.loads((out/"extra/extra-matrix.json").read_text())
rows=json.loads((out/"trace/trace-matrix.json").read_text())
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
keys={(a,b,t) for a in ("DS","MF") for b in (32,64) for t in (0,1)}
assert len(h264)==len(rows)==8
assert {(r["api"],r["bits"],r["tail"]) for r in h264}==keys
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
