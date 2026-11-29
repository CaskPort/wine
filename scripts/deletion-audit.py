#!/usr/bin/env python3
"""Fast report-only text audit for C/C++ edits in enabled Wine patchsets."""
import argparse
from collections import Counter
from dataclasses import dataclass
from typing import Optional
import json
from pathlib import Path
import re

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: (.*))?$")
C_PATH = re.compile(r"\.(?:c|h|cc|cpp|cxx|hpp|hxx|m|mm)$")
IDENT = r"[A-Za-z_]\w*"
OBJECT = rf"\.?{IDENT}(?:\s*(?:->|\.)\s*{IDENT}|\s*\[[^\]\r\n]+\])*"
STORE = re.compile(rf"(?<![\w.])(?P<lhs>\*?\s*{OBJECT})\s*(?:[+\-*/%&|^]?=(?!=))")
CALL = re.compile(rf"\b({IDENT})\s*\(")
NOT_CALL = frozenset(
    "if else do for while switch case return sizeof defined typeof __typeof__ _Alignof "
    "static_assert _Static_assert alignof".split()
)
GUARD = re.compile(r"\b(if|while|switch)\s*\(")
BRANCH = re.compile(r"^\s*(?:}\s*)?(?P<kind>else\b|case\b|default\s*:)")
RETURN = re.compile(r"\breturn\b\s*(.*?);")
JUMP = re.compile(r"^\s*(?:goto\s+\w+|break|continue)\s*;")
STUB = re.compile(
    r"^(?:E_NOTIMPL|STATUS_NOT_IMPLEMENTED|ERROR_CALL_NOT_IMPLEMENTED|ERROR_NOT_SUPPORTED)$"
)
STRING = re.compile(r'''(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')''')
COMMENT = re.compile(r"//.*|/\*.*?(?:\*/|$)")
EVENT = re.compile(r"\bsteam_overlay_suppresses_hardware_input\s*\(")
HARDWARE_FN = re.compile(r"\bserver_send_hardware_message\s*\(")
SUCCESS_DROP = re.compile(r"\breturn\s+(?:STATUS_SUCCESS|0)\s*;")
NO_NEWLINE = r"\ No newline at end of file"


class ParseError(ValueError):
    """Patch text coverage is not reliable."""


@dataclass(frozen=True)
class Line:
    kind: str
    body: str
    patch_line: int
    old_line: Optional[int]
    new_line: Optional[int]


@dataclass
class Patch:
    hunks: list
    opaque: int


def path_header(line):
    # Unified diff paths can carry a tab-delimited timestamp or Git metadata.
    p = line[4:].split("\t", 1)[0]
    if not p or p.startswith('"'):
        raise ParseError("empty or unsupported quoted file path")
    return p[2:] if p.startswith(("a/", "b/")) else p


def parse_patch(text):
    lines = text.split("\n")
    i, opaque = 0, 0
    path = None
    hunks = []
    file_seen = False
    while i < len(lines):
        line = lines[i]
        if line.startswith("diff --git "):
            # Some existing Git-format diffs intentionally omit ---/+++ headers.
            # A unified header, if present, overrides the Git header path.
            m = re.fullmatch(r"diff --git a/(\S+) b/(\S+)", line)
            path = m[2] if m else None
            file_seen = path is not None
        if line.startswith(("GIT binary patch", "Binary files ")):
            opaque += 1
            path = None
        elif line.startswith(("rename from ", "copy from ")):
            opaque += 1
        elif line.startswith("--- ") and i + 1 < len(lines) and lines[i+1].startswith("+++ "):
            old, new = path_header(line), path_header(lines[i+1])
            path = new if new != "/dev/null" else old
            file_seen = True
            i += 1
        elif line.startswith("@@"):
            m = HUNK.fullmatch(line)
            if not m or not path:
                raise ParseError(f"line {i+1}: invalid or unbound hunk header")
            old, old_len, new, new_len, label = m.groups()
            old, new = int(old), int(new)
            left, right = int(old_len or "1"), int(new_len or "1")
            header_line = i + 1
            data = []
            previous_end_marker = False
            i += 1
            while left or right:
                if i >= len(lines) or (i == len(lines) - 1 and lines[i] == ""):
                    raise ParseError(f"line {header_line}: truncated hunk")
                raw = lines[i]
                if raw == NO_NEWLINE:
                    if not data or previous_end_marker:
                        raise ParseError(f"line {i+1}: unattached no-newline marker")
                    previous_end_marker = True
                    i += 1
                    continue
                kind, body = (raw[0], raw[1:]) if raw else (" ", "")
                if kind not in " +-":
                    raise ParseError(f"line {i+1}: bad hunk row")
                use_old, use_new = kind != "+", kind != "-"
                if use_old and not left or use_new and not right:
                    raise ParseError(f"line {i+1}: hunk size exceeded")
                data.append(Line(kind, body, i+1, old if use_old else None,
                                 new if use_new else None))
                old += use_old
                new += use_new
                left -= use_old
                right -= use_new
                previous_end_marker = False
                i += 1
            if not data or not any(x.kind in "+-" for x in data):
                raise ParseError(f"line {header_line}: hunk has no edits")
            hunks.append((path, label or "", data))
            # Do not consume the next hunk/file header.
            continue
        elif line.startswith(("old mode ", "new mode ", "new file mode ", "deleted file mode ")):
            # Some existing patches carry metadata-only deltas. Text coverage is not implied.
            opaque += not line.startswith("new mode ")
        elif line == NO_NEWLINE:
            if not hunks or not i or lines[i-1].startswith("@@"):
                raise ParseError(f"line {i+1}: unattached no-newline marker")
        elif file_seen and line.startswith(("+", "-")) and line.strip() not in {"--", "---"}:
            # Distinguish malformed excess edits from permitted format-patch signature/footer.
            raise ParseError(f"line {i+1}: edit outside declared hunk")
        i += 1
    if not hunks and not opaque:
        raise ParseError("no unified hunks or recognized opaque changes")
    return Patch(hunks, opaque)


def clean(body):
    if re.match(r"^\s*(?://|/\*|\*(?:\s|/|$)|#)", body):
        return ""
    return COMMENT.sub("", STRING.sub('""', body)).strip()


def key(s):
    return re.sub(r"\s+", "", s)


def call_keys(code):
    return {c for c in CALL.findall(code) if c not in NOT_CALL}


def guard_subject(code, opening):
    # Keep the tokens in the first condition, not a trailing action/return.
    balance = 1
    rest = []
    for ch in code[opening:]:
        if ch == ")" and balance == 1:
            break
        rest.append(ch)
        balance += (ch == "(") - (ch == ")")
    condition = "".join(rest)
    if not condition or balance != 1:
        return None
    # Full normalized condition, not overlap of identifiers, to expose a changed guard.
    return key(condition)


def signatures(code):
    out = []
    out += [("store", key(m["lhs"])) for m in STORE.finditer(code)]
    out += [("call", c) for c in sorted(call_keys(code))]
    for m in GUARD.finditer(code):
        subject = guard_subject(code, m.end())
        if subject:
            out.append(("guard", m[1] + ":" + subject))
        elif code[m.end():].strip():
            out.append(("guard", m[1] + ":partial:" + key(code[m.end():])))
    if m := BRANCH.match(code):
        # else can occur at the start or on the line after a closing brace.
        branch = m["kind"]
        if branch == "case":
            branch = code[m.start("kind"):].split(":", 1)[0]
        out.append(("branch", key(branch)))
    for m in RETURN.finditer(code):
        out.append(("branch", "return:" + key(m[1])))
    if JUMP.match(code):
        out.append(("branch", key(code)))
    return list(dict.fromkeys(out))


def overlay_drops(code, opening):
    balance = 1
    for i, ch in enumerate(code[opening:], opening):
        balance += (ch == "(") - (ch == ")")
        if balance == 0:
            return bool(re.match(r"^\s*\{?\s*" + SUCCESS_DROP.pattern, code[i+1:]))
    return False


def report_for_patch(patch_name, parsed):
    findings = []
    c_hunks = 0

    def add(path, function, row, rule, category, symbol):
        findings.append({
            "rule": rule, "category": category, "symbol": symbol, "patch": patch_name,
            "file": path, "function_hint": function, "patch_line": row.patch_line,
            "old_line": row.old_line, "new_line": row.new_line, "text": row.body.strip(),
        })

    for path, label, data in parsed.hunks:
        if not C_PATH.search(path):
            continue
        c_hunks += 1
        # Only same-hunk pairing; a repeated effect elsewhere is not evidence.
        code = [(row, clean(row.body)) for row in data]
        added = Counter(sym for row, line in code if row.kind == "+" for sym in signatures(line))
        cfn = [x for x in CALL.findall(label) if x not in NOT_CALL]
        fn = cfn[0] if cfn else None
        for row, line in code:
            if row.kind == "-":
                for cat, symbol in signatures(line):
                    if added[cat, symbol]:
                        added[cat, symbol] -= 1
                        continue
                    add(path, fn, row, "unpaired-deletion", cat, symbol)
            if row.kind != "+":
                continue
            for m in RETURN.finditer(line):
                value = m[1].strip()
                category = "stub-return" if STUB.fullmatch(value) else (
                    "guarded-return" if GUARD.search(line[:m.start()]) else "return"
                )
                add(path, fn, row, "added-exit", category, value)
            if JUMP.match(line):
                add(path, fn, row, "added-exit", "jump", key(line))
        # Narrow signature. A helper's name alone or a helper definition isn't a finding.
        if path == "dlls/win32u/message.c" and HARDWARE_FN.search(label):
            for j, (row, line) in enumerate(code):
                if row.kind != "+" or not re.search(r"^\s*if\s*\(", line) \
                        or not EVENT.search(line):
                    continue
                tail = code[j:j+5]
                nxt = " ".join(x for r, x in tail if r.kind != "-")
                guard = GUARD.match(nxt)
                if guard and overlay_drops(nxt, guard.end()):
                    add(path, fn, row, "overlay-hardware-input-drop", "policy",
                        "steam_overlay_suppresses_hardware_input")
    return findings, c_hunks


def series_patches(root):
    patch_root = root / "patches"
    seen = set()
    for number, line in enumerate((patch_root / "series.conf").read_text().splitlines(), 1):
        name = "".join(line.split("#", 1)[0].split())
        if not name:
            continue
        if not re.fullmatch(r"[\w.-]+", name) or name in {".", ".."} or name in seen:
            raise ValueError(f"invalid or repeated series entry at line {number}: {name}")
        seen.add(name)
        folder = patch_root / name
        # Restrict all reads to the enabled physical patch directories.
        if folder.is_symlink() or not (folder / "definition").is_file():
            raise ValueError(f"missing definition or symlink for enabled patchset: {name}")
        for patch in sorted(folder.glob("*.patch")):
            if patch.is_symlink() or not patch.is_file():
                raise ValueError(f"not a regular patch file: {patch.relative_to(root)}")
            yield patch


def audit(root):
    root = Path(root)
    coverage = Counter(patch_files=0, parsed_files=0, text_hunks=0, c_hunks=0,
                       opaque_markers=0)
    findings, errors = [], []
    try:
        if (root / "patches").is_symlink() or (root / "patches" / "series.conf").is_symlink():
            raise ValueError("patches and series.conf must not be symlinks")
        for path in series_patches(root):
            name = path.relative_to(root).as_posix()
            coverage["patch_files"] += 1
            try:
                patch = parse_patch(path.read_text(encoding="utf-8", errors="surrogateescape"))
                rows, c_hunks = report_for_patch(name, patch)
            except (OSError, ParseError) as e:
                errors.append({"patch": name, "message": str(e)})
                continue
            coverage.update(parsed_files=1, text_hunks=len(patch.hunks), c_hunks=c_hunks,
                            opaque_markers=patch.opaque)
            findings.extend(rows)
        if not coverage["patch_files"]:
            errors.append({"patch": None, "message": "no enabled patch files"})
    except (OSError, ValueError) as e:
        errors.append({"patch": None, "message": str(e)})
    counts = Counter({"added-exit": 0, "unpaired-deletion": 0, "overlay-hardware-input-drop": 0})
    counts.update(row["rule"] for row in findings)
    return {
        "schema_version": 1, "mode": "report-only", "coverage": dict(coverage),
        "counts": dict(counts),
        "errors": errors, "findings": findings,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    p.add_argument("--output", type=Path, help="JSON output file (default: stdout)")
    args = p.parse_args()
    result = audit(args.root)
    payload = json.dumps(result, ensure_ascii=True, sort_keys=True, indent=2) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")
    # Findings never fail CI. Incomplete coverage is visible as a tooling error.
    return 2 if result["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
