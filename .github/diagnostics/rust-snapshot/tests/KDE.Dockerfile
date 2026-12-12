FROM debian:trixie-slim
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends dbus-daemon dbus-bin python3 systemd kwin-wayland xdg-desktop-portal-kde xdg-desktop-portal qt6-wayland libgl1-mesa-dri fonts-dejavu-core && setcap -r /usr/bin/kwin_wayland && useradd -m test
COPY target/release/caskport-wine-snapshot /usr/local/bin/snapshot
COPY tests/kde.sh /kde.sh
USER test
ENTRYPOINT ["dbus-run-session","--","bash","/kde.sh"]
