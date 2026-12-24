#!/usr/bin/env bash
set -euo pipefail
[[ "$RUNNER_ENVIRONMENT" == github-hosted ]]
archive='https://snapshot.ubuntu.com/ubuntu/20261223T000000Z'
work="$1"
results="$2"
trap 'echo "FAIL: isolated signed guest provisioning incomplete; runtime NOT_RUN" >"$results/status.txt"' ERR
install="$3"
source="$4"
mkdir -p "$work"
cd "$work"
mkdir root test
# Official Noble snapshot. HTTPS and signed Release validation, no unsigned archives.
# mmdebstrap must perform privileged operations only in its user namespace.
key=/usr/share/keyrings/ubuntu-archive-keyring.gpg
test -s "$key"
for suite in noble noble-updates noble-security; do
    curl -fLSs --retry 1 --max-time 90 "$archive/dists/$suite/InRelease" >"$results/$suite.InRelease"
    gpgv --keyring "$key" "$results/$suite.InRelease" >>"$results/signature.log" 2>&1
done
(cd "$results" && sha256sum --check --strict <<'RELEASES'
cdb2f31d809f589719a53c6ad15f255b27569c4059542ada282aaa21b8e164b0  noble.InRelease
67e12064c7f4ddf8042bc3a085efd4248af92d8a312a416df071f56c37b90428  noble-updates.InRelease
b328c7986459740254b8295e06648304734eb1439b9ce2d4478dec4745e561cf  noble-security.InRelease
RELEASES
)
sha256sum "$results/"*.InRelease >"$results/apt-release.sha256"
pkgs=linux-image-6.8.0-163-generic=6.8.0-163.163,linux-modules-6.8.0-163-generic=6.8.0-163.163,linux-modules-extra-6.8.0-163-generic=6.8.0-163.163,initramfs-tools,kmod,ca-certificates,libasound2t64,libasound2-data,xvfb,xauth,python3,util-linux,libfreetype6,libxext6,libxfixes3,libxi6,libxrandr2,libxcursor1,libxrender1,libxinerama1,libgl1,libgnutls30t64,libwayland-client0,libxkbcommon0,libxkbregistry0,libavcodec60,libavformat60,libswscale7,libswresample4,libavutil58,fonts-dejavu-core
mmdebstrap --mode=unshare --format=tar --variant=minbase --architectures=amd64 \
    --skip=cleanup/apt/lists \
    --aptopt='Acquire::Retries "1"' --aptopt='Acquire::Check-Valid-Until "false"' \
    --aptopt='APT::Install-Recommends "false"' --aptopt='Acquire::AllowInsecureRepositories "false"' --aptopt='APT::Get::AllowUnauthenticated "false"' \
    --include="$pkgs" noble "$work/root.tar" \
    "deb [signed-by=$key] $archive noble main universe" \
    "deb [signed-by=$key] $archive noble-updates main universe" \
    "deb [signed-by=$key] $archive noble-security main universe" \
    >"$results/mmdebstrap.log" 2>&1
# Archive path ownership is not needed for initial kernel boot. Actual /dev nodes
# are created at runtime by the guest's devtmpfs, not forged in the staged image.
tar --extract --file=root.tar --directory=root --no-same-owner --exclude='./dev/*' --exclude='dev/*'
rm -f root.tar
# Bind the exact Release files consumed during apt's installation to independent
# signature witnesses. No mutable mirror or different snapshot is accepted.
for suite in noble noble-updates noble-security; do
    mapfile -t releases < <(find root/var/lib/apt/lists -maxdepth 1 -type f -name "*_dists_${suite}_InRelease")
    [[ "${#releases[@]}" == 1 ]]
    cmp "$results/$suite.InRelease" "${releases[0]}"
done
echo 'BOOTSTRAP_RELEASES_MATCH' >>"$results/signature.log"
find root/var/lib/apt/lists -mindepth 1 -maxdepth 1 -type f -delete
mkdir -p root/dev root/test root/results
# Remove network-resolver identity and disallow external network in guest.
rm -f root/etc/resolv.conf
: >root/etc/resolv.conf
cp "$source"/guest-init.sh root/guest-init.sh
chmod 755 root/guest-init.sh
mapfile -t kernels < <(find root/boot -maxdepth 1 -name 'vmlinuz-*-generic' -type f)
[[ "${#kernels[@]}" == 1 ]]
version=${kernels[0]##*/vmlinuz-}
[[ "$version" == 6.8.0-163-generic ]]
test -r "root/boot/initrd.img-$version"
printf '%s\n' "$version" >root/kernel-version
cp root/kernel-version "$results/"
find "root/lib/modules/$version" -name 'uhid.ko*' -type f | grep . >"$results/uhid-module-path.txt"
sha256sum "root/boot/vmlinuz-$version" "root/boot/initrd.img-$version" >"$results/kernel.sha256"
dpkg-query --admindir="$work/root/var/lib/dpkg" -W -f='${Package} ${Version}\n' | sort >"$results/guest-packages.txt"
# Compile on the hosted machine, using signed runner apt toolchain. Guest has no compiler.
gcc -std=gnu11 -Wall -Wextra -Werror -O2 "$source/fixture.c" -o root/test/fixture
for bits in 32; do
    if [[ "$bits" == 32 ]]; then target=i686-w64-mingw32; fmt=pei-i386
    else target=x86_64-w64-mingw32; fmt=pei-x86-64; fi
    "$target-gcc" -std=c11 -Wall -Wextra -Werror -O2 "$source/probe.c" -o "root/test/probe$bits.exe" -ldinput8 -ldxguid -lhid -luser32
    "$target-objdump" -f "root/test/probe$bits.exe" | grep -F "file format $fmt" >"$results/pe$bits-format.txt"
done
cp "$source/"{run.py,peers.py,native.py,selector.py,capture.py} root/test/
cp -a "$install" root/install68
# Verify essential loader and HID implementation bytes survived the image staging.
files=(bin/wine bin/wineserver lib/wine/x86_64-unix/winebus.so
       lib/wine/i386-windows/hid.dll lib/wine/x86_64-windows/hid.dll
       lib/wine/i386-windows/dinput.dll lib/wine/x86_64-windows/dinput.dll
       lib/wine/i386-windows/dinput8.dll lib/wine/x86_64-windows/dinput8.dll)
(cd "$install" && sha256sum "${files[@]}") >"$results/wine-source-bytes.sha256"
(cd root/install68 && sha256sum -c "$results/wine-source-bytes.sha256") >"$results/wine-staged-bytes.txt"
cp "$results/wine-source-bytes.sha256" root/test/wine-source-bytes.sha256
sha256sum root/test/{fixture,probe32.exe,run.py,peers.py,native.py,selector.py,capture.py} >"$results/observers.sha256"
# Ext4 via regular sparse file (no mount, no loop device or privileged node creation).
size_mib=$(du -sm root | cut -f1)
payload_mib=$(du -sm root/install68 | cut -f1)
host_free_mib=$(df -Pm "$work" | awk 'NR==2{print $4}')
[[ "$size_mib" =~ ^[0-9]+$ && "$payload_mib" =~ ^[0-9]+$ &&
   "$host_free_mib" =~ ^[0-9]+$ ]]
# One prefix at a time. Reserve at least 6 GiB or twice the installed payload
# plus 2 GiB (more than one case's measured prior footprint), whichever is
# greater. Sparse capacity is not physical free space: gate actual host space.
spare_mib=$((2*payload_mib+2048))
(( spare_mib >= 6144 )) || spare_mib=6144
physical_required_mib=$((size_mib+2*payload_mib+1024))
(( physical_required_mib >= size_mib+4096 )) || physical_required_mib=$((size_mib+4096))
printf 'root_mib=%s payload_mib=%s spare_mib=%s host_free_mib=%s host_required_mib=%s\n' \
    "$size_mib" "$payload_mib" "$spare_mib" "$host_free_mib" "$physical_required_mib" >"$results/disk-plan.txt"
(( host_free_mib >= physical_required_mib ))
truncate -s "$((size_mib+spare_mib))M" guest.img
mke2fs -q -F -t ext4 -E root_owner=0:0 -d root guest.img
cp "root/boot/vmlinuz-$version" kernel
cp "root/boot/initrd.img-$version" initrd
echo 'PROVISION_PASS' >"$results/provision.txt"
