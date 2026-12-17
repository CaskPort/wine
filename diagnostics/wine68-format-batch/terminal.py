"""Additional checks on the complete trace and actual sink callbacks of #67."""
import re
import sys
from pathlib import Path

from verify import FRESH, INPUT, check

# From job 150515508217, artifact 16601615170, graph.log. Its 49 outputs
# stopped at ID 48, with 47 and 48 both at 24200000. These are *input* sizes.
SIZES = [1931, 697, 670, 325, 1083, 494, 671, 326, 1291, 511, 1979, 526, 943,
         482, 669, 325, 1706, 550, 670, 326, 1979, 644, 670, 325, 1293, 2378,
         635, 321, 845, 441, 1856, 425, 1694, 458, 607, 322, 969, 445, 606,
         322, 1802, 531, 607, 321, 857, 442, 606, 326, 1399, 453]
TIMES = [5000000 + i * 400000 for i in range(50)]
EVENT = re.compile(r"\btrace:dmo:(transform_drain|feed_mpeg1_decoder)\s+"
                   r"transform (?:0x)?([0-9a-fA-F]+)(.*)$")
FRAME = re.compile(r"QUARTZ_FRAME index=(\d+) id=(\d+) pts=(-?\d+) end=(-?\d+)")


def verify_terminal(stdout, trace):
    lines = trace.splitlines()
    videos = [int(m[1], 16) for line in lines if (m := FRESH.search(line))
              and m[2] == "mpeg1video"]
    check(len(videos) == 1 and videos[0] != 0, "expected_one_mpeg1_transform")
    video = videos[0]
    inputs, events = [], []
    for line in lines:
        m = INPUT.search(line)
        if m and int(m[1], 16) == video:
            check(not events, "input_after_drain")
            inputs.append((int(m[2]), int(m[3])))
        m = EVENT.search(line)
        if m and int(m[2], 16) == video:
            events.append("drain" if m[1] == "transform_drain" else m[3].strip())
    print("MPEG1_TERMINAL", events)
    check(inputs == list(zip(SIZES, TIMES)), "different_source_packets_or_pts")
    check(events == ["drain", "MPEG-1 parser EOF size 453",
                     "MPEG-1 packet accepted size 453 pts 24600000 dts 24600000",
                     "MPEG-1 parser EOF size 0", "MPEG-1 decoder drain accepted"],
          "wrong_terminal_order_or_metadata")
    rows = [tuple(map(int, m.groups())) for line in stdout.splitlines()
            if (m := FRAME.fullmatch(line))]
    # This deterministic fixture has no B pictures. Compare all sample times
    # against input, including the newly delivered frame, without interpolation.
    check(rows == [(i, i, pts, pts + 400000) for i, pts in enumerate(TIMES)],
          "sink_id_or_timestamp_mismatch")
    print("MPEG1_TERMINAL_OK ids=0..49 start=5000000 end=25000000 duplicate_pts=0")


if __name__ == "__main__":
    verify_terminal(*(Path(p).read_text(errors="replace") for p in sys.argv[1:]))
