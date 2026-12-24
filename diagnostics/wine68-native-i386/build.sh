#!/bin/bash
set -euo pipefail
export LC_ALL=C
root=$PWD
patch=patches/valve-kernel/0003-ntdll-limit-early-teb-call-to-x86-64.patch
debug_patch=patches/valve-kernel/0004-ntdll-use-explicit-i386-debug-register-thread-data.patch
signal=dlls/ntdll/unix/signal_i386.c
work="$RUNNER_TEMP/teb68-native"
[[ "$GITHUB_REPOSITORY" == CaskPort/wine && "$GITHUB_REPOSITORY_ID" == 1389904798 &&
   "$GITHUB_REF_NAME" == dot/diag-wine68-native-i386-v4 && "$GITHUB_EVENT_NAME" == push &&
   "$RUNNER_ENVIRONMENT" == github-hosted && "$GITHUB_RUN_ATTEMPT" == 1 ]]
if [[ ${1-} == --check-scope && $# == 1 ]]; then echo NATIVE_BUILD_SCOPE_PASS; exit 0; fi
[[ $# == 0 ]]
[[ ! -e "$work" ]]; mkdir -m 700 "$work" "$work/evidence"
elf32() {
    readelf -h "$1" > "$work/evidence/elf-$(basename "$1").txt"
    grep -E 'Class: +ELF32$' "$work/evidence/elf-$(basename "$1").txt"
    grep -E 'Machine: +Intel 80386$' "$work/evidence/elf-$(basename "$1").txt"
}
printf 'int main(void){return sizeof(void*)!=4;}\n' | gcc -m32 -x c - -o "$work/plain"
elf32 "$work/plain"; "$work/plain"
echo NATIVE_ELF32_EXECUTION_PASS
bash scripts/apply-patches.sh --check > "$work/evidence/patch-check.log" 2>&1
bash scripts/apply-patches.sh --all > "$work/evidence/patch-apply.log" 2>&1
grep -F '106 patchsets, 659 files' "$work/evidence/patch-apply.log"
python3 diagnostics/wine68-native-i386/test_source.py "$root" | tee "$work/evidence/source-unit.txt"
python3 diagnostics/wine68-native-i386/test-debug-registers.py "$root" | tee "$work/evidence/debug-source-unit.txt"
[[ "$(git hash-object "$signal")" == 7d75d5ee53bccd628cb1237310439f2d204b7b5f ]]
candidate=$(git hash-object dlls/ntdll/unix/loader.c)
[[ "$candidate" == a1a7a16530ef3eb956b0dc1b847dcc82ec6657a2 ]]
# Same native configure, single tree, only patch reversed for baseline link.
git apply -R "$patch"
[[ "$(git hash-object dlls/ntdll/unix/loader.c)" == fbc34d2e3c49cb42a33b6ef8d4905aa709c945aa ]]
./tools/make_requests
./configure --prefix=/usr CC=gcc CXX=g++ i386_CC=i686-w64-mingw32-gcc >"$work/configure.log" 2>&1 || { tail -80 "$work/configure.log"; exit 1; }
# Real same-source native signal object negative and positive before the
# independent TEB linkage A/B. Do not weaken the old TEB failure oracle.
git apply -R "$debug_patch"
[[ "$(git hash-object "$signal")" == 70a3bccef442d3e59eb270aafea2ce3e516a0f85 ]]
rc=0
make -j"$(nproc)" dlls/ntdll/unix/signal_i386.o >"$work/debug-old.log" 2>&1 || rc=$?
cp "$work/debug-old.log" "$work/evidence/debug-old.log"
[[ "$rc" == 2 ]]
[[ "$(grep -Ec 'error: too few arguments to function .x86_thread_data.' "$work/debug-old.log")" == 19 ]]
if grep -E ':[0-9]+:[0-9]+: (fatal )?error:' "$work/debug-old.log" | grep -Ev 'error: too few arguments to function .x86_thread_data.' >/dev/null; then exit 1; fi
git apply "$debug_patch"
[[ "$(git hash-object "$signal")" == 7d75d5ee53bccd628cb1237310439f2d204b7b5f ]]
rm -f -- dlls/ntdll/unix/signal_i386.o
make -j"$(nproc)" dlls/ntdll/unix/signal_i386.o >"$work/debug-fixed.log" 2>&1 || { tail -80 "$work/debug-fixed.log"; exit 1; }
cp "$work/debug-fixed.log" "$work/evidence/debug-fixed.log"
elf32 dlls/ntdll/unix/signal_i386.o
echo NATIVE_I386_SIGNAL_OBJECT_RED_GREEN_PASS | tee "$work/evidence/debug-object-status.txt"
so=dlls/ntdll/ntdll.so
rc=0
make -j"$(nproc)" "$so" >"$work/baseline.log" 2>&1 || rc=$?
tail -35 "$work/baseline.log" > "$work/evidence/baseline-tail.log"
elf32 dlls/ntdll/unix/loader.o
nm -u dlls/ntdll/unix/loader.o | grep -E ' U set_thread_teb$' | tee "$work/evidence/baseline-symbol.txt"
if (( rc )); then
    [[ "$rc" == 2 ]]
    grep -Eq "loader[.](c|o).*undefined reference to .set_thread_teb['’]" "$work/baseline.log"
    if grep 'undefined reference to' "$work/baseline.log" | grep -Ev "undefined reference to .set_thread_teb['’]" >/dev/null; then exit 1; fi
    if grep -Eq 'fatal error:|cannot find |No rule to make|:[0-9]+:[0-9]+: error:|Killed' "$work/baseline.log"; then exit 1; fi
else
    elf32 "$so"
    readelf --dyn-syms --wide "$so" | grep -E ' UND +set_thread_teb(@[^ ]+)?$'
fi
echo NATIVE_BASELINE_SET_THREAD_TEB_RED | tee "$work/evidence/baseline-status.txt"
git apply "$patch"
[[ "$(git hash-object dlls/ntdll/unix/loader.c)" == "$candidate" ]]
# Require exact affected object rebuilt and final native symbol absent.
rm -f -- dlls/ntdll/unix/loader.o "$so"
make -j"$(nproc)" "$so" >"$work/candidate.log" 2>&1 || { tail -60 "$work/candidate.log"; exit 1; }
tail -35 "$work/candidate.log" > "$work/evidence/candidate-tail.log"
elf32 "$so"
if nm -u dlls/ntdll/unix/loader.o | grep -Eq ' U set_thread_teb$'; then exit 1; fi
if readelf --dyn-syms --wide "$so" | grep -Eq ' UND +set_thread_teb(@[^ ]+)?$'; then exit 1; fi
echo NATIVE_CANDIDATE_LINK_PASS | tee "$work/evidence/candidate-status.txt"
make -j"$(nproc)" >"$work/build.log" 2>&1 || { tail -80 "$work/build.log"; exit 1; }
testexe=dlls/ntdll/tests/i386-windows/ntdll_test.exe
make -j"$(nproc)" "$testexe"
make -j"$(nproc)" install DESTDIR="$work/stage" >"$work/install.log" 2>&1 || { tail -80 "$work/install.log"; exit 1; }
i686-w64-mingw32-gcc diagnostics/wine68-native-i386/probe.c -o "$work/probe.exe"
cp "$testexe" "$work/ntdll_test.exe"
cp dlls/ntdll/tests/thread.c "$work/thread.c"
for exe in "$work/probe.exe" "$work/ntdll_test.exe"; do
    objdump -f "$exe" | grep -E 'file format pei-i386$'
done
python3 diagnostics/wine68-native-i386/archive.py create "$work" "$root"
echo NATIVE_PRE_RUNTIME_ARCHIVE_PASS
