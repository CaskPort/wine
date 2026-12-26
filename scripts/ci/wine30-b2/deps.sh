#!/usr/bin/env bash
set -euo pipefail
[[ "${RUNNER_ENVIRONMENT:-}" == github-hosted ]]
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
sudo apt-get install -y --no-install-recommends \
    xserver-xorg-core xserver-xorg-video-dummy fvwm xauth xinit x11-utils pulseaudio pulseaudio-utils
