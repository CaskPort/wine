#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C
base=3b9048dec84a7ed3fe9cc9857d186fdfd4b6aba3
patch=patches/valve-kernel/0003-ntdll-limit-early-teb-call-to-x86-64.patch
usage() { echo "Usage: bash scripts/ci/teb57.sh --seal|--pair|--archive|--classify STATUS LOG"; }
case ${1:-} in
--help) usage; exit ;;
--classify)
    # Require a linker diagnostic, not an echoed source line or a compiler error.
    [[ $2 == 2 ]]
    grep -Eq "loader[.](c|o).*undefined reference to .set_thread_teb['’]" "$3"
    if grep 'undefined reference to' "$3" | grep -Ev "undefined reference to .set_thread_teb['’]" > /dev/null; then exit 1; fi
    if grep -Eq 'fatal error:|cannot find |No rule to make|:[0-9]+:[0-9]+: error:|Killed' "$3"; then exit 1; fi
    exit 0 ;;
--seal|--pair|--archive) ;;
*) usage >&2; exit 2 ;;
esac
reviewed=3734a5411421cb7ad64f03ce3ed0a8dede85cd19
staged=0d7a768bf826b2fb90c490f12f6890abab7b4e61
[[ $(git show -s --format=%P HEAD) == "$staged" ]]
[[ $(git show -s --format=%P "$staged") == "$reviewed" ]]
diff -u <(printf 'M\t%s\n' .github/workflows/teb57.yml; printf 'A\t%s\n' scripts/ci/teb57-pack.py; printf 'M\t%s\n' scripts/ci/teb57.{c,py,sh}) \
    <(git diff --name-status "$staged" HEAD)
[[ $(git show -s --format=%P "$reviewed") == "$base" ]]
diff -u <(printf 'M\t%s\n' .github/workflows/teb57.yml docs/teb57.md scripts/ci/teb57.sh) \
    <(git diff --name-status "$reviewed" "$staged")
echo "f580faf99b3bdace37973d0579c450634b70d040969dfcfdc9db8c30ab2a0e07  $patch" | sha256sum -c -
diff -u <(printf 'A\t%s\n' .github/workflows/teb57.yml docs/teb57.md "$patch" scripts/ci/teb57-pack.py scripts/ci/teb57.{c,py,sh}) <(git diff --name-status "$base" HEAD)
git diff --quiet HEAD --
root=$PWD
if [[ $1 == --archive ]]; then
    [[ $WORK == "$RUNNER_TEMP"/teb.???????? && -d $WORK && ! -L $WORK ]]
    cd "$WORK"
    python3 "$root/scripts/ci/teb57-pack.py" "$base" "$root/$patch"
    sha256sum teb57.tar.gz
    exit 0
fi
[[ $1 == --pair ]] || exit 0
work=$(mktemp -d "$RUNNER_TEMP/teb.XXXXXXXX")
elf() {
    readelf -h "$1" > "$work/header"
    grep -E 'Class: +ELF32$' "$work/header"
    grep -E 'Machine: +Intel 80386$' "$work/header"
}
printf 'int main(void){return sizeof(void*)!=4;}\n' | gcc -m32 -x c - -o "$work/plain"
elf "$work/plain"
"$work/plain"
for lane in baseline candidate; do
    src=$work/$lane
    git -C "$root" worktree add -q --detach "$src" "$base"
    cd "$src"
    if [[ $lane == candidate ]]; then cp "$root/$patch" "$patch"; fi
    bash scripts/apply-patches.sh --all
    ./tools/make_requests
    ./configure --prefix=/usr CC=gcc CXX=g++ i386_CC=i686-w64-mingw32-gcc
    so=dlls/ntdll/ntdll.so
    rc=0
    make -j"$(nproc)" "$so" > "$work/$lane.log" 2>&1 || rc=$?
    tail -30 "$work/$lane.log"
    if (( rc )); then
        [[ $lane == baseline ]]
        bash "$root/scripts/ci/teb57.sh" --classify "$rc" "$work/$lane.log"
        elf dlls/ntdll/unix/loader.o
        nm -u dlls/ntdll/unix/loader.o | grep -E ' U set_thread_teb$'
    else
        elf "$so"
        readelf --dyn-syms --wide "$so" > "$work/$lane.symbols"
        grep -q ' UND ' "$work/$lane.symbols"
        if grep -E ' UND +set_thread_teb(@[^ ]+)?$' "$work/$lane.symbols"; then
            [[ $lane == baseline ]]
        else
            [[ $lane == candidate ]]
        fi
    fi
    echo "$lane: matched expected native linkage"
done
testexe=dlls/ntdll/tests/i386-windows/ntdll_test.exe
make -j"$(nproc)" > "$work/build" 2>&1 || { tail -80 "$work/build"; exit 1; }
make -j"$(nproc)" "$testexe"
make -j"$(nproc)" install DESTDIR="$work/stage" > "$work/install" 2>&1 || { tail -80 "$work/install"; exit 1; }
i686-w64-mingw32-gcc "$root/scripts/ci/teb57.c" -o "$work/probe.exe"
for exe in "$work/probe.exe" "$testexe"; do
    objdump -f "$exe" | grep -E 'file format pei-i386$'
done
printf 'work=%s\n' "$work" >> "$GITHUB_OUTPUT"
