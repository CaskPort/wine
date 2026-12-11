#!/usr/bin/env python3
"""Read back opaque RGB pixels of nested Weston's output (binary PPM, 8-bit RGB)."""
import argparse
from pathlib import Path

BLUE = (0, 0, 255)
MAGENTA = (255, 0, 255)
CYAN = (0, 255, 255)
BANDS = ((50, BLUE), (150, (128, 0, 127)), (250, (0, 0, 0)))
GREEN = (0, 255, 0)
YELLOW = (255, 255, 0)
PLAIN_BANDS = tuple((offset, GREEN) for offset, _ in BANDS)
LAYERED_OPAQUE_BANDS = tuple((offset, YELLOW) for offset, _ in BANDS)


def close(rgb, expected, tolerance=5):
    return all(abs(a - b) <= tolerance for a, b in zip(rgb, expected))


def ppm(path):
    with path.open("rb") as handle:
        def token():
            c = handle.read(1)
            while c:
                if c == b"#":
                    handle.readline()
                elif not c.isspace():
                    break
                c = handle.read(1)
            value = bytearray()
            while c and not c.isspace():
                value.extend(c)
                c = handle.read(1)
            return bytes(value)

        if token() != b"P6":
            raise ValueError("capture is not binary RGB PPM")
        width, height, maxval = (int(token()) for _ in range(3))
        if maxval != 255 or not (320 <= width <= 2048 and 140 <= height <= 1536):
            raise ValueError(f"unexpected PPM geometry: {width}x{height}/{maxval}")
        data = handle.read(3 * width * height + 1)
        if len(data) != 3 * width * height:
            raise ValueError("capture has an invalid raster length")
    return width, height, data


def measure(image, preflight=False, log=print, bands=BANDS, observe=None, located=None):
    width, height, data = image

    def px(x, y):
        index = (y * width + x) * 3
        return tuple(data[index:index + 3])

    # Require at least three free backdrop samples outside the app.
    points = ((20, 20), (width - 21, 20), (20, height - 21), (width - 21, height - 21))
    background = [px(x, y) for x, y in points]
    log(f"weston-backdrop={background}")
    if sum(close(c, BLUE) for c in background) < (4 if preflight else 3):
        return 2
    if preflight:
        return 0

    # Native Wayland does not offer global app placement. Find a unique pair of
    # opaque markers at the fixture's top corners, not based on expected alpha.
    # Verify both 16x10 blocks by separated interior points on the same row.
    markers = []
    needle = bytes(MAGENTA)
    for y in range(height - 100 + 1):
        row = data[y * width * 3:(y + 1) * width * 3]
        offset = row.find(needle)
        while offset >= 0:
            x = offset // 3
            if (offset % 3 == 0 and x + 300 <= width
                    and (x == 0 or px(x - 1, y) != MAGENTA)
                    and (y == 0 or px(x, y - 1) != MAGENTA)
                    and all(px(x + dx, y + dy) == marker
                            for dx, marker in ((0, MAGENTA), (15, MAGENTA),
                                               (284, CYAN), (299, CYAN))
                            for dy in (0, 8))):
                markers.append((x, y))
            offset = row.find(needle, offset + 1)
    log(f"weston-client-markers={markers}")
    if len(markers) != 1:
        return 2

    x, y = markers[0]
    if located is not None:
        located(x,y)
    match = True
    for offset, expected in bands:
        # Nine interior pixels: one anomalous/bare window pixel cannot pass.
        got = [px(x + offset + dx, y + dy) for dx in (-6, 0, 6) for dy in (42, 50, 58)]
        ok = all(close(color, expected) for color in got)
        log(f"sample x={x+offset} y={y+50} rgb={got} expected={expected} match={int(ok)}")
        if observe is not None:
            observe(got, ok)
        match &= ok
    return 0 if match else 1


def stock_witness(image, log=print):
    """Find the independent two-color weston-image fixture at any location."""
    width, _, data = image
    red_count = green_count = red_x = green_x = 0
    for i, (r, g, b) in enumerate(zip(data[::3], data[1::3], data[2::3])):
        if r >= 250 and g <= 5 and b <= 5:
            red_count += 1
            red_x += i % width
        if g >= 250 and r <= 5 and b <= 5:
            green_count += 1
            green_x += i % width
    log(f"weston-stock-client red={red_count} green={green_count}")
    # Both regions must be sizeable, and red must be to the left of green.
    return 0 if (red_count >= 512 and green_count >= 512
                 and green_x * red_count - red_x * green_count >= 20 * red_count * green_count) else 2


def selftest():
    width, height = 700, 420
    x, y = 83, 123
    data = bytearray(bytes(BLUE) * (width * height))
    image = (width, height, data)

    def box(left, top, w, h, color):
        for row in range(top, top + h):
            start = 3 * (width * row + left)
            data[start:start + 3*w] = bytes(color) * w

    log = lambda *_: None
    assert measure(image, True, log) == 0, "backdrop should pass"
    assert measure(image, False, log) == 2, "no fixture must not pass"
    box(x, y, 16, 10, MAGENTA)
    box(x + 284, y, 16, 10, CYAN)
    box(x + 100, y, 100, 100, (128, 0, 127))
    box(x + 200, y, 100, 100, (0, 0, 0))
    box(x + 284, y, 16, 10, CYAN)
    assert measure(image, False, log) == 0, "shifted positive control"
    for offset, correct in BANDS:
        box(x + offset - 10, y + 40, 20, 20, (255, 255, 255))
        assert measure(image, False, log) == 1, f"wrong band at {offset} must fail"
        box(x + offset - 10, y + 40, 20, 20, correct)
    assert measure(image, False, log, PLAIN_BANDS) == 1, "alpha bands must not pass opaque control"
    box(x, y, 300, 100, GREEN)
    box(x, y, 16, 10, MAGENTA)
    box(x + 284, y, 16, 10, CYAN)
    assert measure(image, False, log, PLAIN_BANDS) == 0, "opaque control should pass"
    assert measure(image, False, log) == 1, "opaque control must not pass alpha oracle"
    assert measure(image, False, log, LAYERED_OPAQUE_BANDS) == 1, "stale plain frame cannot pass layered control"
    box(x, y, 300, 100, YELLOW)
    box(x, y, 16, 10, MAGENTA)
    box(x + 284, y, 16, 10, CYAN)
    assert measure(image, False, log, LAYERED_OPAQUE_BANDS) == 0, "opaque layering control should pass"
    assert measure(image, False, log) == 1, "opaque layered control must not pass alpha oracle"
    box(x + 240, y + 40, 20, 20, BLUE)
    assert measure(image, False, log, LAYERED_OPAQUE_BANDS) == 1, "incorrect opaque control must fail"
    box(x + 284, y, 16, 10, BLUE)
    assert measure(image, False, log) == 2, "one marker only must be unverified"
    box(0, 0, width, height, (20, 20, 20))
    assert measure(image, True, log) == 2, "wrong backdrop must be unverified"
    assert stock_witness(image, log) == 2, "plain backdrop is not the stock-client witness"
    box(x, y, 140, 120, (255, 0, 0))
    box(x + 140, y, 140, 120, GREEN)
    assert stock_witness(image, log) == 0, "known native-client image should be found"
    box(x, y, 140, 120, GREEN)
    box(x + 140, y, 140, 120, (255, 0, 0))
    assert stock_witness(image, log) == 2, "swapped regions must not pass the witness"
    print("PASS: synthetic oracle controls only; no Wine or Weston executed")
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["preflight", "verify", "plain-opaque", "layered-opaque", "stock", "selftest"])
    parser.add_argument("image", type=Path, nargs="?")
    config = parser.parse_args()
    if config.mode == "selftest":
        return selftest()
    if not config.image:
        parser.error("PPM image required")
    try:
        if config.mode == "stock":
            return stock_witness(ppm(config.image))
        bands = {"plain-opaque": PLAIN_BANDS, "layered-opaque": LAYERED_OPAQUE_BANDS}.get(config.mode, BANDS)
        return measure(ppm(config.image), config.mode == "preflight", bands=bands)
    except (ValueError, OSError) as error:
        print(f"COMPOSITED_CAPTURE_UNVERIFIED: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
