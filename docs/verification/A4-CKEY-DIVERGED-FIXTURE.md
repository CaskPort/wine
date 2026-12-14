# A4 diverged 回帰 fixture: valve-graphics-wsi ckey 欠落

Issue #31 A4 受入の核 (原典乖離の実証済み fixture で diverged 判定) の最小ケース。
テスト本体: `scripts/tests/test_a4_ckey_diverged_fixture.py`
(判定器 `scripts/ci/verdict.py` の `decide()` に実通しし、期待値ハードコードで迂回しない)。

## 原典 pin (固定)

- Origin-Repo: `https://github.com/ValveSoftware/wine.git`
- Origin-SHA: `b18c88ca34af6b6eb7983a7d17dc362d716a0093`
- Base-SHA: `2528aff2620` (Release 11.21)
- 対象: `patches/valve-graphics-wsi/0001-valve-graphics-wsi.patch`,
  `dlls/winex11.drv/keyboard.c` `detect_keyboard_layout()`
- Prefix: `series.conf` L19–26 累積
  (valve-extra-modules → valve-build → valve-common-interfaces →
  valve-runtime-server → valve-kernel → valve-device-input →
  valve-native-overrides → valve-graphics-wsi)

## 乖離の実証 (in-repo 再検証済み)

- Pre-fix (`5a7cd880354^` の 0001) は `ckey[keyc][i]` への書き込み3系統
  (XkbTranslateKeySym の書き込み先 / `keysym & 0xFF` フォールバック /
  `KEYBOARD_MapDeadKeysym` デッドキー変換) を全削除し、buf/bufW
  ローカル + TRACE のみに置換。`ckey` は全ゼロのまま照合されるため
  レイアウト自動判定が常に失敗する。
- 原典 (Valve `b18c88ca…`) は当該領域に変更なし (= base と同一) のため
  origin 側 E_i は空、candidate 側 E_i が上記差分を持つ。
- `5a7cd880354` で ckey 復活 → `dcacebbdfb1` で当該 hunk を丸ごと削除
  (verbatim 復元、領域 no-op 化)。現 HEAD の 0001 は当該領域に言及なし。
- 文献: `docs/verification/ISSUES.md` #1、
  `docs/verification/FINDINGS-wine-input.md` keyboard 項目3。

## Fixture 構成

- diverged 側: 上記 hunk の edit 行を verbatim に持つ candidate E_i
  (`-` 側に `ckey[keyc][i] =` 3行、`+` 側に 0行) を `decide()` に投入し
  `verdict == diverged / sublabel == content-diverged` をアサート。
- 対照 (control): post-fix の no-op 領域 (空 E_i) を投入し `clean` を
  アサート。対応付け不能・競合による誤判定でないことを
  `test_diverged_is_not_unpairable_nor_conflict` で明示する。
- 原典忠実なバグ (例: overlay 入力破棄 `ISSUES.md` #2) は含めない。

## 範囲外 (オープン)

- ランタイム XKB 実証 (合成 US/JP 入力での選択 `0 1 → 0 0 → 0 1`) と
  Valve リモート fetch は未実施 (`t_326a9eec` の不足証拠3点を継承)。
  本 fixture はテキスト E_i の乖離のみを主張する。
