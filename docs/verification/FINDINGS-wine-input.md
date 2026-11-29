# FurDra64/wine 入力経路レビュー (2026-11-29, 第2次)

実機症状「マウス・キーボード・パッドが反応しない」に絞り、series.conf で
有効な入力系 patchset を精読した結果。検証はパッチ本文と同一リポジトリの
base ツリー、ValveSoftware/wine proton_11.0 との突き合わせによる。

## 実証済み (パッチ本文から確定)

### 入力全体が死ぬ系
1. **ge-em-fixups/0007 — Steam overlay イベントで全ハードウェア入力を破棄**
   win32u/message.c の server_send_hardware_message 冒頭で、名前付き
   イベント `__wine_steamclient_GameOverlayActivated` が signaled の間、
   非 injected の全キーボード/マウス入力を STATUS_SUCCESS で黙って捨てる。
   イベントは manual-reset で外部 (Steam) 所有。stuck signaled になると
   セッション全体の入力が無言で死ぬ。overlay 中に捨てられた key-up の
   補償もなく、閉じた後もキーが押されっぱなしになる。
   有効化条件: 環境変数 WINE_WAYLAND_STEAM_OVERLAY_LAYER。
   同じイベントは valve-device-input 側で XInput / dinput / hidclass の
   入力もゲートしており、固まるとパッドが全面停止する (Valve 由来の
   設計だが単一障害点)。winex11/event.c 側にも同じ判定がある。

2. **valve-device-input/0001 — evdev デバイスが SDL 前提にされ、失敗時フォールバック削除**
   winebus bus_udev.c: 非 Steam の evdev デバイスは全て「別バックエンドに
   譲る」として生成を打ち切る (上流は hidraw 存在時のみ)。同時に
   main.c fdo_pnp_dispatch で SDL 初期化の戻り値チェックと
   disable_input フォールバックが削除された。SDL が無い/死んだビルド
   では evdev のパッド・キーボードが全部出現しない (hidraw は動く)。

### キーボード
3. **valve-graphics-wsi/0001 — レイアウト検出テーブル ckey への書き込みが消失**
   winex11/keyboard.c detect_keyboard_layout: XkbTranslateKeySym の
   書き込み先・失敗時フォールバック・デッドキー変換の3系統が全て消え、
   ローカル変数への変換 + TRACE のみになった。ckey は全ゼロのまま
   レイアウト照合に使われるため自動判定が常に失敗する。非US配列
   (日本語配列含む) でキーが合わない/出ない症状に直結。

### パッド
4. **ge-ds5-haptic/0014 — 2台目の DualSense が1台目を unlink する**
   winebus main.c bus_unlink_devices_from_vid_pid が vid/pid/usage の
   一致する全デバイスをループで unlink する。シリアル等の個体識別が
   ないため、同型2台目を挿すと1台目の PDO が消える。

5. **ge-wine-wayland/0092 — PROTON_NO_STEAMINPUT の判定が死ブランチ内**
   winebus bus_udev.c process_monitor_event の !devnode 分岐 (どうせ
   無視される経路) に判定が移植され、早期 return が udev_device_unref
   も飛ばす (リーク)。devnode を持つ Steam 仮想コントローラは
   通常経路を通るため、この環境変数は hotplug では効かない。
   なお PR #20 の close(fd) 削除は正しい修正だった (反転ではない)。

6. **valve-device-input/0001 — Xbox 360 pad の version 偽装が即上書きされる死コード**
   lnxev_device_create で desc.version = 0 を入れた直後、既存行
   `if (!desc.version) desc.version = info.id.version;` が実値を戻す。
   Steam Input の個体識別がずれる可能性。

### タッチ (Wayland)
7. **ge-wine-wayland/0191 — タッチ移動の条件が反転**
   wayland_touch.c touch_handle_motion: 位置が変わったら return し、
   変わらなかった時だけ WM_POINTERUPDATE を送る。タッチドラッグは
   100% 落ちる。

8. **ge-wine-wayland/0299 — xdg activation token の NULL チェック消失**
   wayland_surface_activate のリファクタで NULL チェックが落ち、
   token 生成失敗時に NULL を add_listener へ渡してドライバ
   スレッドが落ち得る (起きれば Wayland 入力全体が死ぬ)。低確率。

## 疑い (静的には確定できない)
- ge-wine-wayland/0196 フォーカス競合: keyboard-leave 処理が新しい
  フォアグラウンドを NULL で上書きし得る。フォーカスが入らなければ
  「キーもマウスも反応しない」見え方になる。
- ge-wine-wayland 0089+0241: confined (非 locked) ポインタで絶対移動と
  相対移動を二重に送る可能性 (マウスが二倍速/ドリフト)。
- valve-runtime-server/0001: タッチ→マウスエミュレーションが
  クライアント駆動の新リクエスト依存に変更。相手側が欠けると
  タッチのクリックだけ死ぬ。
- winex11 mouse.c (valve-graphics-wsi/0001): RawMotion の X/Y 軸モード
  不一致で raw motion 全拒否にするガード。仮想マウス/タブレットで
  踏みやすい。
- ge-em-fixups/0001: SNI トレイメニュー位置が最大1.5秒 NtUserGetCursorPos
  を全プロセスで上書きする。

## 問題なしと確認できたもの
- PR #4 (ds5 devnotify): Valve 本家の steam_input_devnotify を特定し
  突き合わせた結果、当該コールサイトでは等価な inline 化だった。
  前回の「疑い」は撤回する。
- ge-staging-winex11-fixed-scancodes: テーブル破損なし (大半は上流
  取り込み済みで no-op 化済み)。
- ge-game-maplestory-spi-stickykeys-filterkeys、dpi-hosting-behavior:
  入力状態を壊す要素なし。
- valve-kernel/0002 (WoW64 loader fallback): 健全 (第1次報告)。

## 未検証のまま残っているもの
- ge-wineland-child-rendering/0089 の raw_dpi 型変更 (struct ratio 化) と
  get_win_monitor_dpi のシグネチャ整合。
- valve-graphics-wsi/0001 の winex11 以外の大部分 (4.2MB の大半は
  グラフィクス/WSI で、入力ファイル分のみ精読)。
