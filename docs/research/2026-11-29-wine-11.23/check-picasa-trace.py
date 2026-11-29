#!/usr/bin/env python3
"""Check the isolated guest's real Picasa input path, not the QEMU exit code."""
import argparse
import json
import re
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("directory", type=Path)
args = ap.parse_args()
root = args.directory
timeline = (root / "timeline").read_text()
raw = (root / "xi2.log").read_text().splitlines()

def entries(path):
    if not path.is_file():
        return []
    ans = []
    for line in path.read_text(errors="replace").splitlines():
        m = re.match(r"\s*(\d+\.\d+):", line)
        if m:
            ans.append((float(m[1]), line))
    return ans

normal = entries(root / "picasa.log")
selected = entries(root / "picasa-select.log")
events = []
for block in re.split(r"\n(?=20\d\d-)", timeline):
    tag = re.search(r"^20\d\d-\S+ ([\w-]+) button=(\d+)$", block, re.M)
    if not tag:
        continue
    t = re.search(r"^(\d+\.\d+) \d+\.\d+\s*$", block, re.M)
    before = re.search(r"^xi2_lines_before=(\d+)$", block, re.M)
    after = re.search(r"^xi2_lines_after=(\d+)$", block, re.M)
    kind = re.search(r"^  Class: (\w+)$", block, re.M)
    xid = re.search(r"^WINDOW=(\d+)$", block, re.M)
    btn = tag[2]
    pair = bool(before and after and [line.split()[0] for line in raw[int(before[1]):int(after[1])]
                                     if f"detail={btn} " in line] == ["press", "release"])
    events.append(dict(tag=tag[1], button=int(btn), uptime=float(t[1]) if t else None,
                       raw_pair=pair, pointer_class=kind[1] if kind else None,
                       pointer_xid=hex(int(xid[1])) if xid else None))

for n, event in enumerate(events):
    start = event["uptime"]
    if start is None:
        continue
    end = events[n+1]["uptime"] if n+1 < len(events) else start + 5
    candidates = selected if event["tag"].startswith("control-") else normal
    lines = [l for t,l in candidates if start - .03 <= t < end - .03]
    event["wine_presses"] = [l for l in lines if "ButtonPress for hwnd/window" in l]
    event["opens_menu"] = any("NtUserTrackPopupMenuEx hmenu" in l for l in lines)
    event["dismisses_outside"] = any("menu_button_down" in l and "pt_menu=(nil)" in l for l in lines)
    event["press_inside_menu"] = any(re.search(r"menu_button_down.*pt_menu=0x", l) for l in lines)
print(json.dumps(events, indent=2))
