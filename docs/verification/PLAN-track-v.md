# トラックV 詳細仕様 (検証ゲート)

2026-11-29 改訂。前提: PLAN-verification-ci.md。
ユーザーの決定を反映:
(1) 移植の忠実度が問題なら追加パッチではなく**元のパッチ自体を直す**。
    原典と一致が証明できる場合のみ追加でよい。
(2) ビルドは**1回だけ**行い、リリースと検証ゲートで共有する。
    ゲートのたびに再ビルドしない。
(3) 今回は**テストが最優先**。順序を組み替える。

---

## 0. 前提の転換: 「機械的移植」は証明できるはず、という原則

本当に機械的な移植なら、移植後のパッチの効果 (Δ) は原典の Δ と
ベース drift 分を除いて一致する。一致しない箇所は、機械的でない
何か (手作業の improvisation) が混入した場所である。検証の中心は
この切り分けにある。

patchset ごとの忠実度ステータスを3値で定義する:

- **MECHANICAL**: Δ が原典 Δ と一致 (drift 除外後)。証明済み。
- **ADAPTED**: 乖離があるが、関数単位で意図が文書化されている
  (新しいベースの API への適応など、正当な乖離)。
- **DIVERGED**: 文書化されていない乖離。バグ容疑として扱う。

「hash 一致」の正確な定義: パッチファイルのバイト列はベースが
違うので一致し得ない。一致を見るのは **Δ-hash** = 正規化した
関数単位の変更効果のハッシュ。これが原典と一致すれば、その
patchset は機械的移植として証明できる。

### 修正方針 (この原則から導かれる)

- DIVERGED がバグの場合 → **元のパッチファイル自体を直す**
  (原典の意味に一致させる)。restore パッチの追加はしない。
- ADAPTED → そのまま。乖離リストは definition / 例外ファイルに残る。
- 原典に無い新しい方針 (例: overlay fail-open) → 移植パッチに
  混ぜず、独立した新規パッチにする。

既存の修正下書き3件への適用:
- ckey 復旧 → valve-graphics-wsi/0001 の keyboard.c 部分を直接
  書き換える形に作り直す (0003 追加案は破棄)。
- SDL 初期化順 → valve-device-input/0001 の main.c 部分を直接
  書き換える (0002 追加案は破棄)。
- overlay fail-open → 原典に無い新方針なので追加パッチ 0076 の
  ままで正しい。

## 1. ビルド共有アーキテクチャ (再ビルドでテスト時間を食わない)

- フルビルドは nightly と「ベース/パッチに変更があった時」だけ。
  判定は tree hash = ベースSHA + patches ツリーのハッシュ。
  無変更なら前回の成果物を再利用し、ビルドもテストもスキップ可。
- 1回のフルビルドの成果物 (install tree) を3者が共有する:
  (a) リリース公開 (トラックR)、(b) モジュールテスト (B2)、
  (c) 入力スモーク (C1)。ゲートは自分のビルドを起動しない。
- PR レーンではフルビルドしない。テキストゲート (フェーズA) のみ。
  コアパスに触る PR だけ、触った DLL の部分ビルド (ccache 前提、
  分単位) を任意で回す。
- テスト実行は成果物に対して行うので、「テストで落ちたビルド」と
  「ユーザーが実機で試すビルド」が同一物になる。これが重要:
  検証した物と配る物が同じでなければ検証に意味がない。

## 2. フェーズA: テキストゲート (ビルド不要)

### A1 削除監査 scripts/deletion-audit.py
- 入力: .patch ファイル群のみ。ツリーもビルドも不要、数秒。
- 検出対象の削除行: (i) 代入・テーブル書き込み等の store、
  (ii) 関数呼び出し、(iii) NULL チェックや早期 return 等のガード、
  (iv) 条件分岐の削除。
- 対応付け: 同一 hunk / 同一関数内に追加された行の中に、同じ
  左辺・同じ呼び出し先・同じ被チェック変数があれば「対応あり」。
  無ければ unpaired-deletion として報告 (ファイル、関数、削除行、
  分類を JSON + PR コメントで出す)。
- 名前付きパターン: 「外部イベント/ハンドルを条件にハードウェア
  入力メッセージを破棄する新規コード」を専用ルールで検出
  (overlay 問題クラス専用)。
- 捕捉できる実証バグ: ckey 書き込み削除 (i)、mi フィールド削除
  (i)、0299 の NULL チェック削除 (iii)、evdev フォールバック
  削除 (iv、部分)。
- 運用: 最初は report-only。コア patchset から fail 化。誤検出率
  20% 超なら fail 化しない (閾値ではなくマッチャを直す)。

### A2 生成ファイル整合性 scripts/check-generated.py
- このゲートの初期対象は build.yml が使用する `tools/make_requests` に限定:
  `server/protocol.def` / `server/*.c` 等の入力から
  `include/wine/server_protocol.h` / `server/request_trace.h` /
  `server/request_handlers.h` を再生成する。configure 等の別生成器は未対象。
- Git の固定 HEAD を一時ディレクトリに展開し、無適用と全 patchset 適用後を別々に比較する。
  独立した2コピー・異なる Perl hash seed での一致と、再実行時の固定点を確認する。
  作業ツリー、成果物、ビルド、ランタイムは変更しない。
- 現在の既知の決定的差分は `scripts/generated-known-drift.json` に記録。
  入力・生成器・全出力の前後ハッシュ完全一致時だけ既知扱いとし、
  未知の決定的差分も report-only。既知扱いは意味的な正しさの証明ではない。
  非決定性、固定点失敗、未検証の生成器ハッシュ、適用失敗は検査未完了 (exit 2)。
- 明示的にレビュー済みの生成器・適用スクリプトのハッシュのみ実行する。
  upstream 更新で変わる場合は実行前にレビューして登録を更新する。
  実生成器を用いた変異テストと JSON のハッシュ証跡を gate-fast.yml に保存する。
- 基準: sync/20261212-9375e13e1e0 の固定 SHA
  `6412bf8f4074ee229683e0c9d69ae3b42361cbda` で全106 patchsets / 649 files を適用し、
  無適用3/3一致・適用後3/3の既知の決定的差分をローカルで確認。
  先行診断 [run 51634444082](https://github.com/CaskPort/wine/actions/runs/51634444082)
  は別の固定 #68 head `a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b` (657 files) で成功。
  両基準の生成入力・生成前後の全ハッシュは同じ。今回の通常 PR の結果とは区別する。

### A3 原典ピン留め + Δ-hash 認証
- definition に Origin-Repo / Origin-SHA / Origin-Range /
  Origin-Base-SHA を宣言 (コア patchset から)。生成ファイル
  patches/origins.lock が機械側の真実で、definition との不一致は
  CI fail。ge-harvest が解決済み SHA を既に持つなら lock の
  生成元はそちら (二重管理禁止)。
- 原典は2系統: ge-* は GE のパッチファイル + GE のピン留め wine
  ベース。valve-* は ValveSoftware/wine 適用済みツリーと上流の
  抽出 diff が原典 (抽出品質に依存する非対称性を明記)。
- ここで patchset ごとに Δ-hash を計算し、MECHANICAL / ADAPTED /
  DIVERGED の初期ステータスを verify-status.json に出す。

### A4 結果 diff (golden diff) scripts/golden-diff.py
- 構築: apply-patches.sh --destdir と --check の shadow tree 機構を
  流用し、golden tree (原典ベース + 原典) と candidate tree
  (新ベース + 移植) を作る。新規の適用基盤は作らない。
- 比較: ファイル単位ではなく関数単位。C 関数の抽出は
  brace-matching スプリッタ + 失敗時は hunk 単位にフォールバック。
  コメント/空白を正規化し、原典ベース→新ベース間の同一関数の
  変化 (drift) を差し引いた残差が diverged。
- 出力: 関数ごとの clean / drift-only / diverged + diverged の
  diff。本文は CI artifact、要約は PR コメント。
- 例外: patches/<set>/golden-exemptions.txt に
  `file :: function :: reason :: expires` 形式、期限切れは fail。
  ADAPTED の文書化先はここ。
- ゲート自身のテスト: 実証バグ11件を fixture 化し、ゲートが
  それらを diverged と判定できることを CI で常時確認する
  (ゲートが壊れたら fixture テストが先に落ちる)。
- ロールアウト: 2週間 report-only → コア patchset から fail 化。
  調整後も diverged 率 30% 超の patchset は advisory のまま。

## 3. フェーズB: ビルドを使うゲート (成果物は §1 の共有ビルド)

### B1 部分ビルド + 警告ゲート (PR レーン用、任意)
- パッチが触ったファイル → make ターゲットの対応表で該当 DLL /
  server だけビルド。server/ や include/ を触ったらフルに切替。
- 警告は触ったファイルに限り -Wmaybe-uninitialized /
  -Wincompatible-pointer-types 等をエラー化。新規警告のみ fail
  (既存警告はベースSHAにキー付けしたベースラインで除外)。

### B2 モジュールテスト (最優先トラックの中核)
- 対象: user32 (input / msg)、dinput、xinput1_3、win32u。
  選定理由: 実機症状 (入力系) を直接カバーし、headless (Xvfb)
  で安定して回るものから始める。全モジュール制覇は狙わない。
- 実行: §1 の共有ビルド成果物に対して nightly 実行。PR では
  回さない (時間確保のため)。コアパス PR のみ任意で対象
  モジュールだけ回す。
- ベースライン: **無パッチのベース**で専用ジョブが生成した
  失敗リストのみが正。tests/baselines/<module>-<baseSHA>.json。
  CI は provenance を機械検証する: 記録されたベースSHAが現在の
  ベースと一致すること、生成元が baseline ジョブであること。
  手編集されたベースラインは弾く。
- 判定: ベースラインに無い新規失敗だけ fail。テストバイナリ
  自体が起動しない場合は常時 fail。
- flake 対策: ベースライン生成時は2回実行し、安定した失敗だけ
  採用。不安定なものは期限付き quarantine リストへ分離し、
  ベースラインには入れない (flake の埋め立て地化を防ぐ)。
- ベース bump 時: モジュール別の失敗増減サマリを自動生成。
  増加が閾値超なら PR に理由記載を要求。逆方向 (ベースラインの
  失敗がパッチ済みで消えた = 上流が吸収した) も報告し、
  patchset 廃棄 (Upstream-Status: accepted) の判断材料にする。
- ラチェット: ベースライン失敗数の推移を週次で記録し、
  緩やかな悪化 (腐敗) を検出する。

### B3 slow レーン gate-slow.yml
- nightly + workflow_dispatch + コアパス PR (非必須から開始)。
  2週間安定したらコアパスのみ必須化。それ以外は必須化しない。

## 4. フェーズC: ランタイムスモーク

### C1 XTest 入力スモーク tests/smoke-input/ (B2 と並ぶ最優先)
- 最小の Win32 アプリ: ウィンドウを開き RawInput 登録し、
  WM_KEYDOWN / WM_MOUSEMOVE / WM_MOUSEBUTTONDOWN と raw
  パケットをファイルに記録して sentinel キーで終了。
- ランナー: 共有ビルド成果物の Wine を Xvfb で起動し、
  xdotool (XTest) でキー・絶対/相対マウス・クリックを注入、
  ログに期待列が現れることを assert。
- overlay 変種: 名前付きイベントを事前に signal した状態で
  起動し、「仕様としての」入力抑制と、reset 後の入力復帰を
  assert。overlay クラスのバグを「見えない危険」から
  「仕様化された振る舞い」に変えるのが目的。
- flake 方針: 固定の余裕あるタイムアウト + 1回だけ再試行。
  flake 率 10% 超なら必須化せず nightly 情報扱いに固定。

### C2 umockdev winebus tests/winebus-umockdev/ (タイムボックス1週間)
- シナリオ: (1) evdev パッド通常、(2) SDL 初期化失敗時の
  evdev パッド (フォールバック削除問題の受け入れテスト)、
  (3) DualSense hidraw+evdev ペア、(4) 同一 DualSense 2台
  (二重 unlink 問題の回帰テスト)。
- wineserver + HID 列挙ツールを umockdev-run 下で起動し、
  期待デバイス集合の出現を assert。
- 1週間でシナリオ1が立たなければ縮小/延期を docs に記録。
  その間、該当クラスは A4 がカバーする。

## 5. 再順序したマイルストーン (テスト最優先版)

| # | 内容 | 規模 | 備考 |
|---|------|------|------|
| M1 | トラックR: nightly リリース + ビルド共有基盤 + 無変更スキップ | S/M | 全ての土台 |
| M2 | A1 削除監査 + A2 生成整合性 + fast レーン | S+M | 安い検出を即常時化 |
| M6' | B2 モジュールテスト + ベースライン運用 | M/L | **前倒し** (旧 M7) |
| M8' | C1 XTest スモーク (+ overlay 変種) | M | **前倒し** (旧 M8) |
| M3 | A3 原典ピン留め + Δ-hash 認証 (コアから) | M | 忠実度の可視化 |
| M4 | A4 golden diff + fixture + 例外機構 | L | DIVERGED の特定 |
| FIX | コア3 patchset の in-place 修正 (ckey / SDL順 / 他に見つかれば) | S/M | M4 の出力で実施 |
| M6 | B1 部分ビルド + 警告ゲート | M | PR レーン高速化 |
| M5 | proton-ge-custom への bump PR | S/M | M1 の後いつでも |
| M9 | C2 umockdev | L | タイムボックス |
| M10 | docs/verification.md + カバレッジ報告 | S | 最後 |

旧計画との差分: B2/C1 を A4 より前に持ってきた (テスト最優先)。
A4 は「どこが機械的でないか」の特定には最強だが、実機症状への
直接の再発防止は B2/C1 が担うため。

## 6. 追加の機械的検証カタログ (2026-11-29 追補)

「テストはなんぼあってもいい」方針での追加分。レーン別。

### 6.1 安い・即効 (テキスト/集計レベル、fast レーン可)
- **stub/FIXME 増分チェック**: モジュールごとに E_NOTIMPL を返す
  stub、FIXME、"not implemented" の数をベースと比較。移植で
  関数が黙って stub 化したら数が増える。数えるだけなので速い。
- **パッチサイズ比トリアージ**: 移植パッチの行数 / 原典パッチの
  行数の比率が極端な patchset を自動で要注意リストへ (切り捨て
  移植の統計的検出)。センサスの優先順位付けに使う。
- **empty-PASS 防止**: pp-check が既にやっている numstat 0 =
  FAILED と逆適用チェックを wine 側ゲートにも輸入。
- **ゲート自身の mutation テスト**: 正常なパッチに「store を1つ
  消す」「条件を反転」「NULL チェックを落とす」変異を自動で
  入れ、各ゲートが検出できることを常時検証する。fixture の
  拡張版で、検証器の検証。

### 6.2 nightly (共有ビルドの成果物で実行)
- **Wine テスト全モジュール展開**: B2 の対象を input 系から
  headless で回る全 dlls/*/tests へ段階的に拡大。判定方式は
  ベースライン差分のまま。
- **Sanitizer ビルド**: ASan/UBSan 有効の別ビルドでモジュール
  テストを実行 (週次でも可)。bluetooth PnP UAF のような
  メモリ破壊クラスの検出。共有ビルドとは別物になるので
  nightly 専用と割り切る。
- **静的解析**: clang --analyze / gcc -fanalyzer を触った
  ファイルに実行し、新規警告のみベースライン差分で判定。
- **入力の性質テスト (property-based)**: XTest でランダムな
  キー/マウス列を注入し、不変条件を assert する:
  (i) KEYDOWN の後は GetAsyncKeyState が立ち、KEYUP で落ちる
  (対称性)、(ii) ボタン状態と最後の motion の整合、
  (iii) GetCursorPos が最後の絶対移動と一致。決め打ちシナリオ
  でなく性質で縛るので、未知の壊れ方に強い。
- **テーブル完全性テスト**: 構築した winex11 からキー変換
  テーブル (keyc2scan / ckey 相当) をダンプし、全ゼロ行や
  未マップ keycode が無いことを assert。ckey クラスを
  個別バグでなくクラスとして封じる。
- **キュー耐性テスト**: server/queue.c を触る変更向けに、
  ハードウェアメッセージを大量投入して喪失数とデッドロック
  不在を assert する stress テスト (watchdog 付き)。
- **カバレッジ報告**: テスト用ビルドで gcov を取り、「パッチで
  変更されたのにテストが踏んでいない関数」の一覧を出す。
  テスト追加の優先順位付け専用 (ゲートにはしない)。

### 6.3 仕組み化 (検出後の機械化)
- **自動 bisect**: 実機で回帰が出たら、nightly スナップショット
  に対して smoke/モジュールテストを条件に git bisect run し、
  原因 patchset まで自動で絞る。
- **ハング診断**: 全テスト実行に全体タイムアウト + ハング時は
  winedbg でバックトレースを採取して失敗として記録する
  (CI タイムアウトで闇に消えるのを防ぐ)。
- **WoW64/32bit 両実行**: 既に i386+x86_64 でビルドしている
  ので、モジュールテストを両 prefix で回し結果を分けて比較。

### 6.4 やらないもの (コスト見合わない)
- API ファジング全般、apitrace 式の描画リプレイ: 構築が重く
  flake の温床。今の損傷クラスには過剰。

## 7. レビュー反映 (2026-11-29, 5方面の high-accuracy レビュー)

レビュー陣: 計画欠陥レビュー / 穴探し / 設計再検討 / 上流手法調査 /
実証バグ11件との突き合わせ (レッドチーム)。骨格 (2トラック、
共有ビルド、ベースライン差分) は維持。以下は設計変更として取り込む。

### 7.1 A4 (golden diff) の再設計 — 4点
1. **Δ は prefix 累積で取る**。patchset N の Δ は「ベース + 先行
   patchset 適用済み」に対する差分として定義する (原典側も同様に
   累積)。単独 Δ は相互作用バグを見逃す上に正常な patchset を
   誤判定する。golden/candidate 両側とも累積構築が要件。
2. **比較に「判定不能」の意味論を持たせる**。関数が #ifdef で
   分断される、ファイル間を移動/改名された、生成コードである、
   drift と移植が同じ行を触って競合する — これらは diverged でも
   clean でもなく **unpairable / conflicted** として別枠で数える。
   件数と割合を出し、黙ってどちらかに寄せない。
3. **Δ-hash は認証には使わない**。drift がある限り忠実な移植でも
   ハッシュは変わる。Δ-hash の用途は (a) キャッシュキー、
   (b) 同期時の不変性チェック (7.3)、(c) 変更検出、に限定する。
   認証は Δ-diff の判定 (clean / drift-only / diverged /
   unpairable) で行う。
4. **GE 原典の適用は pp-check の機構を再利用する**。GE は GNU
   patch + fuzz + 条件付き適用で当てるもので、厳密 git-apply では
   当たらない。「新しい適用基盤は作らない」は撤回し、A4 の
   見積もりに GE 適用ハーネス (pp-check 流用) を含める。

### 7.2 忠実度 ≠ 正しさ — 認証の意味を限定する
- MECHANICAL は「原典に忠実」の証明であって「正しい」の証明では
  ない。overlay 入力破棄 (0007) のように**原典自体が危険な設計**は
  忠実度ゲートでは原理的に捕まらない。verify-status の表示でも
  MECHANICAL を「安全」と誤読させる表現にしない。
- 補完として**ポリシールール**を A1 に追加: 「自モジュールが所有
  しない manual-reset イベントを条件にハードウェア入力を破棄
  するコード」は原典一致でも DIVERGED-by-policy として扱う。
- fixture は「原典との乖離が実証済みのバグ」だけに限定する。
  11件全部を A4 の受け入れテストにすると、原典忠実なバグまで
  検出するようゲートを歪める圧力になる。

### 7.3 安くて効く追加ゲート (フェーズA/M2 に格上げ)
- **install tree manifest diff**: make install のファイル一覧を
  ベースと比較。ビルド系パッチが DLL を黙って落としても
  ビルドは green になる「欠落モジュール盲点」を塞ぐ。最優先級。
- **fresh prefix スナップショット diff**: wineboot --init した
  prefix のレジストリ export + ファイル一覧をベースと比較。
  .inf / レジストリ既定値の汚染 (全 prefix に効く損傷) を捕る。
- **Δ-hash の同期時不変性**: ベース bump だけの同期では全
  patchset の Δ-hash が不変のはず。変わった patchset = 機械的
  イベントに意味変更が紛れ込んだ合図として flag。同期は必ず
  PR 経由 + A1/A4 結果添付をルール化。
- **exports diff**: ビルドした DLL の export テーブルをベースと
  比較 (.spec の切り捨て・改名を機械検出)。
- **データファイルは厳密 Δ**: NLS / .inf / フォント等のデータは
  関数抽出が要らず、drift で説明できない差分は全部 diverged
  としてよい (C より強い判定ができる)。
- **依存なし build バリアント**: SDL / Wayland を欠いた nightly
  ビルドを1本追加し B2 + C2 を回す。CI の deps に libsdl2-dev が
  入っている現状は、evdev/SDL トラップを系統的に隠している。
- **addition audit**: A1 の対向として、追加された早期 return /
  stub return / 無条件分岐を report-only でリスト化。原典なし
  patchset (~140件) の「追加型の改変」盲点を部分的にでも塞ぐ。

### 7.4 ランタイムレーンの穴埋め
- **Wayland ランタイムが皆無だった**。headless コンポジタ
  (weston headless / sway headless) + 仮想キーボード/ポインタ
  protocol でのスモークを C1 の対向として追加 (C1W)。タッチ
  条件反転 (0191) のような Wayland 実行時バグの唯一の受け皿。
- **C1 の X 環境は Xvfb 素ではなく Xorg dummy driver + fvwm**
  にする (WineHQ の GitLab CI の実績レシピ)。WM の有無で
  フォーカス系の挙動が変わるため、素の Xvfb では疑い段階の
  フォーカス競合を踏めない。
- **C1 overlay 変種を作り直す**: 現仕様 (事前に signal して
  文書化された抑制を確認) は、対象 env が Wayland 用で X11
  スモークでは空転する疑いが強い。正しい変種は
  **signal した所有プロセスを reset せずに kill し、入力が
  復帰することを assert** するもの (現行コードは落ち、
  fail-open 修正で通る)。これが overlay クラスの本当の受け入れ
  テスト。
- **リークの反復安定性 assert**: C1/C2 のシナリオで同一操作を
  N 回繰り返し、fd 数・wineserver ハンドル数・RSS が単調増加
  しないことを assert する (unref スキップ型リークの受け皿)。
- **JP レイアウト行**: C1 に XKB_DEFAULT_LAYOUT=jp の行を
  1本追加する (ckey バグの実害は日本語配列で出たため)。

### 7.5 C2 の再定義 (umockdev の実力に合わせる)
- umockdev は列挙と evdev は再現できるが **hidraw の ioctl
  再現は対象外** (本家 README で確認)。公開実績も無い。
  C2 のスコープを「列挙レベル」(どのデバイスが出る/消えるか)
  に限定し、レポート経路は対象外と明記する。
- DualSense 等の hidraw シナリオは **/dev/uhid** (カーネルの
  仮想 HID、hid-tools の実績方式) が本命。ただし CI で
  /dev/uhid が使えるか (権限) が前提条件 — タイムボックスの
  最初にこの1点だけ確認し、使えなければ hidraw シナリオは
  実機チェックリスト送りと正直に決める。
- シナリオ2 (SDL 失敗時) の**期待結果を先に決める**: 上流
  パリティを採るなら「SDL 無しでは evdev は出ない」が正解で、
  テストは「フォールバック追加」という別設計を入れた場合に
  のみ反転する。期待値未定のまま受け入れテストにしない。
- C2 をタイムボックスの人質にしない: シナリオ (2)(4) と
  PROTON_NO_STEAMINPUT 用の (5) は先行実施を確約し、
  タイムボックスは残りの拡張にだけかける。

### 7.6 B2 ベースラインの provenance を実装可能な形に
- 「手編集を弾く」は仕組みの指定が必要: baseline ジョブが
  artifact attestation を出し、コミットされるベースラインには
  run ID + artifact digest を記録。CI は Actions API で
  「その run が baseline workflow で、正しい SHA で、成功」
  したことを検証する。加えて tests/baselines/ に CODEOWNERS /
  ruleset のパス保護をかける。これが無いなら主張は
  「弾く」ではなく「レビューで見える」に格下げする。
- 失敗の同一性はテスト関数名でキー付けする (行番号はベース
  bump のたびにずれる)。winetest の -J (JUnit XML) 出力を
  使えば機械可読な結果がそのまま得られる。
- Wine の todo 文化を取り入れる: ベースライン差分は新規失敗
  だけでなく **unexpected pass** も必ず報告する (上流吸収 =
  patchset 廃棄の合図)。

### 7.7 信頼モデルの規律 (ステータス腐敗防止)
- ステータスは **base SHA + series ハッシュ**にキー付けし、
  どちらか変わったら自動で UNVERIFIED に落ちる。再昇格は
  再判定 (機械コストのみ) でのみ。
- ADAPTED にも理由 TAG (API-DRIFT / INTENTIONAL /
  UPSTREAM-DIFF 等、lint-series と同じ TAG+日付形式) と期限を
  課す。patchset の変更関数の 30% を超える ADAPTED は自動で
  DIVERGED 扱い (再移植候補へ)。
- **30% ルールの反転**: 「diverged 30% 超は advisory のまま」は
  最悪の patchset が最弱の扱いを受ける逆進性があるので廃止。
  30% 超は「直す」ではなく**再移植キュー**行きとする。
- センサス (M4) の直後に**振り分け判断マイルストーン**を置く:
  diverged が変更関数の ~20% 未満なら in-place 修正、以上なら
  verify-in-the-loop 再移植、利用が薄く乖離大なら落とす検討。
  FIX の範囲はセンサス前に確定しない。
- 人間が見る数字は2つだけに絞る: 「origins 宣言済み patchset
  の割合」と「現在ベースで MECHANICAL な patchset の割合」。
  この2つの推移が nightly のカバレッジ指標。
- 例外の総量キャップ (15件) は golden 例外だけでなく
  quarantine・ベースライン差分理由・ADAPTED を合算して数える。
- ツール検証は単体テスト増強ではなく整合性で担う:
  ge-harvest が UP-TO-DATE と言った patchset は A4 でも
  diverged ゼロのはず、というツール判定 vs ゲート判定の
  突き合わせを nightly で行う。

### 7.8 リリース側のセキュリティ (トラックR 修正)
- 公開ステップは **push to master / schedule のみに制限**する
  (PR トリガーで contents: write を持たせない)。
- SHA256SUMS の同梱 + GitHub artifact attestation
  (attest-build-provenance) を公開条件にし、サードパーティ
  action は SHA ピン留め。bump bot のトークンは fine-grained
  で対象リポジトリ + contents/PR のみに絞る。
- R3 の「tarball を proton-ge-custom の入力にする」案は誤り
  (相手はソース submodule をビルドする)。submodule bump PR
  一本に確定し、クロスリポジトリ用のトークン手配を M5 の
  作業項目に明記する。
- テストした物 = 配る物の同一性は、install tree のファイル
  単位ハッシュ manifest で担保する (テスト対象 artifact の
  ハッシュと release のハッシュ一致を公開条件にする)。

### 7.9 上流から輸入する実績手法
- Wine GitLab CI: MR では狭いテスト subset (dinput /
  ntoskrnl)、広い実行は nightly — 計画のレーン分けと同じで
  実績あり。winetest -J の JUnit 出力をベースライン差分に使う。
- Wine の todo 文化: 既知失敗はテスト側に todo として持ち、
  通り始めたら "succeeded inside todo" として見える化する。
- kernel -stable ルール: 原典 ID を成果物自体に記録する、
  適応ポートはクリーンポートと別の高 scrutiny 区分にする —
  計画の Origin 記録と MECHANICAL/ADAPTED 区分の裏付け。
- GE-Proton 自体に機械的検証は存在しない (build+upload のみ)。
  原典から保証は継承できない、という前提の実証になった。
- Δ vs Δ の意味的移植検証は調査範囲で前例なし。新規性ゆえに
  誤検出率の校正データが存在しない — A4 の report-only 期間は
  校正のために必須、と位置付ける。

### 7.10 レッドチーム採点 (実証11件 vs 計画、修正前)
- 堅く捕まる: 5件 (event 二重消費、mi 未設定、ckey、DualSense
  unlink、NULL チェック消失 — いずれも A4/A1 経由)
- 条件付きで捕まる: 3件 (evdev/SDL、C2 の存続次第 / 0092 の
  配置ミス、A4 のみ / タッチ反転、A4 のみで Wayland 実行時は皆無)
- 既存ビルドが捕った (トラックV の功績ではない): 1件 (二重定義)
- 実質ミス: 1件 (Xbox バージョン偽装の dead store — C2 の
  descriptor assert か store-上書き dataflow lint が必要)
- 忠実度モデルでは構造的に見えない: 1件 (overlay — 7.2 と
  7.4 の signal-and-abandon 変種 + ポリシールールで対処)
- A1 の実カバレッジは 11件中 3.5件程度。「一般的な網」という
  売り方はしない。

### 7.11 残留リスク (機械化できないもの、正直な一覧)
- 実ゲームでしか出ない挙動 (rawinput 独占、gamescope、
  アンチチート、game-* patchset の対象タイトル固有挙動)。
  最大の残留クラス。nightly スナップショットでの自動 bisect
  で「発見後の切り分け」だけ短縮できる。
- フォーカス競合等のタイミング/レース。stress の統計的 assert
  で粗いものだけ。flake 隔離の運用がレースを「flake」として
  握りつぶす方向に働く点も自覚する。
- 間違っているが尤もらしい定数 (タイムアウト、スケール係数)。
  仕様が無いので機械照合先が無い。既知の重要定数だけ個別 assert。
- ロック順序の変更。queue stress で一部のみ。
- 原典に無い新規コード全般 (自作ポリシー含む)。origin が無い
  ので差分の当て先が無く、そのポリシー専用の振る舞いテストを
  人間が書くしかない。新規ポリシーには専用テスト必須をルール化
  する (ルール3 の拡張)。

## 8. dot レビュー反映 (2026-11-29, issue #33 のレビューへの合意事項)

dot (OpenAI 系エージェント) の #21〜#33 レビューを受けて合意した
変更。原則: 配布より先に「同じ成果物を実行するゲート」を必須化
する。Muse / dot 間の相談は issue コメントで継続する。

### 8.1 M1 を M1a / M1b / M1c に分割し、公開をゲート後ろに置く
- M1a: 完全な install tree を1回だけパッケージ化して保存する
  (現行 build.yml はコンパイル確認のみで artifact を出していない)。
- M1b: その同一 tarball を展開して #30 の最低限を実行する
  (新規 prefix、32-bit PE、入力回帰)。これが通るまで公開しない。
  入力回帰の最小セットは dot と合意済み (2026-11-29, #33):
  (a) XTest 注入 → user32 メッセージ到達、(b) key down/up の
  対称性、(c) US/JP 切替、(d) overlay 異常終了後の入力復帰。
  Picasa 本体は M1b の必須にはしない (負の対照として別途記録)。
- M1c: 同一 SHA-256 のファイルだけを公開する。公開直前に参照
  SHA と対象 run を検証し、古い run が nightly を巻き戻さない
  ようにする。provenance は digest に加えて repo / workflow /
  ref まで検証する (GitHub 公式手順に従う)。
- ビルド省略キーは base + series だけでなくパッチ実体・ビルド
  手順・依存構成も含める。

### 8.2 受け入れ条件の具体化 (各 issue に反映)
- #22: 受け入れは3シナリオ (正常 open→close / 押下後に
  signal→release / signal→所有者異常終了)。所有プロセスの生存
  確認を本線とし、タイムアウトは安全網。確認は抑制対象の各入口
  (win32u、X11、DInput/XInput/HID) で行い、injected のみの成功
  をパス扱いしない。
- #26: タッチ条件反転と activation NULL は別修正に分ける。
  後者は wayland_surface_activate() の fallback 側ガード +
  トークン生成失敗の注入テスト。タッチは Down → 異なる2回の
  Move → Up の座標・ID・順序まで確認する。
- #23: 初手は上流パリティ (dot 推奨に Muse も同意)。
  フォールバック追加は別仕様・別 PR。SDL 正常/失敗/未ビルド ×
  hidraw 有無で上流と比較表を作る。
- #24: unlink は物理経路などで同一実機と分かる場合だけに限定。
  曖昧なら他機を消さない。A/B 同時接続、A の高速再接続、
  A 抜去後も B のイベント継続を確認する。
- #21: 全ゼロ行検出に加え、XKB の US/JP 切替で JP 固有キーと
  dead-key を X11 注入から Win32 側まで照合する。存在しない
  キーのゼロは失敗扱いしない。
- #30: 比較キーは module + subtest + bitness + backend/構成 +
  正規化した失敗シグネチャ。行番号や全文メッセージを安定 ID に
  しない。timeout / skip / 実行件数減少 / unexpected pass は
  別集計。GE 列は診断用。Picasa 証拠は負の対照に使えるが、
  Xvfb の結果を Xorg dummy CI の合格扱いしない。
- #32: uhid の事前確認は実 runner で open → create → kernel
  event → cleanup まで。umockdev は列挙と広告まで。fail / skip /
  manual を区別し、CI 非対応を「合格」にしない。
- #29: 静的検査 (report-only 開始) と install-tree / prefix 比較
  は分ける。後者は M1a の artifact に乗せる。.spec 差分と実 PE
  export は別物として扱う。prefix の時刻・マシン固有 ID・
  ロケールの揺れは正規化し、無視した項目もログに残す。
- #31: GE 原典の fuzz 再現と候補側の strict apply 成否は混ぜ
  ない。出所不明 / unpairable / conflicted は green にできない
  状態として別集計する。20% / 30% は作業量の目安に留め、入力
  や初期化の重大な1関数を免除しない。比較器のバージョン・
  原典 SHA・前提設定も記録する。
- #27: 優先度低。原典または実機の証拠が出るまでは、無効な
  分岐の除去と現行 descriptor の維持を推奨 (dot 案に同意)。
- #15: ローカル候補が valve-build を越えたことだけで閉じず、
  対象の枝で照合する。
