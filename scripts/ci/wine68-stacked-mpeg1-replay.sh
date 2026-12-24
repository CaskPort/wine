#!/bin/bash
# Exact MPEG1 observer and #67 acceptance body, against sealed stacked archive.
set -euo pipefail
[[ $# == 3 ]]
install=$(realpath "$1")
logs=$(realpath -m "$2")
artifact=$(realpath "$3")
here=$(git rev-parse --show-toplevel)/scripts/ci/mpeg1
parent=bbb98d6b200786e751e50a7730db67e606febfba
[[ "$RUNNER_ENVIRONMENT" == github-hosted && "$GITHUB_EVENT_NAME" == push &&
   "$GITHUB_REPOSITORY" == CaskPort/wine && "$GITHUB_REPOSITORY_ID" == 1389904798 &&
   "$GITHUB_REF" == refs/heads/dot/diag-wine68-rtsp-media-replay && "$GITHUB_RUN_ATTEMPT" == 1 &&
   "$(git rev-parse HEAD)" == "$GITHUB_SHA" && "$(git rev-parse HEAD^)" == "$parent" &&
   "$(git rev-parse HEAD:patches)" == a46bb4187d83ca24c8ecc119c31c3ab651435183 &&
   "$install" == "$RUNNER_TEMP/combined-media-install" &&
   "$artifact" == "$RUNNER_TEMP/wow64-downloaded" &&
   "$logs" == "$RUNNER_TEMP/combined-media-evidence/mpeg1" ]]
for f in quartz.c verify.py mkclip.sh terminal.py run.sh; do
    [[ "$(git hash-object "$here/$f")" == "$(git rev-parse "$parent:scripts/ci/mpeg1/$f")" ]]
done
mkdir -m 700 "$logs"
# Revalidate the exact prior archive producer and repository/boot proof before playback.
python3 -I scripts/ci/wine68-combined-seal.py verify-replay scripts/ci/wine68-combined-producer.json \
    "$RUNNER_TEMP/combined-provenance" "$artifact" "$RUNNER_TEMP/wow64-boot-log" "$logs"
grep -Fx "source_sha=$parent" "$artifact/BUILD-INFO.txt"
grep -Fx 'run_id=51627833790' "$artifact/BUILD-INFO.txt"
grep -Fx 'patch_tree_sha=a46bb4187d83ca24c8ecc119c31c3ab651435183' "$artifact/BUILD-INFO.txt"
printf 'MPEG1_ARCHIVE_PRODUCER_HEAD=%s RUN=51627833790 CONSUMER=%s\n' "$parent" "$GITHUB_SHA" |
    tee "$logs/mpeg1-source.log"
cat "$artifact/SHA256SUMS"
readelf -d "$install/lib/wine/x86_64-unix/winedmo.so" | grep -F 'libavcodec.so.60'
export PATH=/usr/bin:/bin LC_ALL=C
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
cp "$here"/{quartz.c,verify.py,mkclip.sh,terminal.py} .
# Unchanged fixture and oracle from PR #67 (ae24f182), input.log.
sha256sum --check --strict <<'SUMS'
c28a1ebb76d735dd118659bff66e6d7bea3e6ed90710086ef6a47a989b124690  quartz.c
02ca3b06b580ca8c105903d46165748d809a5bb799cca1d154874ab791d23ab6  verify.py
68de28713fa97cb6dd9441ca0b8b9153f4e9d22bd122b6d4f823139845a56840  mkclip.sh
SUMS
python3 verify.py --self-test >verifier-selftest.txt
bash mkclip.sh
echo 'd4f9ce14131923600f5762f1d1b0e3c5c09c3250dd276980c59e5fa0a41d4dab  fixture.mpg' | sha256sum -c
cat >observe.sh <<'RUN'
set -euo pipefail
export WINEPREFIX="$PWD/pfx" HOME="$PWD/home"
export WINEDLLOVERRIDES="winemenubuilder.exe,mscoree,mshtml=d"
export WINESERVER="$1/bin/wineserver" WINELOADER="$1/bin/wine"
trap 'timeout 8s "$WINESERVER" -k || :' EXIT
WINEDEBUG=-all timeout --kill-after=5s 75s "$WINELOADER" wineboot.exe -u >/dev/null
WINEDEBUG=-all,+dmo,+loaddll timeout --kill-after=5s 45s "$WINELOADER" ./quartz.exe >observer.txt 2>trace.txt
RUN
passed=()
for bits in 64 32; do
    if [[ $bits == 64 ]]; then
        target=x86_64-w64-mingw32
        format=pei-x86-64
    else
        target=i686-w64-mingw32
        format=pei-i386
    fi
    echo "Testing MPEG-1 PE$bits"
    dir="$work/pe$bits"
    mkdir -p "$dir/home"
    cp fixture.mpg "$dir/"
    "$target-gcc" -std=c11 -O2 -Wall -Wextra -Werror quartz.c -o "$dir/quartz.exe" \
        -lstrmiids -lole32 -luuid
    "$target-objdump" -f "$dir/quartz.exe" | grep -F "file format $format"
    cd "$dir"
    rc=0
    env -i HOME="$dir/home" PATH=/usr/bin:/bin LC_ALL=C \
        timeout --kill-after=5s 150s xvfb-run -a -s "-screen 0 640x480x24 -nolisten tcp" \
        bash ../observe.sh "$install" || rc=$?
    log="$logs/mpeg1-pe$bits.log"
    {
        echo "PE$bits fixture_exit=$rc"
        if [[ -f observer.txt ]]; then
            tr -d '\r' <observer.txt | grep '^QUARTZ_' | cut -c1-220 | sed -n '1,55p' || :
        fi
        if [[ -f trace.txt ]]; then
            grep -E 'trace:dmo:(transform_create|transform_push_input|transform_drain|feed_mpeg1_decoder) ' trace.txt |
                cut -c1-220 | sed -n '1,220p' || :
        fi
    } >"$log"
    grep -E '^PE|^QUARTZ_(OBS|FAIL)|^QUARTZ_FRAME index=4[6789]|feed_mpeg1_decoder' "$log"
    # The unchanged #67 verifier prints a fixed PE64 label. Relabel its output
    # only after verifying the executable format. Both oracles must pass.
    if [[ $rc == 0 ]] && python3 ../verify.py observer.txt trace.txt |
        sed "s/arch=PE64/arch=PE$bits/" && python3 ../terminal.py observer.txt trace.txt; then
        passed+=("PE$bits")
    fi
    cd "$work"
done
[[ "${passed[*]}" == "PE64 PE32" ]]
echo "MPEG1_VERIFIED ${passed[*]}" | tee "$logs/mpeg1-pass.log" >>"$GITHUB_STEP_SUMMARY"
