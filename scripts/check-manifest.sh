#!/usr/bin/env bash
# Static install-tree manifest check (report-only fast gate).
#
#   scripts/check-manifest.sh [--root DIR] [--baseline FILE]
#
# Generates a sorted manifest of installable modules: the MODULE value of
# every dlls/*/Makefile.in and programs/*/Makefile.in. With --baseline, the
# manifest is diffed against a previously captured one (same MANIFEST line
# format; compared by module name only).
#
# Static approximation of "make install file list vs base" for Issue #29:
# a build-system patch that silently drops a DLL removes its directory or
# MODULE line, which shows up here as MISSING without running a build.
#
# Output: one "MANIFEST module=<name> source=<relpath>" line per module,
# then in diff mode "MISSING module=<name>" / "EXTRA module=<name>" lines
# and a "RESULT missing=N extra=M" summary, otherwise "OK modules=N".
# Exits 0 when no baseline module is missing, 1 when one is missing,
# 2 on tooling errors (bad args, unreadable tree). EXTRA modules are
# advisory and never fail.
set -euo pipefail

ROOT=""
BASELINE=""
usage() {
  cat <<'EOF'
Usage: check-manifest.sh [--root DIR] [--baseline FILE]
  --root DIR      tree to inventory (default: repo root)
  --baseline FILE diff against a previously captured manifest
  --help          show this help and exit
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --root)
      ROOT="${2:?--root requires a directory}"
      shift 2
      ;;
    --root=*)
      ROOT="${1#--root=}"
      shift
      ;;
    --baseline)
      BASELINE="${2:?--baseline requires a file}"
      shift 2
      ;;
    --baseline=*)
      BASELINE="${1#--baseline=}"
      shift
      ;;
    --help)
      usage
      exit 0
      ;;
    *)
      echo "error: unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ -z "$ROOT" ]]; then
  ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fi

if [[ ! -d "$ROOT/dlls" || ! -d "$ROOT/programs" ]]; then
  echo "error: $ROOT does not look like a Wine tree" >&2
  exit 2
fi
if [[ -n "$BASELINE" && ! -f "$BASELINE" ]]; then
  echo "error: baseline not found: $BASELINE" >&2
  exit 2
fi

MANIFEST="$(mktemp --tmpdir check-manifest.XXXXXX)"
cleanup() {
  rm -f "$MANIFEST"
}
trap cleanup EXIT

shopt -s nullglob
for makefile in "$ROOT"/dlls/*/Makefile.in "$ROOT"/programs/*/Makefile.in; do
  rel="${makefile#"$ROOT"/}"
  module="$(sed -n 's/^MODULE[[:space:]]*=[[:space:]]*//p' "$makefile" \
    | head -n 1)"
  if [[ -n "$module" ]]; then
    printf 'MANIFEST module=%s source=%s\n' "$module" "$rel" >> "$MANIFEST"
  fi
done
shopt -u nullglob

if [[ ! -s "$MANIFEST" ]]; then
  echo "error: no installable modules found under $ROOT" >&2
  exit 2
fi

LC_ALL=C sort -u -o "$MANIFEST" "$MANIFEST"
cat "$MANIFEST"

if [[ -z "$BASELINE" ]]; then
  printf 'OK modules=%s\n' "$(wc -l < "$MANIFEST" | tr -d ' ')"
  exit 0
fi

missing=0
extra=0
# Compare by module name: baseline entries absent from the fresh manifest
# are MISSING (exit 1); fresh entries absent from the baseline are EXTRA
# (advisory only).
while IFS= read -r line; do
  [[ "$line" == MANIFEST\ * ]] || continue
  module="${line#MANIFEST module=}"
  module="${module%% *}"
  if ! grep -q -F "module=${module}" "$MANIFEST"; then
    printf 'MISSING module=%s\n' "$module"
    missing=$((missing + 1))
  fi
done < "$BASELINE"

while IFS= read -r line; do
  [[ "$line" == MANIFEST\ * ]] || continue
  module="${line#MANIFEST module=}"
  module="${module%% *}"
  if ! grep -q -F "module=${module}" "$BASELINE"; then
    printf 'EXTRA module=%s\n' "$module"
    extra=$((extra + 1))
  fi
done < "$MANIFEST"

printf 'RESULT missing=%s extra=%s\n' "$missing" "$extra"
if [[ "$missing" -gt 0 ]]; then
  exit 1
fi
exit 0
