"""Offline oracle draft. It neither produces nor collects live evidence.

Input rows are trusted projected test-fixture observations with one host
monotonic clock. pts is None for a completed poll with no decoded frame.
rtp is a cumulative counter on the test payloader's outgoing RTP pad.
Only fixed event names and integers are collected by the future fixture.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Observation:
    ms: int
    kind: str
    value: int | None = None


def confirm(rows: list[Observation]) -> str:
    def points(kind, start, end):
        return [row for row in rows if row.kind == kind and start <= row.ms < end]

    def increasing(ticks, watermark=None):
        count = 0
        last_advance = ticks[0].ms if ticks else -1
        for row in ticks:
            if row.value is not None and (watermark is None or row.value > watermark):
                watermark = row.value
                last_advance = row.ms
                count += 1
        return count, watermark, last_advance

    def continuous(events, start, end, max_gap=500):
        times = [start] + [event.ms for event in events] + [end]
        return len(events) >= 8 and all(0 <= y - x <= max_gap for x, y in zip(times, times[1:]))

    if not rows or any(a.ms > b.ms for a, b in zip(rows, rows[1:])):
        return "UNVERIFIED:clock-order"
    if any(row.kind not in {"play", "disconnect", "teardown", "error", "rtp", "pts",
                            "pause-ack", "resume-ack", "done"} for row in rows):
        return "UNVERIFIED:unknown-event"
    expected = {key: [row for row in rows if row.kind == key]
                for key in ("play", "pause-ack", "resume-ack", "done")}
    if any(len(items) != 1 for items in expected.values()):
        return "UNVERIFIED:single-session-and-controls"
    play, pause, resume, done = (expected[key][0] for key in ("play", "pause-ack", "resume-ack", "done"))
    if not play.ms < pause.ms < resume.ms < done.ms <= resume.ms + 8000:
        return "UNVERIFIED:window-order"
    if not 4500 <= resume.ms - pause.ms <= 7500:
        return "UNVERIFIED:pause-bound"
    if play.value != 1 or pause.value != 1 or resume.value != 1 or done.value != 1:
        return "UNVERIFIED:session-identity"
    if any(row.kind in {"error", "teardown", "disconnect"} and row.ms <= done.ms
           for row in rows):
        return "UNVERIFIED:interrupted-session"

    rtp_pre = points("rtp", play.ms, pause.ms)
    ticks_pre = points("pts", play.ms, pause.ms)
    n_pre, maximum, _ = increasing(ticks_pre)
    if n_pre < 4 or not rtp_pre or rtp_pre[-1].value is None or rtp_pre[-1].value <= 0:
        return "UNVERIFIED:no-active-baseline"

    rtp_pause = points("rtp", pause.ms, resume.ms)
    if not continuous(rtp_pause, pause.ms, resume.ms) or len({row.value for row in rtp_pause}) != 1:
        return "UNVERIFIED:no-proven-rtp-hold"
    if rtp_pause[-1].value is None or rtp_pause[-1].value < rtp_pre[-1].value:
        return "UNVERIFIED:counter-reset"

    ticks_pause = points("pts", pause.ms, resume.ms)
    if not continuous(ticks_pause, pause.ms, resume.ms):
        return "UNVERIFIED:probe-not-polling"
    _, maximum, last_change = increasing(ticks_pause, maximum)
    quiet_from = max(pause.ms + 2000, last_change)
    if resume.ms - quiet_from < 2000:
        return "UNVERIFIED:no-drained-presentation-stall"

    rtp_after = points("rtp", resume.ms, done.ms+1)
    if not rtp_after or any(row.value is None for row in rtp_after) or \
            any(b.value < a.value for a, b in zip(rtp_after, rtp_after[1:])) or \
            rtp_after[-1].value <= rtp_pause[-1].value:
        return "UNVERIFIED:no-proven-rtp-resume"
    n_after, _, _ = increasing(points("pts", resume.ms, done.ms+1), maximum)
    if n_after < 4:
        return "UNVERIFIED:no-decoded-resume-before-deadline"
    return "STALL_AND_RECOVERY_OBSERVED"
