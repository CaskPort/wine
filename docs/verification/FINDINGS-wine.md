# FurDra64/wine パッチスタック調査 (2026-11-29, 第1次)

対象: FurDra64/wine (master) と相方 FurDra64/proton-ge-custom。
構造: 上流 Wine に GE-Proton / Valve のパッチセットを機械移植 (replay)
した patch ファイル群 + 移植ツール (scripts/retarget-patches.py,
scripts/ge-harvest.py)。コミットの多くは replay / hephaestus / atlas /
ore312 名義 (AI チームによる自動移植)。ゲート (proton-ge-custom の
pp-check 等) はパッチの適用/逆適用と hunk アンカーを見るもので、
意味の検証はしない。

## 実証済み: PR #19 の修正前コードに「通るけど壊れてる」が実在した

PR #19 (Fix WOW64 build #86) の差分 pre-image から確認:

1. **dlls/winex11.drv/event.c: X11 イベントを取りこぼす**
   修正前のイベントループは `for (count=0; XCheckIfEvent(...); count++)`
   の条件部でイベントを1個消費した上に、本体でもう一度 XCheckIfEvent
   を呼んで上書きしていた。条件部で拾ったイベントは処理されずに
   消える。修正パッチ (valve-graphics-wsi/0002) が `for(;;)` + 内側
   チェックの上流形に戻した。
2. **dlls/winex11.drv/mouse.c: 合成マウス入力のフィールド未設定**
   NtUserSendHardwareInput に渡す INPUT.mi の dx/dy/dwFlags/mouseData/
   time が移植過程で欠落していた。0002 が5フィールドの代入を復元。
3. **mouse.c: struct mouse_button_mapping と関連コードの二重定義**
   Valve 系と GE 系のスタックで同名定義が重なっていた (別件で
   "duplicate pHasWindowManager" の診断コミットもある)。0002 が
   XInput v1 側の重複ブロックを削除して解消。

→ いずれも「パッチは当たる、ビルドも場合によっては通る、でも意味が
壊れている」もので、発覚経路はゲートではなく WOW64 ビルド #86 の
失敗だった。CI が実行時経路を踏まない箇所には同種が残っている
可能性が高い。

## 精読して概ね健全だったもの

- **valve-kernel/0002 (standalone WoW64 loader fallback)**:
  ntdll/unix/loader.c の preloader_exec を書き換え、i386-unix/wine64
  と preloader が両方存在する場合だけ旧 WoW64 ローダへ寄せ、
  無ければ x86_64 ローダの preloader にフォールバックする。
  意図と実装は一致。弱点は free(argv[1]) の所有権前提と
  build_path の区切り処理が原コードの単純連結と違う点 (低リスク)。

## 未確定の疑い (裏取り未完)

- **ge-wineland-child-rendering/0089**: win32u/window.c で
  `struct ratio dpi = get_thread_dpi(), raw_dpi;` と raw_dpi まで
  struct ratio 化している。get_win_monitor_dpi の第2引数が上流通り
  UINT* のままだと、ポインタ型不一致 + 書込みサイズ事故の温床。
  ツリー側のシグネチャ確認が未完 (GitHub code search がこの
  リポジトリを索引しておらず未確認)。
- **PR #4 (ds5 devnotify)**: steam_input_devnotify() 経由の配送を
  devnotify_window_callbackW/A の直接呼び出しに置換。元のヘルパが
  登録有無チェック等を持っていた場合、未登録ウィンドウへの配送や
  二重配送になり得る。ヘルパ本体の確認が未完 (同上)。

## 構造的な結論

移植ゲートは適用可能性しか見ていないので、意味的破損は設計上
すり抜ける。実際にすり抜けて手作業修正された例が PR #19 で
3件確認できた。スタック全体 (wayland 0200番台、child-rendering
87本 等) の全数精読はしていないので、残存数は不明。
次にやるなら: 実行時経路 (入力/イベント/描画) の patchset を
優先して、原典 (GE/Valve) との関数単位 diff レビューが効率的。
