FROM debian:trixie-slim
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends dbus-daemon dbus-bin xvfb python3 plasma-workspace qml6-module-qtquick-controls qml6-module-qtquick-layouts qml6-module-qtquick-window qml6-module-qtqml-workerscript systemd kwin-wayland xdg-desktop-portal-kde xdg-desktop-portal qt6-wayland libgl1-mesa-dri fonts-dejavu-core && setcap -r /usr/bin/kwin_wayland && useradd -m test
COPY target/release/caskport-wine-snapshot /usr/local/bin/snapshot
COPY tests/kde.sh /kde.sh
USER test
ENTRYPOINT ["dbus-run-session","--","bash","/kde.sh"]
