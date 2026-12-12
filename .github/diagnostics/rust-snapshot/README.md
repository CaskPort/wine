# CaskPort Wine Snapshot • diagnostic build

Desktop capture starts OFF. Linux x86-64, non-root, Rust 1.87, Cargo.lock.
From the directory containing this file run

    cargo build --release --locked
    cp=./target/release/caskport-wine-snapshot
    "$cp"

Use a trusted extracted CaskPort diagnostic Wine runtime with bin/wine,
bin/wineserver and lib/wine. The tests use GitHub artifact 16627295904
from CaskPort/wine, verified by the workflow. Wine is separate. Do not
point RUNTIME at your home, a prefix or a directory containing private
data, mounts or sockets. Set RUNTIME and EXE to absolute paths. Use a
user-owned regular .exe without group or world write permission.

## Private desktop (mode 2)

Requires a trusted local Docker engine at /var/run/docker.sock, /usr/bin/docker,
a host X11 or XWayland session with space for 1280×720 plus window decorations,
and /usr/bin/python3 with python3-tk. Docker daemon access is privileged.
Do not run the launcher under sudo.

    docker build -t caskport-isolated:60 - < tests/Dockerfile
    "$cp" desktop "$RUNTIME" "$EXE"

Click inside the viewer to direct mouse and basic keyboard events to the
private desktop. Close to end the session. Start-up includes wineboot.
Only the selected standalone EXE is copied in, with optional trailing arguments.
There is no installer directory, shared prefix, clipboard, file transfer,
audio, network or persistent save. All Windows programs in that session
can see its Xvfb desktop. The host display and session bus are never mounted.
The embedded Python adapters exchange raw fixed-size RGB and numeric events.
Use isolated instead of desktop for a headless console test. Treat the
container as a compatibility boundary, not a hardened malware sandbox.

## Host Wayland session (modes 1 and 3)

Use trusted programs only. These modes run Wine as your user. The helper
restricts delivery of its frame, not filesystem access by same-user software.
Use a dedicated initialized wow64 PREFIX with Z: mapping / and native
Wayland Wine. For a fresh prefix set PREFIX to a new absolute path and run

    env -u DISPLAY WINEARCH=wow64 WINEPREFIX="$PREFIX" WINE_GRAPHICS_DRIVER=wayland WINELOADER="$RUNTIME/bin/wine" WINESERVER="$RUNTIME/bin/wineserver" "$RUNTIME/bin/wine" wineboot -u

For ordinary launch without a helper frame use

    "$cp" launch "$RUNTIME" "$PREFIX" "$EXE"

Install the binary at its final fixed location before registering. Run
install-identity once, then check. Both commands take no screenshot.

    "$cp" install-identity
    "$cp" check
    "$cp" enroll "$EXE"

Verify the path and SHA-256 before typing YES. A changed path or hash
requires fresh enrollment. To revoke, stop the helper and remove the
corresponding record from ${XDG_CONFIG_HOME:-$HOME/.config}/io.github.CaskPort.WineSnapshotRust/
(filename is SHA-256 of the canonical path without a trailing newline).
The desktop entry lives in ${XDG_DATA_HOME:-$HOME/.local/share}/applications/io.github.CaskPort.WineSnapshotRust.desktop.
Remove that entry before moving the binary and installing the identity again.

Use a single display and set W and H to the full screenshot pixel dimensions.
Require a working host portal Registry and Screenshot v2 or later. Stop
if the consent dialog does not identify CaskPort Wine Snapshot. KDE may
save PNGs on disk. Review saved files and portal permissions separately.

    env -u DISPLAY WINE_GRAPHICS_DRIVER=wayland "$cp" snapshot "$RUNTIME" "$PREFIX" "$EXE" "$W" "$H"

CAPTURE requests one pre-launch frame. The direct child has 25 seconds
to consume it. Capture failure falls back to normal launch. A sealed
EXE via Z:\proc may break programs requiring sibling files or a fixed name.

    env -u DISPLAY WINE_GRAPHICS_DRIVER=wayland "$cp" compat "$RUNTIME" "$PREFIX" "$EXE" "$W" "$H"

Nonrecommended. Type COMPAT in the foreground terminal to enter. Each
c plus Enter asks the Screenshot portal once. No ScreenCast. Wait at
least 1.1 seconds after each result. The next matching direct-child
copy has two seconds to take the frame. q plus Enter stops requests,
as do terminal foreground loss and 120-second expiry. The application
can continue. Terminal foreground does not verify compositor window focus.
A pending OS dialog or saved file may outlive cancellation.

Real KDE identity, consent and capture and Picasa compatibility are
unverified. Do not infer these from synthetic fixture results.
