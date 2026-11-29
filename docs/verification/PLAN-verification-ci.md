# 計画: FurDra64/wine 意味的検証ゲート + CI リリース化

作成: 2026-11-29。前提調査: FINDINGS-wine.md / FINDINGS-wine-input.md
(実証済みの意味的破損11件)、現行 CI/ツール実態調査、設計レビュー。

## 現状 (実態確認済み)

- build.yml: WOW64 ビルド検証のみ。冒頭コメント通り「合否のみ・成果物
  保存なし」。成果物は runner と共に破棄され、実機テストは毎回ローカル
  ビルドが必要。permissions は contents: read で公開自体できない。
  ccache は既に使われている。ビルド deps に libsdl2-dev 含む。
- patch-check.yml: lint-series.sh + apply-patches.sh --check のみ。
  意味の検証はゼロ。
- apply-patches.sh --check は shadow tree に series 順で累積適用する
  仕組みを既に持つ。--destdir (任意ツリーへ適用) と -W (patchset 除外)
  も既にある。→ ゴールデンツリー構築と適用時除外は既存機能で賄える。
- retarget / ge-harvest は --json / --report の機械可読出力を既に持ち、
  ステータス分類 (OK / RETARGETED / CONFLICT / BLOCKED-BY / ABSORBED /
  UP-TO-DATE 等) がある。ge-harvest --write は series.conf を再構築
  する。→ ゲートが series.conf に書き込む設計は移植と必ず競合する。
- lint-series.sh: 「TAG + 日付」形式の機械強制ルールが既に文化として
  ある (NEEDS-REBASE / OBSOLETE / DISABLED / AUDITED)。宣言・例外の
  仕組みはこの流儀に乗せる。
- proton-ge-custom は wine を submodule として取り込み、pp-check.sh が
  その中で wine 側 apply-patches.sh まで実行する。pp-check には
  empty-PASS 検出 (numstat 0 = FAILED、逆適用チェック) という良い
  先行パターンがある。

## 設計原則

1. **ゲートは移植ループの外**。移植ツールは今まで通りバルクで回す。
   ゲートは series.conf / patch / definition / ツールの --json 出力だけ
   を読む。ゲートが落ちても移植は止まらない。
2. **検出と強制の分離**。乖離の検出は移植直後〜CI で非ブロッキングに
   行い、結果は series.conf ではなく生成ファイル
   `patches/verify-status.json` に集約する。強制は「適用/リリース時」
   にだけ効かせる (diverged な patchset は生成した -W 除外リストで
   リリースビルドから外す or 明示フラグ)。
3. **比較はツリー同士ではなく「パッチの効果 (Δ) 同士」**。原典ベースに
   原典を当てた Δ_original と、新ベースに移植を当てた Δ_port を関数
   単位で比べる。ベース drift は各 Δ が自分のベース相対なので相殺
   される。
4. **ベースラインは無パッチのベースからのみ生成**。パッチ済み実行が
   ベースラインを書くことは絶対に禁止 (腐敗とごまかしの防止)。
5. **例外は全部「理由 + 期限 (最大90日)」付き**。lint-series の
   TAG+日付文化と同型にする。期限切れ = ゲート赤。

## トラック R: CI リリース化 (実機テストの痛みを先に取る)

検証トラックと独立に進める。価値が早く出る。

- R1 (S/M): build.yml に公開ステップ追加。成功時に install tree を
  tarball 化 (`wine-furdra-<base短縮SHA>-<run#>.tar.zst`) +
  BUILD-INFO.txt (ベースSHA、series ハッシュ、有効 patchset 一覧、
  ゲート結果サマリ欄)。permissions に contents: write を追加。
  公開先: ローリング pre-release `nightly` (安定URL、資産名に短縮
  SHA を含めて差し替えレース回避) + 日付付きスナップショットを
  直近10件保持 (bisect 用)。
- R2 (S): ベースSHA + series 内容ハッシュが前回と同じならビルド
  自体をスキップ (ccache は既にあるので次善策はこれ)。
- R3 (S/M): proton-ge-custom への流れ込み。現行が submodule 取り込み
  なので、nightly ごとに submodule bump の bot PR を出す方式を第一
  候補にする。代替は wine ソース tarball の URL+SHA をビルド入力に
  する方法。どちらでも wine 単体でもテスト可能にしておく。
- リリース可否: ビルド green + フェーズA green のものだけ nightly を
  更新する。ゲート赤のビルドは UNVERIFIED ラベル付きで別途公開し、
  実機 bisect に使える状態は保つ。

## トラック V: 検証ゲート

### フェーズ A (ビルド不要・高速レーン、全 PR)

- A1 削除監査 (S/M): scripts/deletion-audit.py。パッチ本文だけを解析し、
  「対応する追加のない削除」(代入/テーブル書き込み、関数呼び出し、
  NULL チェック等のガード) を unpaired-deletion として報告。原典が
  無い ~140 patchset の暫定カバーも兼ねる。最初は report-only、
  コア patchset から fail 化。追加ルール: ハードウェア入力を外部
  イベント条件で破棄する新規コードを名前付きパターンで検出
  (overlay イベント問題の再発防止)。
- A2 生成ファイル整合性 (S): protocol.def 等を触るパッチは再生成
  結果と一致することを確認 (build.yml が既に make_requests を回して
  いるので、その差分チェック化)。
- A3 原典ピン留め (M): patchset の definition に Origin-Repo /
  Origin-SHA / Origin-Range / Origin-Base-SHA を追加 (コア ~10
  patchset から)。機械側の真実として patches/origins.lock を生成し、
  definition と lock の不一致は CI fail。ge-harvest が既に GE 側 SHA
  を扱っている場合は lock の生成元をそちらに寄せる (二重管理禁止)。
  注意: 原典は2系統ある。ge-* は GE のパッチファイル+GE のピン留め
  wine ベース、valve-* は ValveSoftware/wine の適用済みツリーからの
  抽出 diff が原典。valve 側の golden は抽出品質に依存する非対称性
  を明記する。
- A4 結果 diff ゲート (L、本命): scripts/golden-diff.py。
  apply-patches.sh --destdir で golden tree (原典ベース+原典) と
  candidate tree (新ベース+移植) を構築し、関数単位で Δ 同士を比較。
  whitespace/コメント正規化後に残る乖離 = diverged。過去の確定バグ
  (ckey 書き込み消失、mi フィールド欠落、タッチ条件反転、NULL
  チェック消失、evdev フォールバック削除) を fixture として
  tests/ に置き、ゲート自身がそれらを検出できることを CI で常時
  検証する。例外は patches/<set>/golden-exemptions.txt に
  関数単位・期限付きで記録。
- A5 fast レーン workflow (S): gate-fast.yml。新規 PR では A1+A2+
  既存 apply チェックを必須、A4 は origins を持つ patchset のみ。
  予算10分、golden tree は origin SHA でキャッシュ。

### フェーズ B (ビルドあり・低速レーン: nightly + dispatch + コアPR)

- B1 部分ビルド + 警告ゲート (M): PR が触った DLL/server だけ
  ビルドし、-Wmaybe-uninitialized / -Wincompatible-pointer-types 等を
  触ったファイルに限りエラー化。新規警告のみ fail (ベースラインは
  ベースSHAにキー付け)。
- B2 モジュールテストのベースライン差分 (M/L): user32 (input/msg)、
  dinput、xinput1_3、win32u のテストを Xvfb で実行。ベースラインは
  無パッチのベースでのみ専用ジョブが生成し、ベース bump PR と同時に
  レビューされる。CI は provenance (記録ベースSHA = 現在のベース
  SHA、生成元が baseline ジョブ) を機械検証し、手編集ベースライン
  を弾く。bump 時はモジュール別の失敗増減サマリを自動生成し、
  増加が閾値を超えたら PR に理由記載を要求。flake は2回実行で
  安定したものだけをベースラインに入れ、不安定なものは期限付き
  quarantine リストへ分離する。逆に「ベースラインにある失敗が
  パッチ済みで消えた」も報告する (上流吸収 = patchset 廃棄の合図、
  既存の Upstream-Status ルールと接続)。
- B3 slow レーン workflow (S): gate-slow.yml。2週間安定するまで
  非必須チェック、安定後にコアパスだけ必須化。

### フェーズ C (ランタイムスモーク)

- C1 XTest 入力スモーク (M): tests/smoke-input/ に最小の Win32
  ログアプリ + Xvfb + xdotool 注入で WM_KEYDOWN / WM_MOUSEMOVE /
  RawInput の到達を assert。overlay イベントを事前に signal する
  変種も用意し、入力ゲートの「仕様化された振る舞い」として固定
  する。flake 率が 10% を超えたら必須化しない (nightly 情報扱い)。
- C2 umockdev winebus (L、タイムボックス1週間): evdev パッド、
  SDL 失敗時の evdev パッド (フォールバック削除問題の受け入れ
  テスト)、DualSense hidraw+evdev、同一 DualSense 2台 (二重
  unlink 問題の回帰テスト) の4シナリオ。最初のシナリオが1週間で
  立たなければ C2 は縮小/延期を docs に記録し、該当クラスは A4 で
  カバーし続ける。

### プロセスルール (TDD-for-ports)

- ルール1: 新規 patchset は new-patchset.sh のテンプレートで Origin
  宣言が必須。既存はコアから段階導入し、未宣言の集合はカバレッジ
  レポートで可視化 (暗黙の穴にしない)。
- ルール2: 移植の受け入れ = (1) 移植前に新ベースでテストベース
  ライン記録 → (2) 移植 → (3) golden diff クリーン or 例外申請済み、
  かつ新規テスト失敗ゼロ or 差分に理由。PR テンプレートのチェック
  項目はこの3点だけに絞る。
- ルール3: 入力を破棄/ゲートするパッチは definition に Input-Gating
  項目 (振る舞いとリセット経路) が必須。A1 のパターン lint が強制。
- ルール4: 例外の棚卸し。週次ジョブが14日以内に切れる例外を単一
  Issue に集約。開いている例外が15件を超えたら、それ自体を停止
  信号として扱う (ステータス疲れ対策)。diverged 件数の推移も
  リリースゲートで報告する (一覧ではなくトレンド)。

## マイルストーン

| # | 内容 | 規模 | 依存 |
|---|------|------|------|
| M1 | R1+R2: nightly リリース公開 + 無変更時スキップ | S/M | なし |
| M2 | A1 削除監査 (report-only) + A2 生成整合性 + A5 fast レーン | S+M | なし |
| M3 | A3 コア patchset の原典ピン留め + origins.lock | M | なし |
| M4 | A4 golden diff + fixture + 例外機構、コアをゲート化 | L | M3 |
| M5 | R3: proton-ge-custom への bump PR 自動化 | S/M | M1 |
| M6 | B1 部分ビルド + 警告ゲート | M | M1 の基盤 |
| M7 | B2 ベースライン運用 + B3 slow レーン、ルール2 施行 | M/L | M6 |
| M8 | C1 XTest スモーク (+ overlay 変種) | M | M6 |
| M9 | C2 umockdev (タイムボックス) | L | M7 |
| M10 | ドキュメント整備 (docs/verification.md) + カバレッジ報告 | S | M4, M7 |

推奨順: M1 と M2 を並行で最初に (実機テストの痛みと、安い検出を
同時に取る)。次に M3→M4、続いて M6→M7→M8、M5 は M1 の直後、
M9 は最後で任意。

## 停止・ロールバック条件

- どのゲートも基盤障害で3回連続 nightly を落としたら自動で
  report-only に戻し、ゲート側のバグとして扱う。
- A4: 調整後もコア patchset の diverged 率が 30% 超なら、それ以上
  の patchset への拡大を止め advisory のままにする (A1+B2 で担う)。
- C1: flake 率 10% 超なら必須化しない。C2: 1週間で立たなければ縮小。
- 全体: ゲートは全て独立 workflow / 独立ジョブで、無効化すれば
  今日のフローに完全に戻る。apply-patches.sh と移植ツール本体には
  一切手を入れない (これが競合回避の保証)。

## 未決事項 (着手前に確認)

1. upstream-sync.yml が移植ツールを CI で回しているか。回している
   なら A4 の実行場所 (移植時 vs ステージ) の費用配分が変わる。
2. ge-harvest が GE 側の解決済み SHA を既にどこかに記録しているか。
   あれば origins.lock はその出力を使う。
3. valve-* の原典抽出 diff の品質 (Valve ツリーと上流の差分抽出が
   そのまま golden になるか、手直しが要るか)。
