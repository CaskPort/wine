"""Publish only one schema-checked native alpha experiment and its small evidence."""
import re
import sys
from pathlib import Path

STAGES = [
    ("plain", "started"), ("plain", "visible"),
    ("opaque", "started"), ("opaque", "layered-path-ready"),
    ("alpha", "started"), ("alpha", "layered-path-ready"),
]
KEYS = [(arm, str(pair), path) for arm in ("opaque", "alpha") for pair in (1, 2)
        for path in ("host", "native")]
UNVERIFIED = {
    "plain": {"plain-opaque-baseline"},
    "opaque": {"capture-reset", "layered-api-backend-or-live-surface", "capture-incomplete",
               "changed-surface-or-epoch", "no-post-capture-dispatch", "unreadable-or-unidentified-capture",
               "captures-disagree", "prefix-drain", "fully-opaque-ulw-baseline"},
    "alpha": {"capture-reset", "layered-api-backend-or-live-surface", "capture-incomplete",
              "changed-surface-or-epoch", "no-post-capture-dispatch", "unreadable-or-unidentified-capture",
              "captures-disagree", "prefix-drain", "unrecognized-measurement"},
}
MATCH = "MATCH shadow=REJECTED"
CAPTURE = re.compile(r"NATIVE_PE64_ALPHA_CAPTURE arm=(opaque|alpha) pair=([12]) path=(host|native) "
                     r"value=(MATCH|MISMATCH ([01]{3}) ([a-f0-9]{64})) shadow=REJECTED")
OK = "NATIVE_PE64_ALPHA_VERIFIED plain=VISIBLE opaque_ulw=MATCH alpha=THREE_BANDS_MATCH"
BAD = re.compile(r"NATIVE_PE64_ALPHA_MISMATCH plain=VISIBLE opaque_ulw=MATCH bands=([01]{3})")
MARK = "NATIVE_PE64_ALPHA_"


def project(lines, process_status):
    stages, items, sanitized = [], {}, []
    terminal = None
    for line in lines:
        if not line.startswith(MARK):
            continue
        if terminal or len(sanitized) >= 15 or len(line) > 180:
            raise ValueError()
        if m := re.fullmatch(r"NATIVE_PE64_ALPHA_STAGE arm=(plain|opaque|alpha) step=(started|visible|layered-path-ready)", line):
            expected = len(stages)
            stage = m.groups()
            if expected >= len(STAGES) or stage != STAGES[expected]:
                raise ValueError()
            if stage == ("alpha", "started") and any(items.get(k) != MATCH for k in KEYS[:4]):
                raise ValueError()
            stages.append(stage)
        elif m := CAPTURE.fullmatch(line):
            k = m.groups()[:3]
            if m[5] == "000" or len(items) >= len(KEYS) or k != KEYS[len(items)] or (k[0], "layered-path-ready") not in stages:
                raise ValueError()
            items[k] = m[4] + " shadow=REJECTED"
        elif m := re.fullmatch(r"NATIVE_PE64_ALPHA_UNVERIFIED arm=(plain|opaque|alpha) reason=([a-z-]+)", line):
            if (m[2] not in UNVERIFIED[m[1]] or not stages or m[1] != stages[-1][0]
                    or process_status != 2):
                raise ValueError()
            terminal = 2
        elif stages == STAGES and len(items) == len(KEYS) and all(items[k] == MATCH for k in KEYS[:4]):
            actual = {items[k] for k in KEYS[4:]}
            if line == OK and actual == {MATCH} and process_status == 0:
                terminal = 0
            elif (m := BAD.fullmatch(line)) and m[1] != "000" and process_status == 1 and len(actual) == 1:
                if not next(iter(actual)).startswith(f"MISMATCH {m[1]} "):
                    raise ValueError()
                terminal = 1
            else:
                raise ValueError()
        else:
            raise ValueError()
        sanitized.append(line)
    if terminal is None:
        if process_status in (124, 137, 143) and stages:
            sanitized.append(f"{MARK}UNVERIFIED arm={stages[-1][0]} reason=host-watchdog")
            terminal = 2
        else:
            raise ValueError()
    return terminal, sanitized


def main():
    try:
        path = Path(sys.argv[1])
        status = int(sys.argv[2])
        if path.stat().st_size > 1024 * 1024:
            raise ValueError()
        result, lines = project(path.read_text(errors="replace").splitlines(), status)
    except (OSError, IndexError, ValueError):
        print(MARK + "UNVERIFIED arm=setup reason=no-canonical-witness")
        return 2
    print("\n".join(lines))
    return result


if __name__ == "__main__":
    sys.exit(main())
