#!/bin/bash
# Run only in the private diagnostic image, without a host bus or desktop.
set -eu
test "$(id -u)" != 0
test -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}"
export HOME=/home/test XDG_RUNTIME_DIR=/tmp/xdg XDG_CURRENT_DESKTOP=KDE
export XDG_SESSION_TYPE=wayland WAYLAND_DISPLAY=wayland-50
export QT_QPA_PLATFORM=wayland LIBGL_ALWAYS_SOFTWARE=1
mkdir -m700 "$XDG_RUNTIME_DIR"
/usr/local/bin/snapshot install-identity
mkdir -p -m1777 /tmp/.X11-unix
Xvfb :91 -screen 0 1440x900x24 -nolisten tcp -noreset &
sleep 1
DISPLAY=:91 KWIN_COMPOSE=O2 kwin_wayland --x11-display :91 --width 1280 --height 720 --no-lockscreen --socket "$WAYLAND_DISPLAY" &
for i in {1..100}; do test ! -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" || break; sleep .1; done
test -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
dbus-update-activation-environment WAYLAND_DISPLAY XDG_RUNTIME_DIR XDG_CURRENT_DESKTOP XDG_SESSION_TYPE QT_QPA_PLATFORM HOME
/usr/libexec/xdg-desktop-portal --replace -v > /tmp/portal.log 2>&1 &
sleep 5
/usr/local/bin/snapshot check || { tail -50 /tmp/portal.log; exit 1; }
busctl --user list | grep -E "org.kde.KWin|org.freedesktop.impl.portal.desktop.kde"
# Capture test stops at the consent request. No approval or user files.
dbus-monitor --session "type='method_call',interface='org.freedesktop.impl.portal.Screenshot',member='Screenshot'" > /tmp/consent &
monitor=$!
sleep .5
cd /home/test
python3 - <<'PY'
import os,pty,select,time,signal,pathlib
for folder in ['runtime/bin','prefix']: os.makedirs(folder)
for f in ['runtime/bin/wine','runtime/bin/wineserver','prefix/system.reg']: pathlib.Path(f).touch()
pathlib.Path('demo.exe').write_bytes(b'MZ'+bytes(4094))
for op,args,question,answer in [('enroll',['demo.exe'],b'YES',b'YES'),('snapshot',['runtime','prefix','demo.exe','1280','720'],b'CAPTURE',b'CAPTURE')]:
    pid,fd=pty.fork()
    if not pid:
        os.execv('/usr/local/bin/snapshot',['snapshot',op,*args])
    try:
        msg=b''
        while question not in msg:
            assert select.select([fd],[],[],8)[0]
            msg+=os.read(fd,4096)
        os.write(fd,answer+b'\n')
        if op=='snapshot':
            for _ in range(100):
                if 'io.github.CaskPort.WineSnapshotRust' in pathlib.Path('/tmp/consent').read_text(): break
                time.sleep(.1)
            time.sleep(3)
            if os.waitpid(pid,os.WNOHANG)!=(0,0):
                print(os.read(fd,4096))
                print(pathlib.Path("/tmp/consent").read_text())
                raise RuntimeError("early termination")
            os.kill(pid,signal.SIGINT)
        os.waitpid(pid,0)
    finally:
        os.close(fd)
PY
kill "$monitor" || true
grep -E 'Screenshot|CaskPort' /tmp/consent || { tail -30 /tmp/portal.log; exit 1; }
grep -F 'io.github.CaskPort.WineSnapshotRust' /tmp/consent
! grep -q 'A backend call failed' /tmp/portal.log
