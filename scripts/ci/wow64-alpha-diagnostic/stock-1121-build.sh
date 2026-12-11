#!/usr/bin/env bash
# Draft diagnostic only, for an explicitly authorized GitHub-hosted run.
set -euo pipefail
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted &&
   "${GITHUB_REPOSITORY:-}" == CaskPort/wine && $# == 2 ]] || exit 2
export LC_ALL=C GIT_TERMINAL_PROMPT=0
root="$(mktemp -d "${RUNNER_TEMP:?}/stock-proof.XXXXXX")"
install_root=$1
report=$2
trap 'rm -rf -- "$root"' EXIT
[[ "$install_root" == "$RUNNER_TEMP/alpha-stock-install" && ! -e "$install_root" ]]
phase=stock-source
trap 'printf "STOCK_CONTROL_UNVERIFIED: %s\n" "$phase" >&2' ERR

tag=wine-11.21
tag_id=2cd98ff6b3df9fd43cbefec3ecde1f014c0dcd72
sha=2528aff26208257fdbf980666a4f0e66d47563ce
tree=db03e4c9d9d2c973fbe7e73ee88a13b459a92ae5
key=DA23579A74D4AD9AF9D3F945CEFAC8EAAF17519D
key_hash=41147bdf16aca6f463a5c8ba5744f05e21b606dc25ba95264068789745a45ef0
origin=https://gitlab.winehq.org/wine/wine.git
key_url='https://api.opensuse.org/public/source/openSUSE:Factory/wine/wine.keyring?rev=449'
git init -q "$root/source"
cd "$root/source"
git remote add origin "$origin"
git config remote.origin.promisor true
git config remote.origin.partialclonefilter blob:none
timeout -k 3s 55s git -c credential.helper= fetch --depth=1 --filter=tree:0 --no-tags \
    origin "refs/tags/$tag:refs/tags/$tag"
[[ "$(git rev-parse "refs/tags/$tag")" == "$tag_id" &&
   "$(git rev-parse "refs/tags/$tag^{}")" == "$sha" ]]
git cat-file commit "$sha" | sed -n '1p' | grep -Fxq "tree $tree"
git cat-file tag "$tag_id" >"$root/tag"
curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --connect-timeout 8 --max-time 30 --max-filesize 8192 "$key_url" -o "$root/key.asc"
printf '%s  %s\n' "$key_hash" "$root/key.asc" | sha256sum --strict --check
mkdir -m 700 "$root/keyhome"
export GNUPGHOME="$root/keyhome"
gpg --batch --yes --dearmor --output "$root/key.gpg" "$root/key.asc"
gpg --batch --show-keys --with-colons --fingerprint "$root/key.gpg" |
    awk -F: -v key="$key" '$1=="pub"{++n} $1=="fpr" && $10==key {++m} END {exit !(n==1&&m==1)}'
python3 - "$root" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]); raw=(p/"tag").read_bytes()
m=b"-----BEGIN PGP SIGNATURE-----\n"
assert raw.count(m)==1 and b"\n"+m in raw
payload,sig=raw.split(m,1)
(p/"tag-content").write_bytes(payload)
(p/"tag-signature").write_bytes(m+sig)
PY
gpg --batch --no-options --no-autostart --no-default-keyring --keyring "$root/key.gpg" \
    --status-fd 1 --verify "$root/tag-signature" "$root/tag-content" > "$root/key-status" 2>/dev/null
if grep -Eq '^\[GNUPG:\] (BADSIG|ERRSIG|EXPKEYSIG|REVKEYSIG|EXPSIG|KEYEXPIRED|SIGEXPIRED)' "$root/key-status"; then exit 2; fi
awk -v k="$key" '$2=="VALIDSIG" && $3==k && $NF==k {++n} END {exit n!=1}' "$root/key-status"
timeout -k 5s 180s git checkout --detach "$sha"
[[ "$(git rev-parse HEAD)" == "$sha" && "$(git rev-parse HEAD^{tree})" == "$tree" ]]
[[ "$(cat VERSION)" == "Wine version 11.21" && -z "$(git status --porcelain)" ]]
printf 'stock_origin=%s\nstock_tag=%s\nstock_tag_object=%s\nstock_commit=%s\nstock_tree=%s\npgp_signer=%s\nkeyring_sha256=%s\n' \
  "$origin" "$tag" "$tag_id" "$sha" "$tree" "$key" "$key_hash" >>"$report"

phase=stock-dependencies
# Match the historical fork recipe from its immutable source. The suite's
# exact package versions may have changed; record present versions below.
(
sudo dpkg --add-architecture i386
sudo apt-get update
# GLib's dev package is split into libglib2.0-dev-bin[-linux]. When
# resolved together with the full list below, apt marks python3 for
# removal, which breaks libglib2.0-dev:i386's python3:any dependency
# and the whole install aborts with exit 100. Installing the pair in
# its own transaction resolves cleanly.
sudo apt-get install -y --no-install-recommends \
  libglib2.0-dev libglib2.0-dev:i386
sudo apt-get install -y --no-install-recommends \
  ccache zstd \
  gcc-multilib g++-multilib mingw-w64 \
  flex bison \
  libx11-dev libx11-dev:i386 \
  libfreetype-dev libfreetype-dev:i386 \
  libxcursor-dev libxcursor-dev:i386 \
  libxi-dev libxi-dev:i386 \
  libxinerama-dev libxinerama-dev:i386 \
  libxrandr-dev libxrandr-dev:i386 \
  libxrender-dev libxrender-dev:i386 \
  libxcomposite-dev libxcomposite-dev:i386 \
  libgl-dev libgl-dev:i386 \
  libdbus-1-dev libdbus-1-dev:i386 \
  libgnutls28-dev libgnutls28-dev:i386 \
  libncurses-dev libncurses-dev:i386 \
  libpulse-dev libpulse-dev:i386 \
  libudev-dev libudev-dev:i386 \
  libvulkan-dev libvulkan-dev:i386 \
  libunwind-dev libunwind-dev:i386 \
  libkrb5-dev \
  libsdl2-dev libsdl2-dev:i386 \
  libcups2-dev libcups2-dev:i386 \
  libgphoto2-dev libgphoto2-dev:i386 \
  libsane-dev libsane-dev:i386 \
  libgsm1-dev libgsm1-dev:i386 \
  libtiff-dev libtiff-dev:i386 \
  libjpeg-dev libjpeg-dev:i386 \
  libpng-dev libpng-dev:i386 \
  libfaudio-dev \
  libavcodec-dev libavformat-dev libavutil-dev libswresample-dev libswscale-dev \
  libwayland-dev libxkbcommon-dev libxkbregistry-dev \
  liblcms2-dev liblcms2-dev:i386 \
  libmpg123-dev libmpg123-dev:i386 \
  libopenal-dev libopenal-dev:i386 \
  libodbc2 libodbc2:i386 unixodbc-dev unixodbc-dev:i386 \
  libusb-1.0-0-dev libusb-1.0-0-dev:i386 \
  libv4l-dev libv4l-dev:i386 \
  libgstreamer1.0-dev libgstreamer1.0-dev:i386 \
  libgstreamer-plugins-base1.0-dev
) >"$root/deps.log" 2>&1
phase=stock-toolchain
export CCACHE_DIR="$root/ccache"
{
    printf 'runner_image_os=%s\nrunner_image_version=%s\n' "${ImageOS:-unknown}" "${ImageVersion:-unknown}"
    gcc --version | head -n 1
    x86_64-w64-mingw32-gcc --version | head -n 1
    i686-w64-mingw32-gcc --version | head -n 1
    dpkg-query -W -f='${Package}=${Version}\n' gcc mingw-w64 weston xvfb libwayland-client0 \
        libxkbcommon0 libxkbregistry0 libc6 libgnutls30t64 imagemagick
    printf 'configure=--prefix=/usr --enable-archs=i386,x86_64 --with-wayland; CC=ccache gcc; x86_64_CC=ccache x86_64-w64-mingw32-gcc; i386_CC=ccache i686-w64-mingw32-gcc\n'
} >>"$report"

phase=stock-configure
./tools/make_requests >"$root/generate.log" 2>&1
timeout -k 5s 300s ./configure --prefix=/usr --enable-archs=i386,x86_64 --with-wayland \
    CC="ccache gcc" x86_64_CC="ccache x86_64-w64-mingw32-gcc" i386_CC="ccache i686-w64-mingw32-gcc" \
    >"$root/configure.log" 2>&1
phase=stock-build
timeout -k 15s 60m make -j"$(nproc)" >"$root/make.log" 2>&1
[[ -s dlls/winewayland.drv/winewayland.so ]]
phase=stock-install
timeout -k 10s 10m make -j"$(nproc)" install DESTDIR="$install_root" >"$root/install.log" 2>&1
[[ -x "$install_root/usr/bin/wine" && -x "$install_root/usr/bin/wineserver" ]]
driver=$(find "$install_root/usr/lib" -type f -path '*/x86_64-unix/winewayland.so' -print -quit)
[[ -n "$driver" ]]
printf 'stock_winewayland_sha256=%s\nSTOCK_CONTROL_BUILD_READY\n' "$(sha256sum "$driver" | cut -d ' ' -f1)" >>"$report"
