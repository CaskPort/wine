#!/usr/bin/env python3
"""Isolated, synthetic localhost RTSP stall witness; FFmpeg is the non-Wine client."""
import argparse
import collections
import dataclasses
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import threading
import time

import gi

gi.require_version("Gst", "1.0")
gi.require_version("GstRtsp", "1.0")
gi.require_version("GstRtspServer", "1.0")
from gi.repository import GLib, Gst, GstRtsp, GstRtspServer

from stall_oracle import Observation, confirm
from guest_protocol import GuestProtocol, MAX_RECORD, ProtocolError
from hosted_guest import HostedWine

PTS = re.compile(r'\[Parsed_showinfo_\d+ @ [^\]]+\].*?\bn:\s*\d+\s+pts:\s*(-?\d+)\s')
PIPE = (
    "( videotestsrc is-live=true pattern=ball ! "
    "video/x-raw,format=I420,width=160,height=96,framerate=10/1 ! "
    "x264enc tune=zerolatency speed-preset=ultrafast key-int-max=10 bframes=0 ! "
    "valve name=rtp_gate drop=false ! rtph264pay name=pay0 pt=96 config-interval=1 )"
)


class Experiment:
    def __init__(self, fault: str, guest: HostedWine | None = None):
        self.fault = fault
        self.guest = guest
        self.guest_protocol = GuestProtocol() if guest else None
        self.protocol_error = ""
        self.budget_ms = 55000 if guest else 22000
        self.lock = threading.Lock()
        self.rows = []
        self.read = collections.deque()
        self.ssrc = set()
        self.clients = 0
        self.plays = 0
        self.media_instances = 0
        self.rtp = 0
        self.gate = None
        self.fixture_failed = False
        self.finished = False
        self.phase = "baseline"
        self.arm_ms = self.stable_ms = self.pause_ms = self.resume_ms = self.paused_rtp = 0
        self.last_rtp = self.before_resume = None
        self.child = None
        self.reader = None
        self.end_reason = ""
        self.t0 = time.monotonic_ns()
        self.loop = GLib.MainLoop()

    def ms(self):
        return (time.monotonic_ns()-self.t0)//1_000_000

    def add(self, kind, value=None):
        with self.lock:
            if not self.finished:
                self.rows.append(Observation(self.ms(), kind, value))

    def _rtp(self, pad, info):
        del pad
        if info.type & Gst.PadProbeType.BUFFER:
            packets = [info.get_buffer()]
        else:
            group = info.get_buffer_list()
            packets = [group.get(i) for i in range(group.length())] if group else []
        with self.lock:
            for p in packets:
                if p is None or p.get_size() < 12:
                    self.fixture_failed = True
                    continue
                header = p.extract_dup(0, 12)
                if len(header) != 12 or header[0] >> 6 != 2 or header[1] & 0x7f != 96:
                    self.fixture_failed = True
                    continue
                self.rtp += 1
                self.ssrc.add(int.from_bytes(header[8:12], "big"))
        return Gst.PadProbeReturn.OK

    def _configure(self, factory, media):
        del factory
        root = media.get_element()
        gate = root.get_by_name("rtp_gate")
        pay = root.get_by_name("pay0")
        if gate is None or pay is None:
            self.fixture_failed = True
            return
        pad = pay.get_static_pad("src")
        if pad is None or not pad.add_probe(Gst.PadProbeType.BUFFER | Gst.PadProbeType.BUFFER_LIST, self._rtp):
            self.fixture_failed = True
            return
        with self.lock:
            self.media_instances += 1
            self.gate = gate

    def _connect(self, server, client):
        del server
        with self.lock:
            self.clients += 1
        client.connect("play-request", self._play)
        client.connect("closed", lambda *args: self.add("disconnect", 1))
        client.connect("teardown-request", lambda *args: self.add("teardown", 1))

    def _play(self, client, ctx):
        del client, ctx
        with self.lock:
            self.plays += 1
        self.add("play", 1)

    def _consume_decoded(self):
        assert self.child and self.child.stderr
        for line in self.child.stderr:
            match = PTS.search(line)
            if match:
                with self.lock:
                    self.read.append((self.ms(), int(match[1])))

    def _consume_guest(self):
        assert self.child and self.child.stdout and self.guest_protocol
        stream = self.child.stdout
        while line := stream.readline(MAX_RECORD+1):
            try:
                poll = self.guest_protocol.ingest(line)
            except ProtocolError as exc:
                with self.lock:
                    self.protocol_error = str(exc)
                return
            if not line.endswith("\n"):
                # Ignore an overlong unrelated line as a unit; never
                # interpret the middle of a raw log line as a typed record.
                while tail := stream.readline(MAX_RECORD+1):
                    if tail.endswith("\n"):
                        break
            if poll is not None:
                with self.lock:
                    self.read.append((self.ms(), poll.pts))

    def _advance(self, start, until, watermark=None):
        count = 0
        for row in self.rows:
            if row.kind == "pts" and row.value is not None and start <= row.ms <= until:
                if watermark is None or row.value > watermark:
                    count += 1
                    watermark = row.value
        return count, watermark

    def _guest_recovery(self, now):
        # Require payload to resume independently before accepting decoded
        # progress. Buffered frames already emitted by that point must not
        # count as recovery, even if their timestamps strictly advanced.
        first_rtp = next((r.ms for r in self.rows
                          if r.kind == "rtp" and self.resume_ms <= r.ms <= now and
                          r.value is not None and r.value > self.paused_rtp), None)
        if first_rtp is None:
            return None, 0
        _, at_rtp = self._advance(0, first_rtp, self.before_resume)
        after_count, _ = self._advance(first_rtp+1, now, at_rtp)
        return first_rtp, after_count

    def _finish(self, reason=""):
        if not reason:
            self.add("done", 1)
        self.end_reason = reason
        self.finished = True
        self.loop.quit()
        return GLib.SOURCE_REMOVE

    def _tick(self):
        now = self.ms()
        with self.lock:
            rtp = self.rtp
            gate = self.gate
            frames = list(self.read)
            self.read.clear()
            self.rows.append(Observation(now, "rtp", rtp))
            # FFmpeg native control uses a host heartbeat. Wine is
            # strictly different: only its actual completed polls count.
            if not frames and self.guest is None:
                self.rows.append(Observation(now, "pts", None))
            for ms, pts in frames:
                self.rows.append(Observation(ms, "pts", pts))
        if self.protocol_error:
            return self._finish(self.protocol_error)
        if self.fixture_failed or self.child.poll() is not None:
            self.add("error", 1)
            return self._finish("fixture_or_client_exit")
        if self.clients > 1 or self.plays > 1 or self.media_instances > 1 or len(self.ssrc) > 1:
            return self._finish("multiple_connections_or_sources")
        if now > self.budget_ms:
            return self._finish("overall_timeout")
        if self.phase == "baseline":
            count, _ = self._advance(0, now)
            if self.guest is not None and now > 30000:
                return self._finish("startup_guest_budget")
            if self.plays == 1 and count >= 4 and rtp > 0 and gate is not None:
                gate.set_property("drop", self.fault != "leaky")
                if gate.get_property("drop") != (self.fault != "leaky"):
                    return self._finish("valve_control_unavailable")
                self.phase = "settle"
                self.arm_ms = self.stable_ms = now
                self.last_rtp = rtp
        elif self.phase == "settle":
            if rtp != self.last_rtp:
                self.last_rtp, self.stable_ms = rtp, now
            if (self.fault == "leaky" and now-self.arm_ms >= 300) or now-self.stable_ms >= 300:
                self.phase = "hold"
                self.pause_ms, self.paused_rtp = now, rtp
                self.add("pause-ack", 1)
            elif now-self.arm_ms >= 1800:
                return self._finish("valve_never_held")
        elif self.phase == "hold" and now-self.pause_ms >= 5500:
            _, self.before_resume = self._advance(0, now)
            gate.set_property("drop", self.fault == "no-resume")
            if gate.get_property("drop") != (self.fault == "no-resume"):
                return self._finish("resume_control_unavailable")
            self.phase = "recover"
            self.resume_ms = now
            self.add("resume-ack", 1)
        elif self.phase == "recover":
            if self.guest is not None:
                _, count = self._guest_recovery(now)
            else:
                count, _ = self._advance(self.resume_ms+1, now, self.before_resume)
            if count >= 4 and rtp > self.paused_rtp:
                return self._finish()
            if now-self.resume_ms >= (8000 if self.guest else 5000):
                # A client can remain active without receiving pictures. Let
                # the separate oracle distinguish source silence from decode.
                return self._finish()
        return GLib.SOURCE_CONTINUE

    def run(self):
        Gst.init(None)
        server = GstRtspServer.RTSPServer.new()
        server.set_address("127.0.0.1")
        server.set_service("0")
        server.connect("client-connected", self._connect)
        factory = GstRtspServer.RTSPMediaFactory.new()
        factory.set_protocols(GstRtsp.RTSPLowerTrans.TCP)
        factory.set_launch(PIPE)
        factory.connect("media-configure", self._configure)
        server.get_mount_points().add_factory("/live", factory)
        server_id = server.attach(None)
        port = server.get_bound_port()
        if not server_id or not 1 <= port <= 65535:
            raise RuntimeError("loopback_server_unavailable")
        if self.guest is None:
            url = f"rtsp://127.0.0.1:{port}/live"
            cmd = ["ffmpeg","-nostdin","-hide_banner","-loglevel","info","-rtsp_transport","tcp",
                "-timeout","14000000","-analyzeduration","100000","-probesize","32768",
                "-i",url,"-map","0:v:0","-an","-threads","1","-vf","showinfo",
                "-fps_mode","passthrough","-f","null","-"]
            env = None
            out, err = subprocess.DEVNULL, subprocess.PIPE
            reader = self._consume_decoded
        else:
            cmd, env = self.guest.argv(port), self.guest.env
            out, err = subprocess.PIPE, subprocess.DEVNULL
            reader = self._consume_guest
        self.child = subprocess.Popen(cmd,env=env,stdin=subprocess.DEVNULL,stdout=out,stderr=err,
            start_new_session=True,text=True,encoding="utf-8",errors="replace")
        self.reader = threading.Thread(target=reader,daemon=True)
        self.reader.start()
        GLib.timeout_add(100, self._tick)
        try:
            self.loop.run()
        finally:
            self.finished = True
            if self.child.poll() is None:
                try:
                    os.killpg(self.child.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    self.child.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(self.child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    self.child.wait(timeout=2)
            GLib.source_remove(server_id)
            self.reader.join(timeout=1)
        self.rows.sort(key=lambda e: e.ms)

    def describe(self):
        verdict = "UNVERIFIED:"+self.end_reason if self.end_reason else confirm(self.rows)
        if verdict == "STALL_AND_RECOVERY_OBSERVED" and (
            self.clients != 1 or self.plays != 1 or self.media_instances != 1 or len(self.ssrc) != 1
        ):
            verdict = "UNVERIFIED:flow-identity"
        rtp_resume_ms, guest_resume_frames = self._guest_recovery(self.rows[-1].ms) if (
            self.guest is not None and self.resume_ms and self.rows
        ) else (None, 0)
        if verdict == "STALL_AND_RECOVERY_OBSERVED" and self.guest is not None and guest_resume_frames < 4:
            verdict = "UNVERIFIED:guest-no-decoded-resume-after-rtp"
        phase_rows = [r for r in self.rows if r.kind == "pts" and r.value is not None]
        paused = [r.value for r in self.rows if r.kind == "rtp" and self.pause_ms <= r.ms < self.resume_ms]
        last = max((r.ms for r in phase_rows if r.ms < self.resume_ms),default=0)
        return dict(client="wine" if self.guest else "ffmpeg",transport="TCP", clients=self.clients, plays=self.plays,
            media_instances=self.media_instances, rtp_ssrc_count=len(self.ssrc), fault=self.fault,
            pre_frames=sum(r.ms<self.pause_ms for r in phase_rows),
            held_rtp_min=min(paused,default=None), held_rtp_max=max(paused,default=None),
            recovery_rtp_count=self.rtp, hold_ms=max(0,self.resume_ms-self.pause_ms),
            last_decode_to_resume_ms=max(0,self.resume_ms-last),
            resume_frames=sum(r.ms>self.resume_ms for r in phase_rows),
            guest_frames_after_rtp=guest_resume_frames, guest_rtp_resume_ms=rtp_resume_ms, verdict=verdict)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fault", choices=["none","leaky","no-resume"], default="none")
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--guest-install", type=Path)
    parser.add_argument("--guest-probe", type=Path)
    args = parser.parse_args()
    if bool(args.guest_install) != bool(args.guest_probe):
        parser.error("--guest-install and --guest-probe must both be specified")
    if args.evidence.exists():
        parser.error("evidence path must be unused")
    guest = None
    setup_reason = None
    drained = True
    try:
        if args.guest_install is not None:
            guest = HostedWine(args.guest_install,args.guest_probe)
            guest.prepare()
        exp = Experiment(args.fault, guest)
        # Kernel-enforced guest wall clock; independent of a wedged GLib
        # callback. The hosted wrapper owns a dedicated PID namespace and
        # thereby also tears down children if this default signal fires.
        if guest is not None:
            signal.signal(signal.SIGALRM, signal.SIG_DFL)
            signal.setitimer(signal.ITIMER_REAL, 59)
        try:
            exp.run()
        finally:
            if guest is not None:
                signal.setitimer(signal.ITIMER_REAL, 0)
        result = exp.describe()
    except (OSError, RuntimeError, ValueError) as err:
        # Only our fixed setup errors are safe to project.
        known = {"hosted-runner-required", "runner-temp-unavailable", "package-or-probe-outside-runner-temp",
                 "verified-payload-or-host-tool-unavailable", "owned-prefix-boot-unverified",
                 "invalid-guest-launch-state", "loopback_server_unavailable"}
        setup_reason = str(err) if str(err) in known else "host-setup-or-launch"
    finally:
        if guest is not None:
            drained = guest.close()
    if not drained or setup_reason is not None:
        reason = "owned-prefix-drain" if not drained else setup_reason
        print(json.dumps({"verdict":"UNVERIFIED:"+reason},sort_keys=True))
        return 2
    data = dict(summary=result, rows=[dataclasses.asdict(row) for row in exp.rows])
    with args.evidence.open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    print(json.dumps(result,sort_keys=True))
    expected = {"none":"STALL_AND_RECOVERY_OBSERVED",
                "leaky":"UNVERIFIED:no-proven-rtp-hold",
                "no-resume":"UNVERIFIED:no-proven-rtp-resume"}[args.fault]
    return 0 if result["verdict"] == expected else 2


if __name__ == "__main__":
    raise SystemExit(main())
