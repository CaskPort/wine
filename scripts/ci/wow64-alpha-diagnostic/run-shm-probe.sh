#!/usr/bin/env bash
# Optional CI-only #47 probe. Must run after the existing outputs are captured.
set -euo pipefail
unverified() { echo "SHM_PROBE_UNVERIFIED: $*" >&2; exit 2; }
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted &&
   "${CASK_RUN_SHM_PROBE:-}" == true ]] || unverified "not the opted-in hosted diagnostic"
[[ $# == 3 ]] || unverified "need the verified install, exact fixture and log directory"
install=$(realpath -- "$1")
exe=$(realpath -- "$2")
logs=$(realpath -- "$3")
here=$(dirname -- "$0")
[[ "$install" == "$RUNNER_TEMP/alpha-install" && "$exe" == "$RUNNER_TEMP/alpha.exe" &&
   "$logs" == "$RUNNER_TEMP/alpha-logs" ]] || unverified "unexpected fixture or install"
[[ "${WAYLAND_DISPLAY:-}" == cask-alpha-native &&
   -S "${XDG_RUNTIME_DIR:?}/$WAYLAND_DISPLAY" ]] || unverified "no controlled Weston socket"
if ! grep -Fxq 'run=48449327430' "$logs/verified-artifact.txt" ||
   ! grep -Fxq 'head=0a337266eab4f0e8a10897b9e338d68cafc3a9c1' "$logs/verified-artifact.txt" ||
   ! grep -Fxq 'artifact=16358861828' "$logs/verified-artifact.txt" ||
   ! grep -Fxq 'digest=sha256:a0778120841cdd03c91869d33e9a6cd1c744aac78b0e2f6b8af42a35976f6c34' \
        "$logs/verified-artifact.txt"; then
    unverified "not the reviewed fixture artifact"
fi
if ! bash "$here/shm-probe-static-gate.sh" "$install" >"$logs/shm-probe-preflight.log" 2>&1; then
    unverified "native symbols, DWARF or caller preflight did not pass"
fi
native_loader=$(realpath -- "$install/bin/wine")
elf=$(readelf -hW -- "$native_loader") || unverified "Wine launcher is not a native ELF"
if ! grep -Eq 'Class:[[:space:]]+ELF64' <<<"$elf" ||
   ! grep -Eq 'Machine:[[:space:]]+Advanced Micro Devices X86-64' <<<"$elf"; then
    unverified "Wine launcher is not a native x86-64 executable"
fi
CASK_PROBE_MODULE=$(find "$install/lib" -type f -path '*/x86_64-unix/winewayland.so' -print -quit)
[[ -n "$CASK_PROBE_MODULE" ]] || unverified "native Wine module missing after preflight"
probe=$(mktemp -d "$XDG_RUNTIME_DIR/shm-fixture.XXXXXX")
export CASK_PROBE_MODULE CASK_SHM_PROBE_HANDSHAKE="$probe/fixture-hwnd"
export CASK_SHM_PROBE_PY="$here/gdb-wayland-shm.py"
# Inherit this isolated prefix to retain its explicit Graphics=wayland setting.
# Do not attach to any pre-existing processor, enable debug perms or collect GDB's raw output.
trap 'rm -rf -- "$probe"' EXIT
rc=0
timeout --kill-after=2s 20s env -u DISPLAY -u XAUTHORITY -u WAYLAND_SOCKET \
    DEBUGINFOD_URLS= WINEDEBUG=-all WAYLAND_DEBUG=client \
    gdb -q -nx -nh -batch -return-child-result \
      -iex 'set auto-load off' -iex 'set debuginfod enabled off' \
      -ex 'set interactive-mode off' -ex 'set disable-randomization off' \
      -ex 'set startup-with-shell off' -ex 'set detach-on-fork on' \
      -ex 'set follow-fork-mode parent' -ex 'set follow-exec-mode same' \
      -ex 'python import os, runpy; runpy.run_path(os.environ["CASK_SHM_PROBE_PY"])["install_probe"]()' \
      -ex run --args "$native_loader" "$exe" --plain-framed-shm-probe 2>&1 |
    awk '
      /^SHM_PROBE_ATTACHED mode=fixture-local$/ {print; next}
      /^SHM_PROBE_COUNTS sample=[1-8] width=[0-9]+ height=[0-9]+ format=[01] rgb=[0-9]+,[0-9]+,[0-9]+ opaque=(NA|[0-9]+,[0-9]+,[0-9]+) zero_alpha=(NA|[0-9]+)$/ {print; next}
      /^\[[[:space:]0-9.]+\]/ &&
        /xdg_wm_base@[0-9]+\.get_xdg_surface\(|xdg_surface@[0-9]+\.(get_toplevel|configure|ack_configure|set_window_geometry)\(|xdg_toplevel@[0-9]+\.set_title\("Cask plain opaque control"\)|wl_shm_pool@[0-9]+\.create_buffer\(|wl_surface@[0-9]+\.(attach|damage_buffer|commit)\(/ && 
        !/0x[0-9a-fA-F]/ {print}' >"$logs/shm-probe-events.log" || rc=$?
(( rc == 0 )) || unverified "could not observe the original Wine loader under GDB"
grep -q '^SHM_PROBE_COUNTS ' "$logs/shm-probe-events.log" ||
    unverified "no qualifying fixture-native real-content attach was sampled"
echo 'SHM_PROBE_SAMPLED (diagnostic only; confirm corresponding target commit; no alpha verdict)'
