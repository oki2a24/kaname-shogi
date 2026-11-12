# MCTSと静止探索の比較CLI実装計画

状態：Task 1・2・3を実装・検証済み。Task 3の必要ファイル範囲を成果物readerまで広げた改訂案は、本人が2026-11-13に明示承認。最終ブランチレビューで見つかったImportant 1件は回帰テスト先行で修正・全体検証済み。Minor 1件は保留記録した。長時間比較の条件・実行案は別途承認を待つ。

> **AIエージェントへの指示:** REQUIRED SUB-SKILL: この計画を実行するには `executing-plans` スキルを使う。

**目標:** MCTS単独と静止探索併用を、同じ一手予算の比較対局で検証できるようにする。

**アーキテクチャ:** 探索木と仮対局を担当するMCTS、候補を再評価する静止探索、比較条件と対局を管理するCLIを接続する。既存の合法手・千日手・静止探索・比較成果物を再利用し、探索と比較実行の責務を保つ。

**技術スタック:** Python 3.14以上、標準ライブラリ、`unittest`、Ruff 0.16.10。

**仕様:** [本人承認済み設計](2026-11-12-mcts-qsearch-comparison-design.md)。

## 共通制約

- Python 3.14以上を維持し、不要な依存関係を追加しない。
- 公開クラス・関数とメソッドのdocstring、およびテストの説明は日本語で記述する。
- テストメソッド名は英語とし、テストの意図を日本語の `why:` コメントで記す。
- 振る舞い変更はテストを先に作り、失敗理由を確認してから最小実装する。
- 現行の通常CLI・USIの方式と選択動作は保持する。
- 長時間比較、通常CLI・USIへの接続、mainへの取り込みは今回の承認範囲に含めない。

## レビューフォーカス

- 対局開始前から局面が反復履歴に含まれる場合、仮着手後も連続して千日手を判定する。
- 時間切れが展開後のプレイアウト中に起きた場合、その未完了結果を訪問数や得点に加えない。
- 合法手がある根局面で完了プレイアウトが0回なら、確保した合法な予備手を返す。
- 同じ盤面でも手番が逆の枝では、その手番側から見たUCT平均成績で応手を選ぶ。
- 256手目の直後に詰みまたは千日手が成立した場合、手数上限の0.5点より終局結果を優先する。

## 共通の実装と検証手順

- [x] `/Users/oki2a24/kaname-shogi` 内の `codex/mcts-qsearch-comparison` で開始。Ruff 0.16.10、Python 3.15.2、Gitフック `.githooks` を確認し、[テスト設計ガイド](../knowledge/test-coverage-review.md)を読んだ。
- [x] 各タスクで、対象の振る舞いが失敗することを確認してから最小実装を行う。関連テストの成功、Refactor要否、独立レビューを確認する。重大な指摘を解消して再検証し、日本語の理由を含むコミットを作る。最終ブランチレビューではImportant 1件をテスト先行で修正し、Deferred Minor 1件を記録した。
- [x] 全体でRuffのimport整理・整形・検査、差分確認、`python3 scripts/run_tests_parallel.py`、固定局面の短い比較CLI操作と成果物の再読込を行う。学習記録に実測とレビュー結果を残す。長時間比較の条件と実行、mainへの取り込みはそれぞれ別途承認を得る。

## タスク 1 MCTS単独の一手選択

**ファイル:**
- 作成: `kaname_shogi/search/mcts.py`
- テスト: `tests/test_mcts.py`

**インターフェース:**
- 消費: `GameRecord.iter_positions()`, `legal_moves(Position)`, `position_after_move(Position, Move)`, `RepetitionTracker`, `SearchControl.check()`。
- 生産: `search_mcts(record: GameRecord, candidates: tuple[Move, ...], rng: random.Random, control: SearchControl) -> MctsResult`。
- `MctsResult` は選択手、中断状態、順位付き根手統計、終局理由別完了プレイアウト数を保持する。根手統計は手・訪問数・得点合計を持つ。得点は勝ち2、引き分け0.5、負け0を整数倍した0/1/2点で蓄積し、平均値は訪問数で正規化する。

- [x] **RED:** `tests/test_mcts.py` に英語名・日本語docstring・`why:` コメントを持つテストを追加した。実装前に書いた8テストは期限切れ時の合法予備手、実戦履歴から続く反復、根側視点への勝敗逆伝播、途中停止の未加算、通常千日手・片側連続王手負け・双方連続王手の未裁定、256手上限と詰み優先を確認した。初回GREEN後、SUPPRESS境界、UCT相手番、根統計順位の3ケースを追加した。
- [x] **RED確認:** `.venv/bin/python -m unittest tests.test_mcts -v` で、MCTSモジュール未実装を理由とする初期8テストの失敗を確認した。追加3ケースのうちUCT相手番と根順位は誤実装注入で期待アサーションが失敗し、SUPPRESS境界は通常GREENで確認した。
- [x] **GREEN:** `kaname_shogi/search/mcts.py` に実戦棋譜から再構成する反復履歴、UCT係数1.0、候補順の枝展開、一様ランダムの合法手プレイアウト、完了試行だけの逆伝播、STOP時の予備手、SUPPRESS時の無応答を実装した。
- [x] **GREEN確認:** `.venv/bin/python -m unittest tests.test_mcts -v` が11件成功。Ruffのimport整理・整形・全体検査、`python3 scripts/run_tests_parallel.py`（1,192件・98モジュール・21.858秒）も成功した。
- [x] **コミット:** 差分・ステージ内容を確認し、`feat: MCTS探索で合法な一手を選択` としてテスト・実装・実施記録をコミットする。本文に、探索中の仮局面と実戦の棋譜を分離し結果の逆伝播を検証する理由を日本語で記す。

## タスク 2 上位2手の静止探索

**ファイル:**
- 作成: `kaname_shogi/search/mcts_quiescence.py`
- テスト: `tests/test_mcts_quiescence.py`

**インターフェース:**
- 消費: タスク1の `MctsResult` と `search_mcts`、既存の `make_quiescence_operations` と静止探索境界。
- 生産: `choose_with_quiescence(position: Position, result: MctsResult, control: SearchControl) -> MctsQuiescenceResult`。
- `MctsQuiescenceResult` は採用手、開始状態、切替有無、静止探索の完了状態を保持する。

- [x] **RED:** `test_requires_twenty_visits_for_both_moves`, `test_accepts_win_rate_gap_at_two_points`, `test_keeps_first_move_when_quiescence_is_incomplete`, `test_switches_only_when_second_move_gains_one_pawn` の4ケースで、20回・2ポイント・未完了復帰・歩1枚境界を独立して検証する。各テストに日本語docstringと`why:` コメントを付ける。追加で実静止探索の候補局面接続も検証した。
- [x] **RED確認:** `.venv/bin/python -m unittest tests.test_mcts_quiescence -v` で、連携モジュール未実装を理由に4ケースの失敗を確認した。
- [x] **GREEN:** 既存静止探索を開始側視点、候補手直後の局面、最大2手、共有する静止探索期限で呼び出し、片方未完了ならMCTS順位へ戻す。
- [x] **GREEN確認:** 専用5件、`tests.test_search_quiescence` 17件、`unittest discover -s tests -p 'test_search_quiescence_boundary.py'` 19件がPASSした。Ruff全体検査も成功した。
- [x] **コミット:** `feat: MCTS候補を静止探索で再評価` としてテスト・実装・実施記録をコミットする。本文に、片方だけの評価で選択が変わらないよう完了した二候補を比較する理由を記す。

## タスク 3 比較CLIと成果物

**ファイル:**
- 変更: `kaname_shogi/movegen.py`, `kaname_shogi/comparison.py`, `kaname_shogi/comparison_io.py`, `kaname_shogi/comparison_result_io.py`, `kaname_shogi/compare_games.py`
- テスト: `tests/test_mcts_comparison.py`

既存実装の責務を確認した結果、当初記載の`comparison.py`・`compare_games.py`だけでは、時間予算をCLI入力・再開条件へ保存できず、MCTSの計測値も成果物の厳密readerで復元できない。そのため、比較専用policyの定義、CLI/conditions/game書出し、既存成果物の再生readerもこのTaskへ含める。通常CLI・USIの選択肢には追加しない。既存方式のJSONと動作は維持し、MCTS方式には識別可能な新しい成果物形式を使って旧形式の読込も維持する。

**インターフェース:**
- 消費: タスク1のMCTS結果とタスク2の再評価結果、既存の `ComparisonConfig`, `ScheduledGame`, `GameResult`, 出力・再開形式。
- 生産: 既存比較CLIからseed・先後・一手時間・方式を固定して二方式の対局を実行し、MCTS完了試行数・256手打ち切り数・静止探索の開始/完了/切替を一手ごとに保存して再読込できる比較結果。

**追加条件と記録:**
- `mcts`と`mcts-quiescence`の二方式だけを比較対象とし、`--move-time-ms`は正の整数で必須とする。既存方式へ時間制御を追加せず、MCTSと既存方式の混在は拒否する。
- MCTS単独は一手予算全体を使う。併用方式は同じ時計原点からMCTSを90%、静止探索を残り10%まで動かす。MCTS上限は`max(1, floor(予算ms × 0.9))`、静止探索の絶対上限は総一手予算とする。1msなどでは整数丸めにより静止探索へ残る時間が0msになり得る。
- 時間予算は新しいconditions v4/v5へ保存して再開条件に含める。v4は逐次、v5はprocess-pool条件で、scalar seedとseed-listのどちらも保持できる。readerは既存v1〜v3を従来どおり受理し、v4/v5では時間予算を復元・照合する。`game`成果物はMCTS統計を追加したv2で保存し、readerは既存v1と新v2の双方を受理する。統計summaryの形式は変えず、各成功手のMCTS統計を局別記録から確認できるようにする。
- `tests/test_mcts_comparison.py` で正の予算・方式制約、同一時計原点と90%/全体上限、先後交換、別予算での再開拒否、MCTS統計の成果物round trip、既存方式との形式互換を確認する。完了後に最大2局・短い一手予算のCLI smoke実行と既存readerでの再読込を行う。

- [x] **RED:** `test_mcts_modes_require_positive_budget`, `test_modes_share_same_start_time_and_total_budget`, `test_mcts_metrics_round_trip_through_comparison_artifacts` で入力境界・90％/100％時計原点・成果物保存再生を検証した。さらに方式間の先後交代、別予算での再開拒否、conditions v4/v5のscalar/seed-list・逐次/process-pool、既存方式互換性、不正計測値拒否のケースを追加し、日本語docstringと`why:`コメントを付けた。
- [x] **RED確認:** `.venv/bin/python -m unittest tests.test_mcts_comparison -v` を実装前に実行し、最初の6テストで比較専用方式未実装の5失敗と、予算フィールド未実装の1エラーを確認した。
- [x] **GREEN:** `run_game` に一手予算と実戦履歴を渡し、同じ時計原点からMCTS単独を全体、併用方式を90%で止め、静止探索を同じ絶対上限へつないだ。時間予算をconditions v4/v5へ保存し、game v2へ完了試行総数・256手上限数・静止探索の開始/完了/切替を記録する。readerはconditions v1〜v5とgame v1/v2を識別し、scalar seedの結果に事前登録目的がない場合は正式分析入口で拒否する。
- [x] **GREEN確認:** 専用7テスト、比較・再開・成果物・MCTS関連130テスト、全体1,204テスト・100モジュール（22.578秒）、Ruff全体検査を実行した。実探索を使う一手10ms・最大1手・先後入替え2局を逐次CLIで実行し、既存readerで条件・局・summaryを再読込した。各局は手数上限で終了した。棋力・勝率の判定は行っていない。
- [x] **コミット:** `feat: MCTS方式を比較CLIへ接続` としてテスト・実装・現在地記録をコミットした。静止探索の時間コストを含む同一予算比較を可能にするため、比較条件と計測値を保存・検証する。

## 実施条件と残りの学習

短い操作確認で動作と時間を確認してから、長時間比較の予算・局面・seed・局数を提示する。対局成績、試行数、静止探索の発動と手の変更を併記する。帰還目標は「コンピュータ将棋における大局観の実現を目指して」の全体学習。

## 最終ブランチレビュー記録

- 対象はブランチ開始点`e9b7d398`からTask 3コミット`60e8a887`まで。初回レビュー判定はCritical 0 / Important 1 / Minor 1、「修正後に可」。
- Importantの期限切れ終局試行加算を、展開直後とプレイアウト途中の2回帰テストで修正。両テストは修正前に訪問数1で失敗し、修正後は未加算で成功した。関連25テスト・Ruff・全体1,206テスト/100モジュールが成功。手順に従って修正後の再レビューは行っていない。
- Deferred Minorは静止探索の各開始境界を個別に壊した場合のテスト検出不足。コード・テストを追加せず保留記録した。
- レビュアーの判断辞退事項: 長時間比較の強さ・予算、通常CLI/USI接続、mainへの取り込み、論文実験の再現性。レビュー後、本人がmainへのローカル統合を別途承認し、`e9b7d398`から`660d3ee2`へfast-forwardした。統合後の全体1,206テスト・100モジュールとRuffが成功し、pushは行っていない。長時間比較と通常CLI/USI接続は未実施。
