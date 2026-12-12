"""Read tracked blobs and patch headers without applying patches."""

from __future__ import annotations

import hashlib
import re
import subprocess
import tarfile
from dataclasses import dataclass
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
from io import BytesIO
from pathlib import Path, PurePosixPath

SEPARATOR = re.compile(r"^From ([0-9a-f]{40}) (?:Mon Sep 17|Thu Jan 1) ", re.M)
SUBJECT = re.compile(r"^Subject:[ \t]*(.+(?:\n[ \t]+[^\n]+)*)", re.M | re.I)
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
DATE = re.compile(r"^Date:[ \t]*(.+)", re.M | re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
ORIGIN = re.compile(
    r"^(?:Source(?:-URL)?|Origin(?:-URL)?|Upstream(?:-Commit)?|Backported-From):"
    r"\s*(https://(?:github\.com|gitlab\.winehq\.org)/[-/.A-Za-z0-9_]+)"
    r"|\b(https://(?:github\.com|gitlab\.winehq\.org)/[-/.A-Za-z0-9_]+/commit/\w+)",
    re.M | re.I,
)
PICK = re.compile(r"cherry[ -]picked from commit\s+([0-9a-f]{7,40})\b", re.I)
SAFE_PATH = re.compile(r"[A-Za-z0-9_.+/@ -]+")
INPUTS = ("patches", "scripts/apply-patches.sh")
PathKey = PurePosixPath


@dataclass(frozen=True)
class Snapshot:
    blobs: dict[PathKey, bytes]
    ids: dict[PathKey, str]

    def has(self, name: PathKey) -> bool:
        return name in self.blobs

    def read(self, name: PathKey) -> str:
        return self.blobs.get(name, b"").decode("utf-8", errors="replace")


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def tracked(repo: Path, ref: str) -> dict[PathKey, str]:
    ref_id = git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
    entries = git(repo, "ls-tree", "-rz", ref_id.decode().strip(), "--", *INPUTS)
    result: dict[PathKey, str] = {}
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        attrs, name = entry.decode().split("\t", 1)
        mode, kind, oid = attrs.split()
        if kind == "blob" and mode in {"100644", "100755"}:
            result[PathKey(name)] = oid
    return result


def indexed(repo: Path) -> dict[PathKey, str]:
    entries = git(repo, "ls-files", "--stage", "-z", "--", *INPUTS)
    ids = {}
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        attrs, name = entry.decode().split("\t", 1)
        mode, oid, stage = attrs.split()
        if stage != "0":
            raise ValueError(f"resolve the unmerged Git index entry first: {name}")
        if mode in {"100644", "100755"}:
            ids[PathKey(name)] = oid
    return ids


def read_batch(repo: Path, ids: dict[PathKey, str]) -> dict[PathKey, bytes]:
    output = subprocess.run(
        ["git", "-C", str(repo), "cat-file", "--batch"],
        input=("".join(f"{oid}\n" for oid in ids.values())).encode(),
        stdout=subprocess.PIPE, check=True,
    ).stdout
    stream = BytesIO(output)
    blobs = {}
    for path, oid in ids.items():
        headers = stream.readline().decode().split()
        if len(headers) != 3 or headers[:2] != [oid, "blob"]:
            raise ValueError(f"unexpected Git batch object: {path}")
        blobs[path] = stream.read(int(headers[2]))
        if stream.read(1) != b"\n":
            raise ValueError(f"truncated Git batch object: {path}")
    return blobs


def blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


@dataclass(frozen=True)
class Source:
    repo: Path
    ref: str | None
    export: Path | None = None

    def read(self) -> Snapshot:
        ids = tracked(self.repo, self.ref) if self.ref is not None else indexed(self.repo)
        if self.ref is None:
            blobs = read_batch(self.repo, ids)
        elif self.export:
            blobs = {name: (self.export / name).read_bytes() for name in ids}
        else:
            ref_id = git(self.repo, "rev-parse", "--verify", "--end-of-options",
                         self.ref + "^{commit}").decode().strip()
            stream = git(self.repo, "archive", "--format=tar", ref_id, "--", *INPUTS)
            with tarfile.open(fileobj=BytesIO(stream)) as archive:
                blobs = {
                    PathKey(member.name): stream.read()
                    for member in archive
                    if member.isfile() and PathKey(member.name) in ids
                    if (stream := archive.extractfile(member)) is not None
                }
        if blobs.keys() != ids.keys():
            raise ValueError("Git tree and exported paths disagree")
        for name, data in blobs.items():
            if blob_id(data) != ids[name]:
                raise ValueError(f"Git blob does not match extracted file: {name}")
        return Snapshot(blobs, ids)


def scrub(text: str) -> str:
    return " ".join(EMAIL.sub("[メール省略]", text).split())


def stable_unique(values: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


@dataclass(frozen=True)
class Patch:
    path: PathKey
    oid: str
    size: int
    subjects: tuple[str, ...]
    envelope_ids: tuple[str, ...]
    dates: tuple[str, ...]
    sources: tuple[str, ...]
    cherry_picks: tuple[str, ...]
    targets: tuple[str, ...]
    hunks: int
    binary: bool


def source_path(header: str) -> str:
    name = header.split("\t", 1)[0]
    if not name.startswith(("a/", "b/")):
        if name == "/dev/null":
            return ""
        return name if SAFE_PATH.fullmatch(name) else ""
    name = name[2:]
    return name if SAFE_PATH.fullmatch(name) else ""


def stat(data: str) -> tuple[tuple[str, ...], int, bool]:
    lines = data.splitlines()
    paths: list[str] = []
    hunks = left = right = 0
    binary = False
    for i, line in enumerate(lines):
        match = HUNK.match(line)
        if match:
            hunks += 1
            left = int(match.group(2) or "1")
            right = int(match.group(4) or "1")
            continue
        if left or right:
            if line.startswith(" "):
                left, right = max(0, left - 1), max(0, right - 1)
            elif line.startswith("-"):
                left = max(0, left - 1)
            elif line.startswith("+"):
                right = max(0, right - 1)
            if not line.startswith(("diff --git ", "From ")):
                continue
            left = right = 0
        if line.startswith("diff --git a/"):
            before, mark, after = line[11:].partition(" b/")
            if mark:
                paths.extend([source_path(before), source_path("b/" + after)])
        if line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
            paths.extend([source_path(line[4:]), source_path(lines[i + 1][4:])])
        if line.startswith(("GIT binary patch", "Binary files ")):
            binary = True
    return stable_unique([path for path in paths if path]), hunks, binary


def patch(snapshot: Snapshot, path: PathKey) -> Patch:
    data = snapshot.read(path)
    messages = SEPARATOR.split(data)
    preamble = "\n".join(
        re.split(r"^diff --git |^--- (?:a/|/dev/null)", part, maxsplit=1, flags=re.M)[0]
        for part in messages[::2]
    )
    subjects: list[str] = []
    for raw in SUBJECT.findall(preamble):
        try:
            decoded = str(make_header(decode_header(raw)))
        except (LookupError, UnicodeError):
            decoded = raw
        subjects.append(scrub(re.sub(r"^\[PATCH[^\]]*\]\s*", "", decoded, flags=re.I)))
    dates: list[str] = []
    for raw in DATE.findall(preamble):
        try:
            timestamp = parsedate_to_datetime(raw)
        except (TypeError, ValueError):
            continue
        if timestamp.tzinfo is not None:
            dates.append(timestamp.isoformat(timespec="seconds"))
    targets, hunks, binary = stat(data)
    urls = [a or b for a, b in ORIGIN.findall(preamble)]
    return Patch(
        path, snapshot.ids[path], len(snapshot.blobs[path]), stable_unique(subjects),
        stable_unique([item for item in messages[1::2] if item.strip("0")]), stable_unique(dates),
        stable_unique([url.rstrip(".,)") for url in urls if EMAIL.search(url) is None]),
        stable_unique(PICK.findall(preamble)), targets, hunks, binary,
    )
