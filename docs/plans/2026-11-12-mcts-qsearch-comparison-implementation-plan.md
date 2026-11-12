# MCTSと静止探索の比較CLI実装計画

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
- [ ] 各タスクで、対象の振る舞いが失敗することを確認してから最小実装を行う。関連テストの成功、Refactor要否、独立レビューを確認する。重大な指摘を解消して再検証・再レビューし、日本語の理由を含むコミットを作る。
- [ ] 全体でRuffのimport整理・整形・検査、差分確認、`python3 scripts/run_tests_parallel.py`、固定局面の短い比較CLI操作と成果物の再読込を行う。学習記録に実測とレビュー結果を残す。長時間比較の条件と実行、mainへの取り込みはそれぞれ別途承認を得る。

## タスク 1 MCTS単独の一手選択

**ファイル:**
- 作成: `kaname_shogi/search/mcts.py`
- テスト: `tests/test_mcts.py`

**インターフェース:**
- 消費: `GameRecord.iter_positions()`, `legal_moves(Position)`, `position_after_move(Position, Move)`, `RepetitionTracker`, `SearchControl.check()`。
- 生産: `search_mcts(record: GameRecord, candidates: tuple[Move, ...], rng: random.Random, control: SearchControl) -> MctsResult`。
- `MctsResult` は選択手、中断状態、順位付き根手統計、終局理由別完了プレイアウト数を保持する。根手統計は手・訪問数・得点合計を持つ。得点は勝ち2、引き分け0.5、負け0を整数倍した0/1/2点で蓄積し、平均値は訪問数で正規化する。

- [ ] **RED:** `tests/test_mcts.py` に英語名・日本語docstring・`why:` コメントを持つテストを追加する。`test_returns_first_legal_move_when_stopped_before_playout` は期限切れ前の合法予備手を、`test_records_repetition_from_actual_game_history` は実戦履歴と仮着手の連結を、`test_inverts_reward_for_opponent_turn` は手番視点の反転を、`test_discards_incomplete_playout_on_stop` は途中停止時の未加算をそれぞれ検証する。加えて各反復結果の勝敗、通常千日手、片側連続王手負け、双方連続王手の未裁定、256手上限とその時点の終局優先、候補順の安定性を別テストで確認する。
- [ ] **RED確認:** `.venv/bin/python -m unittest tests.test_mcts -v` を実行し、機能未実装による意図した失敗を確認する。
- [ ] **GREEN:** `kaname_shogi/search/mcts.py` に上記インターフェースを実装する。各反復の局面履歴と反復判定器を分離し、UCT式は論文の式 (1) と係数1.0、プレイアウトの手選択は合法手一様抽選とする。通常停止では完了済み統計を返し、SUPPRESSでは選択手を返さない。
- [ ] **GREEN確認:** `.venv/bin/python -m unittest tests.test_mcts -v` が全件PASSする。
- [ ] **コミット:** 差分・ステージ内容を確認し、`feat: MCTS探索で合法な一手を選択` としてテスト・実装をコミットする。本文に、探索中の仮局面と実戦の棋譜を分離し結果の逆伝播を検証する理由を日本語で記す。

## タスク 2 上位2手の静止探索

**ファイル:**
- 作成: `kaname_shogi/search/mcts_quiescence.py`
- テスト: `tests/test_mcts_quiescence.py`

**インターフェース:**
- 消費: タスク1の `MctsResult` と `search_mcts`、既存の `make_quiescence_operations` と静止探索境界。
- 生産: `choose_with_quiescence(position: Position, result: MctsResult, control: SearchControl) -> MctsQuiescenceResult`。
- `MctsQuiescenceResult` は採用手、開始状態、切替有無、静止探索の完了状態を保持する。

- [ ] **RED:** `test_requires_twenty_visits_for_both_moves`, `test_accepts_win_rate_gap_at_two_points`, `test_keeps_first_move_when_quiescence_is_incomplete`, `test_switches_only_when_second_move_gains_one_pawn` の4ケースで、20回・2ポイント・未完了復帰・歩1枚境界を独立して検証する。各テストに日本語docstringと`why:` コメントを付ける。
- [ ] **RED確認:** `.venv/bin/python -m unittest tests.test_mcts_quiescence -v` で仕様に対する失敗を確認する。
- [ ] **GREEN:** 既存静止探索を開始側視点、候補手直後の局面、最大2手、同一の静止探索期限で呼び出し、片方未完了ならMCTS順位へ戻す。
- [ ] **GREEN確認:** `.venv/bin/python -m unittest tests.test_mcts_quiescence -v` が全件PASSする。
- [ ] **コミット:** `feat: MCTS候補を静止探索で再評価` としてテスト・実装をコミットする。本文に、片方だけの評価で選択が変わらないよう完了した二候補を比較する理由を記す。

## タスク 3 比較CLIと成果物

**ファイル:**
- 変更: `kaname_shogi/comparison.py`, `kaname_shogi/compare_games.py`
- テスト: `tests/test_mcts_comparison.py`

**インターフェース:**
- 消費: タスク1のMCTS結果とタスク2の再評価結果、既存の `ComparisonConfig`, `ScheduledGame`, `GameResult`, 出力・再開形式。
- 生産: 既存比較CLIからseed・先後・一手時間・方式を固定して二方式の対局を実行し、既存の成果物パイプラインで再読込可能な比較結果。

- [ ] **RED:** `test_mcts_modes_require_positive_budget`, `test_modes_share_same_start_time_and_total_budget`, `test_mcts_game_round_trips_through_existing_artifact` で入力境界・90％/100％時計原点・成果物保存再生を検証する。方式間の先後交代、異なる予算条件での再開拒否、既存方式の互換性にも独立したケースを置き、日本語docstringと`why:`コメントを付ける。
- [ ] **RED確認:** `.venv/bin/python -m unittest tests.test_mcts_comparison -v` で仕様に対する失敗を確認する。
- [ ] **GREEN:** `run_game` の探索呼び出しへ一手予算と履歴を渡す。併用方式は一手時計の同じ原点を使い、予算90％でMCTSを止め、残り10％を静止探索へ渡す。比較条件のhash/restart同一性へ時間予算を含め、既存方式の直列化・既定動作を保つ。測定結果へ完了プレイアウト、上限打ち切り、静止探索の開始・完了・切替を記録する。
- [ ] **GREEN確認:** 専用テスト、比較成果物・再開・分析の関連テストを実行する。
- [ ] **コミット:** `feat: MCTS方式を比較CLIへ接続` としてテスト・実装をコミットする。本文に、静止探索の時間コストを含む同一予算比較を可能にする理由を記す。

## 実施条件と残りの学習

短い操作確認で動作と時間を確認してから、長時間比較の予算・局面・seed・局数を提示する。対局成績、試行数、静止探索の発動と手の変更を併記する。帰還目標は「コンピュータ将棋における大局観の実現を目指して」の全体学習。
