"""Explicit GitHub-hosted launcher for a caller-verified Wine package."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


class HostedWine:
    def __init__(self, install: Path, probe: Path):
        if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
            raise ValueError("hosted-runner-required")
        temp = os.environ.get("RUNNER_TEMP", "")
        if not temp:
            raise ValueError("runner-temp-unavailable")
        self.root = Path(temp).resolve()
        self.install, self.probe = install.resolve(), probe.resolve()
        if any(path == self.root or not path.is_relative_to(self.root)
               for path in (self.install, self.probe)):
            raise ValueError("package-or-probe-outside-runner-temp")
        self.wine, self.server = self.install/"bin/wine", self.install/"bin/wineserver"
        if (not all(p.is_file() and p.resolve().is_relative_to(self.root) and os.access(p, os.X_OK)
                    for p in (self.wine, self.server)) or
                self.probe.suffix.lower() != ".exe" or not self.probe.is_file() or
                not shutil.which("xvfb-run") or not shutil.which("timeout")):
            raise ValueError("verified-payload-or-host-tool-unavailable")
        self.work = None
        self.env = {k:v for k,v in os.environ.items()
                    if k not in {"DISPLAY", "XAUTHORITY", "WAYLAND_DISPLAY", "WAYLAND_SOCKET", "WINEARCH",
                                 "WINEPREFIX", "WINELOADER", "WINESERVER", "WINEDLLPATH",
                                 "GH_TOKEN", "GITHUB_TOKEN", "http_proxy", "https_proxy", "all_proxy",
                                 "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"}}
        self.env.update(WINEDEBUG="-all", WINEDLLOVERRIDES="mscoree,mshtml=",
                        WINESERVER=str(self.server), NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")

    def prepare(self):
        self.work = tempfile.TemporaryDirectory(dir=self.root,prefix="rtsp-stall-guest.")
        self.env["WINEPREFIX"] = str(Path(self.work.name)/"prefix")
        cmd = ["timeout","--kill-after=3s","40s","xvfb-run","-a",str(self.wine),"wineboot","-u"]
        r = subprocess.run(cmd,env=self.env,stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
        if r.returncode:
            raise RuntimeError("owned-prefix-boot-unverified")

    def argv(self, port):
        if self.work is None or not 1 <= port <= 65535:
            raise RuntimeError("invalid-guest-launch-state")
        return ["xvfb-run","-a",str(self.wine),str(self.probe),"stall-live",
                f"rtspt://127.0.0.1:{port}/live"]

    def close(self):
        if self.work is None:
            return True
        drained = False
        try:
            for flag in ("-k","-w"):
                result = subprocess.run(["timeout","--kill-after=1s","5s",str(self.server),flag],
                    env=self.env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,check=False)
                if flag == "-w":
                    drained = result.returncode == 0
        except OSError:
            drained = False
        try:
            self.work.cleanup()
        except OSError:
            drained = False
        return drained
