# Issue 下書き一式 (FurDra64/wine / FurDra64/proton-ge-custom)

2026-11-29 作成。GitHub コネクタからの issue 作成が 403
(integration に issues write 権限なし) で blocked のため、投稿待ち
の下書きとして保管。権限が付けばこの順で投稿し、最後に epic から
各 issue 番号へリンクする。

---

## 1. [bug] winex11 keyboard layout detection is dead: ckey table never written (valve-graphics-wsi/0001)
対象: FurDra64/wine

`patches/valve-graphics-wsi/0001` の keyboard.c `detect_keyboard_layout()` で
ckey[keyc][i] への書き込み3系統 (XkbTranslateKeySym の書き込み先、
失敗時フォールバック、デッドキー変換) が全て消え、ローカル変数への
変換 + TRACE のみになった。パッチ全体で `ckey[keyc][i] =` は削除行に
しか存在しない。レイアウト自動判定が常に失敗し、非US配列 (日本語等)
でキーが合わない/出ない。

対処: 追加パッチではなく 0001 の keyboard.c 部分を in-place で直す
(プロジェクト方針: 移植忠実度のバグは元パッチを直す)。
受け入れ: 3系統の書き込み復活、apply-patches.sh --check 通過、
キー表完全性チェック (全ゼロ行検出) が入ればそれも通過。

## 2. [bug] Overlay event can silently kill ALL input (ge-em-fixups/0007 + valve-device-input + winex11)
対象: FurDra64/wine

名前付き manual-reset イベント `__wine_steamclient_GameOverlayActivated`
が signaled の間、win32u/message.c が非 injected の全キーボード/
マウス入力を STATUS_SUCCESS で破棄する。同イベントは winex11 の
イベントフィルタ、valve-device-input 側の XInput/dinput/hidclass も
ゲートする。所有者 (Steam) が reset せずに死ぬとセッション全体の
入力が無言で死に、破棄された key-up の補償もなくキーが固まる。
有効条件: 環境変数 WINE_WAYLAND_STEAM_OVERLAY_LAYER (win32u 側)。

これは原典 (Valve/GE) 忠実な設計であり、忠実度ゲートでは検出
できないクラス。対処は3点セット:
- ポリシールール: 自モジュールが所有しない manual-reset イベント
  条件の入力破棄は、原典一致でも DIVERGED-by-policy とする
- fail-open 化 (下書きあり: release 素通し + 一定時間 signaled
  継続で抑制解除)
- signal-and-abandon スモーク: signal した所有プロセスを reset
  せず kill し、入力復帰を assert する受け入れテスト

## 3. [bug] evdev devices silently vanish when SDL is absent/dead (valve-device-input/0001)
対象: FurDra64/wine

winebus bus_udev.c: 非 Steam の evdev デバイスが全て「別バック
エンドに譲る」として生成打ち切り (上流は hidraw 存在時のみ)。
同時に main.c fdo_pnp_dispatch で SDL 初期化の戻り値チェックと
disable_input フォールバックが削除された。SDL が無い/死んだ
ビルドでは evdev のパッド・キーボードが出現しない (hidraw は動く)。

先に決めること: 期待挙動は「上流パリティ (SDL 無しでは出ない)」
か「lnxev フォールバック追加 (出る)」か。この決定で修正内容と
C2 シナリオ2の期待値が決まる。
対処 (パリティの場合): 0001 の main.c 部分を in-place で上流形に
戻す。フォールバック追加の場合は別設計 issue を切る。

## 4. [bug] Second DualSense unlinks the first (ge-ds5-haptic/0014)
対象: FurDra64/wine

winebus main.c `bus_unlink_devices_from_vid_pid()` が vid/pid/usage
一致の全デバイスをループで unlink する。シリアル等の個体識別が
ないため、同型2台目を接続すると1台目の PDO が消える。
対処: unlink 対象を「置き換えられる側の twin」1台に限定する
(原典の single-unlink 形へ in-place 修正)。
受け入れ: umockdev/uhid シナリオ (同一 DualSense 2台) が入れば
回帰テスト化。

## 5. [bug] PROTON_NO_STEAMINPUT is a no-op on hotplug + udev ref leak (ge-wine-wayland/0092)
対象: FurDra64/wine

winebus bus_udev.c `process_monitor_event()` の `!devnode` 分岐
(どうせ無視される経路) に env チェックが移植され、早期 return が
`udev_device_unref` も飛ばす (イベント毎にリーク)。devnode を持つ
Steam 仮想コントローラは通常経路を通るため、この環境変数は
hotplug では効かない。
対処: チェックを udev_add_device 側の正しい位置へ in-place で
移し、unref 漏れを直す。
受け入れ: env を set した状態で Steam 仮想コントローラ (devnode
あり) が出現しないことをシナリオで確認。

## 6. [bug] Wayland input: touch motion inverted (0191), activation NULL check dropped (0299)
対象: FurDra64/wine

- 0191 wayland_touch.c `touch_handle_motion()`: 位置が変わったら
  return し、変わらない時だけ WM_POINTERUPDATE を送る条件反転。
  タッチドラッグが 100% 落ちる。
- 0299 wayland_surface.c `wayland_surface_activate()`: リファクタで
  token の NULL チェックが消失。生成失敗時に NULL を
  xdg_activation_token_v1_add_listener へ渡し、ドライバスレッドが
  落ち得る (起きれば Wayland 入力全滅)。
対処: 両方とも in-place 修正。
受け入れ: headless コンポジタスモーク (C1W) が入ればタッチ移動の
回帰テスト化。

## 7. [bug] Dead Xbox 360 version spoof in lnxev_device_create (valve-device-input/0001)
対象: FurDra64/wine

`desc.version = 0` を入れた直後、既存行 `if (!desc.version)
desc.version = info.id.version;` が実値を書き戻すため、Steam Input
向けの version 偽装が一切効いていない (dead store)。
対処: 偽装を効かせる形に in-place 修正するか、偽装自体を削除して
意図を definition に明記する。
受け入れ: 対象デバイスの descriptor version を assert する
シナリオ (C2) が入ればそこで確認。

## 8. [M1] CI: publish nightly pre-releases from the WOW64 build (Track R)
対象: FurDra64/wine

現行 build.yml は「合否のみ・成果物保存なし」で、実機テストには
毎回ローカルビルドが要る。変更:
- 成功時に install tree を tarball 化し、ローリング pre-release
  `nightly` + 日付付きスナップショット (直近10件) を公開
- BUILD-INFO.txt (ベースSHA、series ハッシュ、有効 patchset、
  ゲート結果) + SHA256SUMS + artifact attestation を同梱
- ベース+series の tree hash が前回と同じならビルドをスキップ
- **公開は push to master / schedule のみに制限** (PR トリガーに
  contents: write を持たせない)。第三者 action は SHA ピン留め
- テスト対象 artifact と release のハッシュ一致を公開条件にする
受け入れ: nightly から落とした tarball が実機で untar して動く。

## 9. [M2] Fast gates pack: deletion/addition audit, generated consistency, manifest & prefix diffs
対象: FurDra64/wine

ビルド不要の高速ゲート群を gate-fast.yml で全 PR に回す:
- scripts/deletion-audit.py: 対応する追加のない削除 (store /
  呼び出し / ガード) を報告。名前付きパターンで「外部イベント
  条件の入力破棄」も検出
- addition audit: 追加された早期 return / stub return / 無条件
  分岐を report-only でリスト化 (原典なし patchset の盲点対策)
- scripts/check-generated.sh: protocol.def 等の再生成一致
- **install tree manifest diff**: make install のファイル一覧を
  ベースと比較 (ビルド系パッチによる DLL 欠落の検出)
- **fresh prefix snapshot diff**: wineboot --init した prefix の
  レジストリ export + ファイル一覧をベースと比較
- DLL export table diff (.spec 切り捨て検出)
- データファイル (NLS/.inf 等) は厳密 Δ で判定
受け入れ: 現行スタックに流して既知バグ (ckey 削除、0007 の
入力破棄パターン) を検出すること。最初は report-only。

## 10. [B2/C1] Module-test baselines + input smoke on the shared build
対象: FurDra64/wine

- 共有ビルド (M1 の成果物) に対して user32 (input/msg)、dinput、
  xinput1_3、win32u のテストを nightly 実行し、ベースラインとの
  新規失敗だけを落とす
- ベースラインは**無パッチのベースでのみ**専用ジョブが生成。
  attestation + run ID 検証 + tests/baselines/ のパス保護
  (CODEOWNERS/ruleset) で手編集を防ぐ。失敗キーはテスト関数名。
  winetest -J (JUnit XML) を使用。unexpected pass も報告する
- GE-Proton 参照列: 同じテストを GE 同梱 Wine でも実行し、
  「スタックだけ落ちて GE では通る」集合を切り出す
- X 環境は Xvfb 素ではなく Xorg dummy driver + fvwm
  (WineHQ CI の実績レシピ)
- C1 XTest スモーク: 注入→到達 assert、JP レイアウト行、
  signal-and-abandon overlay 変種、リーク反復安定性 assert
- C1W: headless コンポジタ (weston/sway headless) + 仮想入力
  protocol での Wayland スモーク
受け入れ: fixture 化した既知バグ (mi 未設定等) を scratch で
再導入して B2/C1 が落ちることを確認。

## 11. [A3/A4] Origin pinning + golden diff (redesigned) + census/triage
対象: FurDra64/wine

設計変更 (レビュー反映) を前提に実装する:
- definition に Origin-Repo/SHA/Range/Base-SHA を宣言し、
  patches/origins.lock を生成 (definition との不一致は fail)。
  valve-* の原典は出所が復元できない可能性があることを許容し、
  divergence-minimizing な SHA 選択は禁止する
- Δ は **series の prefix 累積**で取る (単独 Δ は使わない)
- 判定は clean / drift-only / diverged / **unpairable・conflicted**
  の4値。Δ-hash は認証に使わず、キャッシュキーと同期時の
  不変性チェック専用
- GE 原典の適用は proton-ge-custom の pp-check 機構 (fuzz 適用)
  を流用する
- 同期 (upstream-sync) は PR 経由 + 本ゲート結果の添付を必須化し、
  ベース bump 時の Δ-hash 不変性をチェックする
- センサス完了後に振り分け判断: diverged が変更関数の ~20% 未満
  は in-place 修正、以上は verify-in-the-loop 再移植、利用が薄く
  乖離大は series から落とす検討。FIX の範囲はセンサス前に
  確定しない
- ステータスは base SHA + series ハッシュにキー付けし、変われば
  自動で UNVERIFIED に落ちる。ADAPTED は TAG+期限付き、上限
  (変更関数の30%) 超は自動で DIVERGED 扱い
受け入れ: 原典との乖離が実証済みの fixture バグを diverged と
判定できること (原典忠実なバグは fixture に含めない)。

## 12. [C2] winebus device scenarios, rescoped: umockdev enumeration + uhid feasibility
対象: FurDra64/wine

- 前提確認 (最初に1点だけ): CI 環境で /dev/uhid が使えるか。
  使えれば hidraw シナリオは uhid (hid-tools 方式)、使えなければ
  実機チェックリスト送りと明記する
- umockdev のスコープは列挙レベルに限定 (hidraw ioctl の再現は
  本家の対象外)。シナリオ: (1) evdev パッド通常、(2) SDL 失敗時
  (期待値は issue #3 の決定に従う)、(3) DualSense hidraw+evdev、
  (4) 同一 DualSense 2台 (issue #4 の回帰)、(5) PROTON_NO_STEAMINPUT
  set 時 (issue #5 の回帰)、(6) descriptor assert (issue #7)
- SDL なし/Wayland なし build バリアントでも回す
受け入れ: シナリオ (2)(4)(5) は先行実施を確約し、タイムボックス
は残りの拡張にのみかける。

## 13. [epic] Semantic verification gates + CI releases for the patch stack
対象: FurDra64/wine

背景: 本スタックは安価なモデルによる機械的移植 (数百〜数千
パッチ、適用チェックのみ) で作られ、手作業レビューで意味的
破損11件を実証した (入力系だけでも8件)。既存ゲートは
「パッチが当たるか」しか見ていない。

トラックR (CI リリース化) とトラックV (検証ゲート) の2本立て。
計画書: PLAN-verification-ci.md / PLAN-track-v.md (§7 レビュー
反映まで取り込み済み)。
原則: ゲートは移植ループの外に置く / 検出と強制を分離する /
忠実度と正しさは別物として扱う / テストした物と配る物を同一に
する / 例外は全部理由+期限付き。

子 issue: #1〜#12 (投稿後に番号を差し替え)。
残留リスク (機械化できない): 実ゲーム固有の挙動、タイミング
競合、尤もらしいが間違った定数、ロック順序。

## 14. [smoke] End-to-end boot test of the assembled Proton
対象: FurDra64/proton-ge-custom

wine 側のゲートは submodule までしか見ておらず、protonprep の
自前パッチ層と組み立て後の製品は無検証。CI で: wine nightly を
取得 → protonprep 実行 → prefix 作成 → 自明な PE を1本実行し、
exit code + sentinel を assert する end-to-end スモークを追加
する。組み立て起因の失敗 (ファイル欠落、protonprep の hunk
破損、DLL override の不整合) はこの層でしか捕まらない。
