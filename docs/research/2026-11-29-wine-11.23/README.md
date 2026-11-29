# Wine 11.23 実測引き継ぎ

対応先: #30、#31、親 #33。**このブランチは検証資料のみ**。既存 series には適用せず、master、リリース、Proton の Wine pin は変更していない。

## 再現済み

- 無パッチ WineHQ 11.23（`6a4bd25bb98dd0a840bef4a5ee8e8f4e07f3a987`）と、フォーク 9997f65 の無パッチ派生元（`7384c8babcaa411a0014bf223068a633d7bfa899`）を別にビルドした。適用成功と挙動の成功は別扱い。
- Picasa / X11: 右クリックメニューを外の左クリックで閉じると、別の遅延クリックが XInput2 には届くが Wine のイベントには出ない。フォーク、無パッチ派生元、純正 11.23 で再現。VM で全画面 InputOnly のカーソル制限窓だけ unmap すると次の右クリックが通る。メニュー解放後に既存のカーソル制限を復帰させる小変更で Picasa の外クリック・項目選択後ともに復帰。独立 PE32 プローブでも全画面・狭い ClipCursor の両方で遅延左クリックを修正。#22 の Steam overlay イベントとは別の再現。
- 配布済み 9997f65 では Picasa 専用の `HKCU\Software\Wine\AppDefaults\picasaphotoviewer.exe\X11 Driver` に文字列 `GrabPointer=N` を配置した別 prefix で同じ入力シナリオが通る。透過用ではない。
- ネイティブ Wayland / Weston: stock 11.23 の専用 ARGB 検証は、透明・半透明・不透明とも各 3840/3840 pixel 一致。実 Picasa は `ViewerTransparentBackground=1` の読み取りを確認しても全画面・ウィンドウのいずれも非 layered。汎用アルファ処理が壊れている証拠ではなく、実アプリの透過修正は未確認。
- Media Foundation: stock 11.23 の EOF 直後のリプレイ試験は 152 assertions / 2 failures。別のクリーン checkout に入力修正と Media Foundation の session 部分のみ適用した WoW64 成果物では、実 Picasa とリプレイ試験（255 assertions / 0 failures / 0 skips）が同一アーカイブで通過。アーカイブ SHA-256 `2119c0cbe88143d3509830ff739d774291b3210b6fb6f830ddb6e2861ec5f048`。GitHub Release は未作成。
- サンプル割当は EOF とは別ゲート。CAN_PROVIDE_SAMPLES で stock は音声/映像とも自己確保、旧 0003 を含む検証版は両方呼び出し側確保。合成の in-place 音声スタブは旧版のみ意図したマーカーが sink に届かない。GE の [0140](https://github.com/GloriousEggroll/proton-ge-custom/commit/60bac79e66893e4534bc0248e58508971817ff94) は音声だけ自己確保、映像は従来どおりの分割。別置換 DLL の先行試験でこの pSample と sink payload を観測し、EOF 再試験は 256 assertions / 0 failures。先行割当テストには別の START_OF_STREAM 期待値の誤失敗があったため、その条件を外した対照付き追加試験は別途確認中。実ゲームや D3D-aware デコーダの動作を意味しない。
- Bluetooth: 配布済み 9997f65、隔離 VM、新規 prefix。BlueZ 非稼働 / BlueZ 稼働で物理アダプター 0 の各条件で、winebth の既定 / 無効の起動試験 4/4。物理 BLE/GATT は未試験。

## このディレクトリの資料

- `minimal-11.23.diff`: pristine 11.23 に対する実測時の2ファイル差分。**検証参照用**。旧 0003 のサンプル割当を含むので、そのまま全 overlay や Proton に移植しない。
- `fullscreen-input.c`: 32-bit synthetic Win32 probe。MinGW で `-luser32 -lgdi32`。引数 `fullscreen` または `narrow-clip`。1024×768 の隔離 X11 で左(530,375)、右(510,372)、外の左(370,365)、遅延左(498,380)、次の右(520,380)。最後の popup は位置まで assert し、単純な popup 開始数をパスにしない。
- `check-picasa-trace.py`: ゲストの `timeline`、`xi2.log`、`picasa.log`、`picasa-select.log` を照合する診断。生の XI2 press/release と実際の Wine の ButtonPress、メニュー状態は別に記録する。
- `replay-fixture.diff`: WineHQ 11.23 の mf テストに適用する fixture 部分。既存の mf_test.exe のケース名 `mf` で実行。測定には動画・ゲームバイナリ不要。
- `generate-mf-allocator-fixture.py`: stock ソースを `wine-clean-baseline-11.23/` に置き、`wine-media-audit/allocator-fixture/dlls/mf/tests/` を作った作業ディレクトリから実行する。生成された `mf.c` を既存 mf_test のビルドで使い、環境変数 `WINE_MF_ALLOC_POLICY=stock|old|split` とテスト名 `mf` を渡す。音声/映像それぞれ CAN_PROVIDE、PROVIDES、フラグなし、sink payload を比較する。
- `ge-0140-reference.diff`: GE の出所固定済み参考差分。旧 0003 の割当条件を stock 相当に戻してから使う。EOF 修正とは別に評価する。

## 次にやること

1. #30: WineHQ と候補を同一 Xorg dummy + WM で比較し、実際の対照データと synthetic 回帰を共有ビルドへ載せる。今の環境は Debian QEMU / Xvfb / Openbox、Wayland は nested Weston。WineHQ の CI 環境や実機を代替しない。
2. #31: 全系列の strict 適用は Valve kernel、device-input、native-overrides まで到達。次の Valve graphics WSI がブロッカー。550 hunks の単独分類は前向き 486、逆適用で一致 16、未解決 47、曖昧 1。これは累積適用・動作の合格ではない。DPI / clipping / WSI を原典と比較し、未検証 hunk を一括で落とさない。
3. Wine の full overlay が strict apply → configure → WoW64 build → 該当 runtime gates を通るまで Proton の pin を進めない。Proton 側で移行済み Wine パッチの再追加を避ける。
