"""Private evidence of an active PE64 plain window; not an alpha oracle."""
from pathlib import Path
import re
import sys

TITLE = "Cask plain opaque control"


def rows(path, limit):
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError()
    # A concurrent writer may not yet have completed the last line.
    return data[:data.rfind(b"\n") + 1].decode("utf-8", "replace").splitlines()


def dispatch(lines):
    start = False
    painted = shown = False
    seq = tick = first = 0
    for line in lines:
        if re.fullmatch(r"opaque-gdi=1 hwnd=(?:0x)?[0-9a-fA-F]+ bits=64", line):
            if painted or start:
                raise ValueError()
            painted = True
        elif line == "visible":
            if not painted or shown:
                raise ValueError()
            shown = True
        elif line == "PE64_POLL_START":
            if start or not shown:
                raise ValueError()
            start = True
        elif line.startswith("PE64_POLL_"):
            match = re.fullmatch(r"PE64_POLL_DISPATCH seq=([1-9][0-9]?) elapsed_ms=([0-9]{1,5})", line)
            if not start or match is None:
                raise ValueError()
            n, t = map(int, match.groups())
            if n != seq + 1 or (seq and t - tick < 250) or t >= 10000:
                raise ValueError()
            if seq == 0:
                first = t
            seq, tick = n, t
    if seq < 2:
        raise ValueError()
    return seq, tick, first


def surface(lines):
    xs, ts, ws = {}, {}, {}
    selected = None
    generation = 0
    for line in lines:
        if m := re.search(r"xdg_wm_base@\d+\.get_xdg_surface\(new id xdg_surface@(\d+), wl_surface@(\d+)\)", line):
            x, w = map(int, m.groups())
            if selected and (x == selected[1] or w == selected[0]):
                raise ValueError()
            generation += 1
            xs[x] = (w, generation)
            ws[w] = [False, False, False]
        if m := re.search(r"xdg_surface@(\d+)\.get_toplevel\(new id xdg_toplevel@(\d+)\)", line):
            x, t = map(int, m.groups())
            if selected and t == selected[2]:
                raise ValueError()
            if x in xs:
                ts[t] = (x, xs[x])
        if m := re.search(r'xdg_toplevel@(\d+)\.set_title\("([^"]*)"\)', line):
            t, title = int(m[1]), m[2]
            if title == TITLE:
                if t not in ts:
                    raise ValueError()
                x, (w, gen) = ts[t]
                current = (w, x, t, gen)
                if selected and selected != current:
                    raise ValueError()
                selected = current
            elif selected and t == selected[2]:
                raise ValueError()
        if selected and (re.search(rf"xdg_toplevel@{selected[2]}\.(?:close|destroy)\(", line) or
                         re.search(rf"xdg_surface@{selected[1]}\.destroy\(", line)):
            raise ValueError()
        if m := re.search(r"wl_surface@(\d+)\.(attach|commit|enter|leave|destroy)\(([^)]*)\)", line):
            w, action, arg = int(m[1]), m[2], m[3]
            if w not in ws:
                continue
            if action == "attach":
                ws[w][0] = bool(re.match(r"wl_buffer@\d+", arg))
            elif action == "commit":
                ws[w][1] = ws[w][0]
            elif action == "enter" and arg.startswith("wl_output@"):
                ws[w][2] = True
            elif action == "leave":
                ws[w][2] = False
            elif action == "destroy":
                if selected and w == selected[0]:
                    raise ValueError()
                del ws[w]
    if not selected or not all(ws.get(selected[0], (False,))):
        raise ValueError()
    return selected


def main():
    if len(sys.argv) != 3:
        return 2
    try:
        sequence, tick, first = dispatch(rows(Path(sys.argv[1]), 16384))
        wire = rows(Path(sys.argv[2]), 2 * 1024 * 1024)
        if not any(re.search(r"waylanddrv:.*wl_display=", l) for l in wire):
            return 2
        identity = surface(wire)
    except (OSError, ValueError):
        return 2
    print(f"{':'.join(map(str, identity))} {sequence} {tick} {first}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
