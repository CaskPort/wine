"""Bounded RTSP Wine guest witness protocol. No processes or networking."""
from dataclasses import dataclass
import re

READY = "RTSP_GUEST_READY v=1 instance=1 play=1 live=1 startup_waiting=0"
TICK = re.compile(r"RTSP_GUEST_TICK seq=([1-9][0-9]{0,2}) ms=(0|[1-9][0-9]{0,4})"
                  r" status=(sample|empty) pts=(none|0|-?[1-9][0-9]{0,18})", re.ASCII)
ERROR = re.compile(r"RTSP_GUEST_ERROR stage=(media|deadline|poll|startup|arguments|setup|source|source-characteristics|play)", re.ASCII)
MAX_RECORD = 100
MAX_MS = 55000
MAX_SEQ = 700
MAX_POLL_GAP = 500


class ProtocolError(ValueError):
    pass


@dataclass(frozen=True)
class Poll:
    seq: int
    elapsed_ms: int
    pts: int | None


class GuestProtocol:
    def __init__(self):
        self.ready = False
        self.last = None
        self.last_sample = None

    def ingest(self, line: str) -> Poll | None:
        # Other Wine stdout is not evidence. Raw stderr is never projected.
        if not line.startswith("RTSP_GUEST_"):
            return None
        if len(line) > MAX_RECORD or not line.endswith("\n"):
            raise ProtocolError("malformed-record")
        text = line.removesuffix("\n").removesuffix("\r")
        if text == READY:
            if self.ready:
                raise ProtocolError("duplicate-ready")
            self.ready = True
            return None
        err = ERROR.fullmatch(text)
        if err:
            raise ProtocolError("guest-" + err[1])
        record = TICK.fullmatch(text)
        if not self.ready or not record:
            raise ProtocolError("invalid-tick")
        seq, elapsed = int(record[1]), int(record[2])
        if seq > MAX_SEQ or elapsed >= MAX_MS:
            raise ProtocolError("guest-budget")
        if self.last:
            if seq != self.last.seq + 1 or not 0 < elapsed-self.last.elapsed_ms <= MAX_POLL_GAP:
                raise ProtocolError("noncontinuous-guest-poll")
        elif seq != 1:
            raise ProtocolError("missing-first-guest-poll")
        sample = record[3] == "sample"
        if sample == (record[4] == "none"):
            raise ProtocolError("status-pts-inconsistent")
        pts = int(record[4]) if sample else None
        if pts is not None:
            if not -(1 << 63) < pts < (1 << 63):
                raise ProtocolError("invalid-sample-timestamp")
            # Repeated PTS is a completed poll, not frame advancement.
            if self.last_sample is not None and pts < self.last_sample:
                raise ProtocolError("timestamp-epoch-reset")
            self.last_sample = pts
        self.last = Poll(seq, elapsed, pts)
        return self.last
