#!/usr/bin/env python3
"""Render or verify the Wine patch catalog from a Git tree or staged content."""

from __future__ import annotations

import argparse
import csv
import io
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True

from read_patch import PathKey, Source, patch
from render_catalog import ACTIVE, GEN, NOTES_FILE, Catalog, components, directory, document, escape, family, groups, local


def catalog(source: Source) -> Catalog:
    snapshot = source.read()
    catalog_groups = groups(snapshot)
    patches = {path: [] for path in catalog_groups}
    for path in sorted(snapshot.blobs):
        if path.parts[0] == "patches" and path.suffix == ".patch":
            patches[path.parent].append(patch(snapshot, path))
    notes = json.loads(NOTES_FILE.read_text())
    for path, note in notes.items():
        if oid := note.get("blob"):
            if snapshot.ids.get(PathKey(path)) != oid:
                raise ValueError("Update, remove, or re-verify outdated manual note: " + path)
        elif PathKey(path) not in catalog_groups:
            raise ValueError("Manual note has no tracked directory: " + path)
    return Catalog(snapshot, catalog_groups, patches, notes)


def index(data: Catalog) -> str:
    page = PathKey("README.md")
    rows = [GEN, "", "# Wine パッチカタログ", "",
            "作業前に該当ディレクトリと個別パッチのページを読み、元の差分と作業対象のブランチを確認する。",
            "ここは追跡中の差分の索引であり、適用・ビルド・実行テストの合格を示すものではない。", ""]
    patches = [p for entries in data.patches.values() for p in entries]
    declared = sum(p.sources != () or p.cherry_picks != () for p in patches)
    states = Counter(data.groups[path].state for path, entries in data.patches.items() for _ in entries)
    active = states[ACTIVE]
    rows += [f"- 個別パッチ: **{len(patches)}** 件（既定で有効 {active}、対象外 {len(patches)-active}）。",
             f"- ディレクトリ: **{len(data.groups)}** 件（子ディレクトリも含む）。",
             f"- パッチ内に個別の出典 URL または cherry-pick 表記: **{declared}** 件。",
             "- メール形式の From ID、グループの出典、適用順は、個別出典や検証成功の代わりにしない。",
             "- 既定順は series.conf の非コメント行、セット内は C ロケールの直下 .patch 名順。"
             "個別の除外オプションは含めない。Depends-On は定義による宣言であり、自動解決の証明ではない。",
             "", "## パッチセット一覧", "", "| 既定順 | ディレクトリ | 直下のパッチ | 状態 |",
             "|---:|---|---:|---|"]
    ordered_groups = sorted(data.groups.values(), key=lambda g: (g.order is None, g.order or 0, g.path))
    for group in ordered_groups:
        if len(group.path.parts) != 2:
            continue
        label = local(page, directory(group.path), group.path.name)
        count = len(data.patches[group.path])
        rows.append(f"| {group.order or '—'} | {label} | {count} | {escape(group.state)} |")
    rows += ["", "## 確認・再生成", "",
             "ファイル横断の絞り込みは [検索用 TSV](inventory.tsv) を使う。",
             "Python 3.10 以降と Git が必要。追加の Python ライブラリは不要。リポジトリのルートから実行する。",
             "既存の CI、Wine のビルド手順、パッチ適用の挙動は変更しない。", "",
             "```sh",
             "python3 docs/patch-catalog/generate.py --repo . --ref HEAD --check",
             "python3 docs/patch-catalog/generate.py --repo . --staged",
             "python3 docs/patch-catalog/generate.py --repo . --staged --check",
             "```", "",
             "既存のパッチ・definition・series.conf の変更を先にステージする。"
             "更新や削除があれば生成された Markdown も同じ PR に含める。"
             "手書きの補足は notes.json に入れ、個別ノートの blob が変わった場合は根拠を再確認する。"]
    return "\n".join(rows) + "\n"


def inventory(data: Catalog) -> str:
    stream = io.StringIO()
    rows = csv.writer(stream, delimiter="\t", lineterminator="\n")
    rows.writerow(("patch", "docs", "blob", "state", "series_order", "patch_order",
                   "family", "component_tags", "mail_dates", "source_urls", "cherry_picks"))
    for group in data.groups.values():
        for position, item in enumerate(data.patches[group.path], 1):
            rows.writerow((item.path, document(item.path), item.oid, group.state,
                           group.order or "", position if group.order else "", family(group),
                           ",".join(components(item)), ",".join(item.dates),
                           ",".join(item.sources), ",".join(item.cherry_picks)))
    return stream.getvalue()


def pages(data: Catalog) -> dict[PathKey, str]:
    result = {PathKey("README.md"): index(data), PathKey("inventory.tsv"): inventory(data)}
    for group in data.groups.values():
        result[directory(group.path)] = data.group_page(group)
        for number, p in enumerate(data.patches[group.path], 1):
            dest = document(p.path)
            if dest in result:
                raise ValueError(f"duplicate generated page: {dest}")
            result[dest] = data.patch_page(p, number)
    return result


def synchronize(out: Path, docs: dict[PathKey, str], check: bool) -> bool:
    actual = {PathKey(path.relative_to(out).as_posix())
              for path in (out / "entries").rglob("*.md") if path.is_file()}
    stale = actual - docs.keys()
    changed = []
    for path, content in docs.items():
        destination = out / path
        if destination.is_file() and destination.read_text() == content:
            continue
        changed.append(path)
        if not check:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content, encoding="utf-8", newline="\n")
    for path in sorted(stale):
        filename = out / path
        if not filename.read_text().startswith(GEN):
            raise ValueError(f"Unexpected non-generated Markdown in entries/: {path}")
        if not check:
            filename.unlink()
    print(f"markdown_pages={sum(path.suffix == '.md' for path in docs)} "
          f"changed_or_missing={len(changed)} stale={len(stale)}")
    if check and (changed or stale):
        print(*(str(path) for path in [*changed[:10], *sorted(stale)[:10]]), sep="\n")
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("."))
    ref = parser.add_mutually_exclusive_group()
    ref.add_argument("--ref", default="HEAD")
    ref.add_argument("--staged", action="store_true")
    parser.add_argument("--export", type=Path, help="existing export, verified against committed Git blobs")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.staged and args.export:
        parser.error("--export requires a committed reference")
    try:
        return 0 if synchronize(args.out, pages(catalog(Source(
            args.repo, None if args.staged else args.ref, args.export
        ))), args.check) else 1
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
