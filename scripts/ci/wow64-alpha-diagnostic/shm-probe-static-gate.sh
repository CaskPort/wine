#!/usr/bin/env bash
# Read-only preflight AFTER same-repo artifact/source/digest verification.
# Do not run a fixture or launch Wine from this script.
set -euo pipefail
unverified() { printf 'SHM_PROBE_UNVERIFIED: %s\n' "$*" >&2; exit 2; }
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted ]] ||
    unverified "requires the approved GitHub-hosted diagnostic job"
[[ $# == 1 ]] || unverified "provide the already verified install root"
[[ $(uname -m) == x86_64 ]] || unverified "probe is defined only for an x86-64 host"
for tool in readelf nm objdump gdb; do
    command -v "$tool" >/dev/null || unverified "$tool unavailable"
done
install=$(realpath -- "$1") || unverified "invalid install root"
[[ "$install" != / && -d "$install/lib" ]] || unverified "invalid install root"
mapfile -d "" -t modules < <(find "$install/lib" -type f -path '*/x86_64-unix/winewayland.so' -print0)
(( ${#modules[@]} == 1 )) || unverified "exactly one native x86-64 Wine module required"
driver=${modules[0]}
export LC_ALL=C DEBUGINFOD_URLS=
headers=$(readelf -hW -- "$driver") || unverified "could not read ELF headers"
if ! grep -Eq 'Class:[[:space:]]+ELF64' <<<"$headers" ||
   ! grep -Eq 'Machine:[[:space:]]+Advanced Micro Devices X86-64' <<<"$headers" ||
   ! grep -Eq 'Data:.*little endian' <<<"$headers"; then
    unverified "unexpected ELF class/architecture/byte order"
fi
sections=$(readelf -SW -- "$driver") || unverified "could not read ELF sections"
if ! grep -Eq '[[:space:]]\.symtab[[:space:]]' <<<"$sections" ||
   ! grep -Eq '[[:space:]]\.(z?debug_info)[[:space:]]' <<<"$sections"; then
    unverified "native symbol table or local DWARF absent"
fi
symbols=$(nm --defined-only -- "$driver") || unverified "could not read symbol table"
for routine in set_window_surface_contents wayland_surface_attach_shm; do
    [[ $(awk -v s="$routine" '$NF == s && $(NF-1) ~ /^[Tt]$/ {++n} END {print n+0}' <<<"$symbols") == 1 ]] ||
        unverified "one native text symbol required for $routine"
done
callsite=$(objdump -d --disassemble=set_window_surface_contents -- "$driver") ||
    unverified "could not inspect native commit path"
grep -Eq 'call[q]?[[:space:]].*<wayland_surface_attach_shm(\+[^>]*)?>' <<<"$callsite" ||
    unverified "expected separate native attach call missing, ABI plan must be reviewed"
types=$(gdb -q -nx -nh -batch -iex 'set auto-load off' -iex 'set debuginfod enabled off' \
    -se "$driver" -ex 'ptype struct wayland_shm_buffer' -ex 'ptype struct wayland_surface' \
    -ex 'ptype HWND' -ex 'p sizeof(void *)' 2>&1) || unverified "native GDB types unavailable"
for field in width height format map_data map_size hwnd; do
    grep -Eq "[[:space:]*]${field};" <<<"$types" || unverified "missing native type member $field"
done
grep -Fxq "\$1 = 8" <<<"$types" || unverified "GDB native pointer size not verified"
printf 'SHM_PROBE_STATIC_READY (not a runtime result)\n'
