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
kwin_wayland --virtual --width 1280 --height 720 --no-lockscreen --socket "$WAYLAND_DISPLAY" &
for i in {1..100}; do test ! -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" || break; sleep .1; done
test -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
dbus-update-activation-environment WAYLAND_DISPLAY XDG_RUNTIME_DIR XDG_CURRENT_DESKTOP XDG_SESSION_TYPE QT_QPA_PLATFORM HOME
/usr/libexec/xdg-desktop-portal --replace -v > /tmp/portal.log 2>&1 &
sleep 5
/usr/local/bin/snapshot check || { tail -50 /tmp/portal.log; exit 1; }
busctl --user list | grep org.freedesktop.impl.portal.desktop.kde
