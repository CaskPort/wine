"""Private evidence of an active PE32 plain window; not an alpha oracle."""
from pathlib import Path
import re
import sys

TITLE = "Cask plain opaque control"
LAYERED_TITLES = {"opaque": "Cask layered opaque PE32 control",
                  "alpha": "Cask layered alpha PE32 control"}
LAYERED_SUBMIT = r"PE32_LAYERED_SUBMIT mode=(opaque|alpha) hwnd=((?:0x)?[0-9a-fA-F]+) api=ULW_ALPHA layered=1 bits=32"


def rows(path, limit):
    with path.open("rb") as f:
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError()
    # A concurrent writer may not yet have completed the last line.
    return data[:data.rfind(b"\n") + 1].decode("utf-8", "replace").splitlines()


def dispatch(lines, mode=None):
    start = False
    painted = shown = False
    seq = tick = first = 0
    for line in lines:
        layered = re.fullmatch(LAYERED_SUBMIT, line) if mode is not None else None
        if ((mode is None and re.fullmatch(r"opaque-gdi=1 hwnd=(?:0x)?[0-9a-fA-F]+ bits=32", line)) or
                (layered and layered[1] == mode)):
            if painted or start:
                raise ValueError()
            painted = True
        elif line.startswith("PE32_LAYERED_SUBMIT"):
            raise ValueError()
        elif line == "visible":
            if not painted or shown:
                raise ValueError()
            shown = True
        elif line == "PE32_POLL_START":
            if start or not shown:
                raise ValueError()
            start = True
        elif line.startswith("PE32_POLL_"):
            match = re.fullmatch(r"PE32_POLL_DISPATCH seq=([1-9][0-9]?) elapsed_ms=([0-9]{1,5})", line)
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


def surface(lines, title_expected=TITLE):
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
            if title == title_expected:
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


def layered_backend(guest, wire, mode):
    submissions = [m for line in guest if (m := re.fullmatch(LAYERED_SUBMIT, line))]
    if len(submissions) != 1 or submissions[0][1] != mode:
        raise ValueError()
    hwnd = int(submissions[0][2], 16)
    if not hwnd:
        raise ValueError()
    def seen(pattern):
        return {m[1] for line in wire if (m := re.search(pattern, line)) and int(m[2], 16) == hwnd}
    path = seen(r"\b([0-9a-f]+):trace:waylanddrv:WAYLAND_UpdateLayeredWindow hwnd=(0x[0-9a-f]+) alpha=255 flags=2(?:\s|$)")
    title = re.escape(LAYERED_TITLES[mode])
    identified = seen(rf'\b([0-9a-f]+):trace:waylanddrv:wayland_surface_set_title surface=\S+ hwnd=(0x[0-9a-f]+) .*L"{title}"')
    if len(path) != 1 or path != identified:
        raise ValueError()


def main():
    if len(sys.argv) not in (3, 4):
        return 2
    mode = sys.argv[3] if len(sys.argv) == 4 else None
    if mode is not None and mode not in LAYERED_TITLES:
        return 2
    try:
        guest = rows(Path(sys.argv[1]), 16384)
        sequence, tick, first = dispatch(guest, mode)
        wire = rows(Path(sys.argv[2]), 2 * 1024 * 1024)
        if not any(re.search(r"waylanddrv:.*wl_display=", l) for l in wire):
            return 2
        if mode is not None:
            layered_backend(guest, wire, mode)
        identity = surface(wire, LAYERED_TITLES[mode] if mode is not None else TITLE)
    except (OSError, ValueError):
        return 2
    print(f"{':'.join(map(str, identity))} {sequence} {tick} {first}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
