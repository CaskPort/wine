"""Project a single bounded sanitized result, never copy fixture JSON or raw logs."""
import json
import sys
from pathlib import Path


def project(doc, mode):
    expected = {
        "leaky": ("ffmpeg", "UNVERIFIED:no-proven-rtp-hold"),
        "no-resume": ("ffmpeg", "UNVERIFIED:no-proven-rtp-resume"),
        "none": ("wine", "STALL_AND_RECOVERY_OBSERVED"),
    }[mode]
    s = doc["summary"]
    if ((s["client"], s["verdict"]) != expected or s["fault"] != mode or
        s["transport"] != "TCP" or any(type(s[key]) is not int or s[key] != 1
            for key in ("clients", "plays", "media_instances", "rtp_ssrc_count"))):
        raise ValueError("not a same-flow witness")
    keys = ("pre_frames", "hold_ms", "held_rtp_min", "held_rtp_max",
            "recovery_rtp_count", "resume_frames", "guest_frames_after_rtp")
    if any(type(s[key]) is not int or not 0 <= s[key] <= 1000000 for key in keys):
        raise ValueError("noncanonical counters")
    pre, hold, lo, hi, resumed, frames, guest_frames = (s[key] for key in keys)
    if not (pre >= 4 and 5500 <= hold <= 6000 and 0 < lo <= hi <= resumed):
        raise ValueError("invalid observation bounds")
    if mode == "leaky" and not lo < hi:
        raise ValueError("no leaky-fault witness")
    if mode == "no-resume" and not (lo == hi == resumed and frames == 0 and guest_frames == 0):
        raise ValueError("no independent stalled-recovery witness")
    if mode == "none" and not (lo == hi < resumed and 4 <= guest_frames <= frames):
        raise ValueError("no decoded progress after resumed RTP")
    return (f"RTSP_STALL_CASE mode={mode} result={expected[1]} "
            f"hold_ms={hold} rtp_min={lo} rtp_max={hi} rtp_end={resumed} guest_frames={guest_frames}")


if __name__ == "__main__":
    try:
        source = Path(sys.argv[1])
        if source.stat().st_size > 300000:
            raise ValueError("overlarge evidence")
        print(project(json.loads(source.read_text(encoding="utf-8")), sys.argv[2]))
    except (KeyError, OSError, IndexError, TypeError, ValueError):
        sys.exit(2)
