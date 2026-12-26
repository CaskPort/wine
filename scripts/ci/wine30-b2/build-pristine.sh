#!/usr/bin/env bash
# Source-only template: do not invoke until hosted build is authorized.
set -euo pipefail
[[ $# == 3 ]] || { echo 'usage: build-pristine.sh SOURCE NEW_BUILD NEW_OUTPUT' >&2; exit 2; }
source_dir=$(realpath "$1")
build_dir=$(realpath -m "$2")
output_dir=$(realpath -m "$3")
[[ "$source_dir" != "$build_dir" && "$source_dir" != "$output_dir" ]]
[[ ! -e "$build_dir" && ! -e "$output_dir" ]]
[[ "$build_dir/" != "$source_dir/"* && "$output_dir/" != "$source_dir/"* ]]
[[ "$output_dir/" != "$build_dir/"* && "$build_dir/" != "$output_dir/"* ]]
[[ "$(git -C "$source_dir" rev-parse HEAD)" == 9375e13e1e0d25bed4aa7b3eaf318def8bcc74bd ]]
[[ "$(git -C "$source_dir" rev-parse 'HEAD^{tree}')" == d7b6571c0ca8736590d5d74e84922d2b3ce32201 ]]
[[ -z "$(git -C "$source_dir" status --porcelain --untracked-files=all)" ]]
[[ -z "$(git -C "$source_dir" clean -ndx)" ]]
[[ ! -e "$source_dir/patches" ]]
mkdir -p "$build_dir" "$output_dir"/oracle "$output_dir"/metadata
cd "$build_dir"
"$source_dir/configure" --prefix=/usr --enable-archs=i386,x86_64 --with-wayland \
    CC=gcc x86_64_CC=x86_64-w64-mingw32-gcc i386_CC=i686-w64-mingw32-gcc
make -j"$(nproc)"
make -j"$(nproc)" install DESTDIR="$output_dir/stage"
for arch in i386 x86_64; do
    target="programs/winetest/${arch}-windows/winetest.exe"
    make -j"$(nproc)" "$target"
    test -s "$target"
    cp "$target" "$output_dir/oracle/winetest-${arch}.exe"
done
python3 - "$output_dir/oracle" <<'PY'
import pathlib,struct,sys
root=pathlib.Path(sys.argv[1])
for arch,want in (("i386",0x14c),("x86_64",0x8664)):
    p=root/f"winetest-{arch}.exe"
    with p.open("rb") as f:
        header=f.read(64)
        assert header[:2]==b"MZ"
        f.seek(struct.unpack_from("<I",header,60)[0])
        assert f.read(4)==b"PE\0\0"
        assert struct.unpack("<H",f.read(2))[0]==want
PY
git -C "$source_dir" diff --exit-code HEAD
[[ -z "$(git -C "$source_dir" clean -ndx)" ]]
git -C "$source_dir" rev-parse HEAD 'HEAD^{tree}' > "$output_dir/metadata/source.txt"
(
    cd "$output_dir/oracle"
    sha256sum winetest-i386.exe winetest-x86_64.exe
) > "$output_dir/metadata/oracle-SHA256SUMS"
cp config.log "$output_dir/metadata/config.log"
dpkg-query -W -f='${Package}:${Architecture}\t${Version}\n' | LC_ALL=C sort \
    > "$output_dir/metadata/dpkg.tsv"
