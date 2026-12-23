#!/usr/bin/env python3
"""Extract bounded, redacted first and last actionable Make diagnostics."""

from collections import deque
import os
from pathlib import Path
import re
import sys

ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*\x07)")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
CREDENTIAL = re.compile(
    r"(?i)\b(?:authorization|bearer|private[ _-]*key|password|passwd|"
    r"(?:github|gh|access|api|auth|refresh|session|oauth)[ _.-]*(?:token|key)|"
    r"set-cookie)\b|(?:^|\s)[A-Za-z_][A-Za-z0-9_]*=(?:['\"]?\S)"
)
TOKEN = re.compile(
    r"(?i)\b(?:github_pat_|gh[pousr]_|glpat-|AKIA|ASIA|xox[bpasr]-|"
    r"sk-(?:live-|proj-)?)[A-Za-z0-9_-]{8,}\b"
    r"|\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"
    r"|\b(?:[0-9a-f]{32,}|[A-Za-z0-9_+/=-]{40,})(?![A-Za-z0-9_+/-])"
)
URL = re.compile(r"(?i)\b(?:https?|ssh|git|ftp)://\S+")
EMAIL = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
SOURCE = re.compile(
    r"^(?P<location>[A-Za-z0-9_+./()\\-]{1,200}:\d+(?::\d+)?):\s*"
    r"(?P<message>(?:fatal error|error):\s+.+)$", re.I,
)
RECOGNIZED = re.compile(
    r"^(?:g?make(?:\[\d+\])?:\s+\*{3}\s+|error(?:\[[A-Z0-9]+\])?:\s+|"
    r"fatal error:\s+|CMake Error(?: at [A-Za-z0-9_+./()\\:-]+)?:\s+|"
    r"[A-Za-z0-9_+./()\\:-]{1,160}:\s*"
    r"(?:fatal error|error|cannot|failed|undefined reference|not found|"
    r"no such file|multiple definition|duplicate symbol)\b).+$", re.I,
)


def safe_line(raw):
    line = CONTROL.sub("", ANSI.sub("", raw[:4096].rstrip())).strip()
    if not line or CREDENTIAL.search(line) or "-----BEGIN " in line:
        return None
    line = URL.sub("[redacted URL]", line)
    line = EMAIL.sub("[redacted identifier]", line)
    for variable, marker in (("GITHUB_WORKSPACE", "."), ("RUNNER_TEMP", "<runner-temp>")):
        prefix = os.environ.get(variable)
        if prefix and len(prefix) > 3:
            line = line.replace(prefix.rstrip("/") + "/", marker + "/")
    match = SOURCE.fullmatch(line)
    if match:
        where = match["location"]
        if where.startswith(("/", "\\")):
            where = "<absolute-path>/" + where.replace("\\", "/").rsplit("/", 1)[-1]
        selected = TOKEN.sub("[redacted]", where) + ": " + TOKEN.sub("[redacted]", match["message"])
    elif RECOGNIZED.fullmatch(line):
        selected = TOKEN.sub("[redacted]", line)
    else:
        return None
    return selected[:280]


def extract(path):
    first, tail = [], deque(maxlen=18)
    with path.open(encoding="utf-8", errors="replace") as log:
        for number, line in enumerate(log, 1):
            if (detail := safe_line(line)) is not None:
                if len(first) < 20:
                    first.append((number, detail))
                tail.append((number, detail))
    print("Hosted Wine Make failure excerpt (filtered diagnostics only).")
    if not first:
        print("No safe recognized diagnostics; see the hosted Make step log.")
        return
    print("\nFirst actionable diagnostics:")
    for number, detail in first:
        print(f"{number}: {detail}")
    tail = [(number, detail) for number, detail in tail if number > first[-1][0]]
    if tail:
        print("\nFinal actionable diagnostics (not a raw log tail):")
        for number, detail in tail:
            print(f"{number}: {detail}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: proton-smoke-build-excerpt.py MAKE_LOG")
    extract(Path(sys.argv[1]))
