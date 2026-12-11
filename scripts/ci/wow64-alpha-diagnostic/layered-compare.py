"""Canonical synthetic sample result; infrastructure failure is not mismatch."""
import hashlib
from pathlib import Path
import sys

from wayland_pixels import BANDS, LAYERED_OPAQUE_BANDS, measure, ppm


def measured(path, mode):
    pixels = bytearray()
    ok = []
    location = []

    def observe(values, matches):
        for value in values:
            pixels.extend(value)
        ok.append(matches)

    bands = BANDS if mode == "alpha" else LAYERED_OPAQUE_BANDS
    image = ppm(path)
    rc = measure(image, log=lambda *_: None, bands=bands, observe=observe,
                 located=lambda x, y: location.append((x, y)))
    if rc == 2 or len(pixels) != 81 or len(ok) != 3 or len(location) != 1:
        raise ValueError()
    # Shadow negative: clone this *synthetic* raster in memory only and
    # replace the selected opaque-band center sample by a contradiction.
    # This perturbs neither the live capture nor the real verdict.
    width, height, data = image
    x, y = location[0]
    altered = bytearray(data)
    i = 3 * ((y + 50) * width + x + 250)
    altered[i:i+3] = bytes((255, 255, 255) if mode == "alpha" else (255, 0, 255))
    shadow = []
    if (measure((width,height,altered), log=lambda *_: None, bands=bands,
                observe=lambda _values, match: shadow.append(match)) != 1 or
            len(shadow) != 3 or shadow[2]):
        raise ValueError()
    if rc == 0:
        return "MATCH shadow=REJECTED"
    # Never treat a stable bad half-alpha value as an infrastructure failure,
    # or two different / moving wrong images as the same observed mismatch.
    mask = "".join("0" if match else "1" for match in ok)
    if mask == "000":
        raise ValueError()
    return f"MISMATCH {mask} {hashlib.sha256(pixels).hexdigest()} shadow=REJECTED"


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("opaque", "alpha"):
        return 2
    try:
        result = measured(Path(sys.argv[2]), sys.argv[1])
    except (OSError, ValueError):
        return 2
    print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
