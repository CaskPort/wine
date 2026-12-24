#!/bin/bash
# Exact original #58 local-only observers on this sealed current candidate.
set -euo pipefail
[[ $# == 6 ]]
original=$(realpath "$1")
download=$(realpath "$2")
boot=$(realpath "$3")
provenance=$(realpath "$4")
probes=$(realpath "$5")
evidence=$(realpath -m "$6")
unset GH_TOKEN GITHUB_TOKEN
[[ "$RUNNER_ENVIRONMENT" == github-hosted && "$GITHUB_REPOSITORY" == CaskPort/wine &&
   "$GITHUB_REF" == refs/heads/dot/diag-wine68-rtsp-stacked && "$GITHUB_RUN_ATTEMPT" == 1 &&
   "$(git rev-parse HEAD)" == "$GITHUB_SHA" &&
   "$(git rev-parse HEAD^)" == a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b &&
   "$(git -C "$probes" rev-parse HEAD)" == 24b97b6ac9629e4f218c98b06f08391c88792eb4 &&
   -z "$(git -C "$probes" status --porcelain)" ]]
src=scripts/ci/wow64-rtsp-runtime
while read -r blob file; do
    [[ "$(git -C "$probes" rev-parse "HEAD:$src/$file")" == "$blob" ]]
done <<'BLOBS'
95c98551835cf3a2ee85b533dd29baeabe4360ff probe.c
7b491c5a99b979cf41858aec97b4e65a452267f0 rtsp-server.c
6f19680171ee9c48ea12fa2fccd0814bd237e700 run.sh
617efce0c65e158eba6f24d11cf6160f9229d658 stall/guest_protocol.py
bdc770492d48f99553e1b18e2e5d11092b8e226f stall/host_stall.py
a5c648f17a9d7d9277244e5a3d1f74944a6c3f90 stall/hosted_guest.py
114a93ab0c190513c6e9979f2f9eee68b0fd0f69 stall/project-result.py
98c623fc1abd37099bc4e421c665d12046cf7581 stall/run-hosted.sh
c820fe5bd2dcf66a76f0028652b0e6209fa7749e stall/stall_oracle.py
BLOBS
mkdir -m 700 "$evidence"
printf 'INCOMPLETE: runtime not tested\n' >"$evidence/summary.md"
python3 -I scripts/ci/wine68-rtsp-candidate.py verify-boot "$original" "$download" "$boot" "$provenance" "$evidence"
work=$(mktemp -d "$RUNNER_TEMP/rtsp-runtime.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/install"
timeout --kill-after=5s 120s zstd -dq -o "$work/install.tar" -- "$download/wine-wow64.tar.zst"
timeout --kill-after=5s 90s python3 - "$work/install.tar" "$work/install" <<'PY'
import sys,tarfile
with tarfile.open(sys.argv[1],"r:") as t:t.extractall(sys.argv[2],filter="data")
PY
rm -- "$work/install.tar"
[[ -x "$work/install/bin/wine" && -x "$work/install/bin/wineserver" &&
   -s "$work/install/include/wine/windows/mfmediaengine.h" ]]
readelf -d "$work/install/lib/wine/x86_64-unix/winedmo.so" >"$evidence/elf.txt"
grep -F libavcodec.so.60 "$evidence/elf.txt"
grep -F libavformat.so.60 "$evidence/elf.txt"

# Execute both independent gates even after a semantic failure in one.
startup_rc=0 stall_rc=0
timeout --kill-after=5s 255s bash "$probes/$src/stall/run-hosted.sh" "$work" startup \
    >"$work/startup-step.raw" 2>&1 || startup_rc=$?
awk '/^RTSP_(FIXTURE( mode=|_FAIL|_UNVERIFIED)|HOST_(PASS|FAIL|UNVERIFIED):|RUNTIME_ISOLATION mode=startup |STALL_UNVERIFIED phase=)/ &&
     length <= 180 && ++n <= 10' "$work/startup-step.raw" >"$evidence/startup.log"
timeout --kill-after=5s 200s bash "$probes/$src/stall/run-hosted.sh" "$work" stall \
    >"$work/stall-step.raw" 2>&1 || stall_rc=$?
awk '
  /^RTSP_STALL_HEADER_SHA256 [0-9a-f]+$/ ||
  /^RTSP_STALL_ISOLATION mode=(leaky|no-resume|none) loopback-only=yes non-root=yes credential-empty=yes$/ ||
  /^RTSP_STALL_CASE mode=(leaky|no-resume|none) result=(UNVERIFIED:no-proven-rtp-(hold|resume)|STALL_AND_RECOVERY_OBSERVED) hold_ms=[0-9]+ rtp_min=[0-9]+ rtp_max=[0-9]+ rtp_end=[0-9]+ guest_frames=[0-9]+$/ ||
  /^RTSP_STALL_UNVERIFIED phase=[a-z0-9-]+ reason=[a-z0-9-]+$/ ||
  /^RTSP_STALL_PASS same-flow=yes decoded-after-rtp=yes$/ { if (length <= 180 && ++n <= 10) print }' \
    "$work/stall-step.raw" >"$evidence/stall.log"
printf 'startup\t%s\nstall\t%s\n' "$startup_rc" "$stall_rc" >"$evidence/lane-status.tsv"
cat "$evidence/startup.log" "$evidence/stall.log"
printf 'RTSP finite/live startup rc=%s; real same-flow stall/recovery rc=%s\n' "$startup_rc" "$stall_rc" >"$evidence/summary.md"
(( startup_rc == 0 && stall_rc == 0 ))
# Revalidate exact sanitized witnesses, not merely a successful exit.
python3 - "$evidence" "$(sha256sum "$work/install/include/wine/windows/mfmediaengine.h" | cut -d ' ' -f 1)" <<'PY_GATE'
import re,sys
from pathlib import Path
p=Path(sys.argv[1]);h=sys.argv[2]
a=(p/"startup.log").read_text().splitlines()
b=(p/"stall.log").read_text().splitlines()
assert a.count("RTSP_RUNTIME_ISOLATION mode=startup loopback-only=yes non-root=yes credential-empty=yes")==1
assert sum(bool(re.fullmatch(r"RTSP_FIXTURE mode=finite live=0 startup_waiting=[1-9][0-9]* advancing_frames=4",l)) for l in a)==1
assert a.count("RTSP_FIXTURE mode=live live=1 startup_waiting=0 advancing_frames=4")==1
assert a.count("RTSP_HOST_PASS: verified finite control and active live decoded frames")==1
assert not any(l.startswith(("RTSP_HOST_FAIL:","RTSP_HOST_UNVERIFIED:","RTSP_FIXTURE_FAIL","RTSP_FIXTURE_UNVERIFIED")) for l in a)
assert b.count("RTSP_STALL_HEADER_SHA256 "+h)==1
assert b.count("RTSP_STALL_PASS same-flow=yes decoded-after-rtp=yes")==1
assert not any(l.startswith("RTSP_STALL_UNVERIFIED") for l in b)
for mode,result in (("leaky","UNVERIFIED:no-proven-rtp-hold"),("no-resume","UNVERIFIED:no-proven-rtp-resume"),
                    ("none","STALL_AND_RECOVERY_OBSERVED")):
    assert b.count(f"RTSP_STALL_ISOLATION mode={mode} loopback-only=yes non-root=yes credential-empty=yes")==1
    pat=rf"RTSP_STALL_CASE mode={mode} result={re.escape(result)} hold_ms=(\d+) rtp_min=(\d+) rtp_max=(\d+) rtp_end=(\d+) guest_frames=(\d+)"
    rows=[m for l in b if (m:=re.fullmatch(pat,l))]
    assert len(rows)==1
    hold,lo,hi,end,frames=map(int,rows[0].groups())
    assert 5500<=hold<=6000 and 0<lo<=hi<=end
    if mode=="leaky":assert lo<hi
    elif mode=="no-resume":assert lo==hi==end and frames==0
    else:assert lo==hi<end and frames>=4
(p/"summary.md").write_text("Synthetic finite/live startup PASS; independent real same-flow RTP stall and decoded recovery PASS; negative controls rejected. Actual stream, VRChat/AVPro and assembled Proton not tested.\n")
PY_GATE
echo RTSP_CURRENT_CANDIDATE_RUNTIME_PASS | tee "$evidence/gate.txt"
