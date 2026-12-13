# 研究Cの局面重み付け実装計画

> **AIエージェントへの指示**　実装計画の明示承認後に、実行方法に応じて `executing-plans` または `subagent-driven-development` を使用する。下のチェックボックスで追跡する。

**目標**　研究Bの学習条件で局面の重みだけを変え、対局成績で重み付けを選び、未使用の開始局面で一度確認できる開発用実験を作る。

**構成**　研究Bの比較末尾と係数更新を再利用する。学習結果の係数を開発用の比較方式として既存の対局・再開・棋譜照合に接続し、研究Cの入口が入力準備と候補選定・最終集計を担当する。

**技術**　Python 3.14以上、標準ライブラリ、unittest、固定版Ruff。既存のCSA・比較JSONを用いる。

**仕様**　[本人承認済み設計](2026-12-11-training-position-weight-research-design.md)

本人は2026-12-11に本計画を承認し、このチャットで段階ごとに実装・検証・独立レビューを行うと指定した。本比較の実行承認は短い動作確認と見積もりの提示後。

## 全タスク共通

- 実装は `/Users/oki2a24/kaname-shogi` の `codex/training-position-weight-research` ブランチで行う。作成前に既存ブランチ・ステージ・未追跡物・現在のHEADを確認する。通常CLI・USIの方式、研究Bの既存CLIとそのJSON、既存比較の読込可能な成果物を維持する。
- 各振る舞いのRedは期待値との差で確認する。新設モジュール・テストの読込失敗で止まる場合は最小の入口を用意して再実行する。最小実装、Green、Refactorの要否確認、独立レビューを行う。重大度と対応は学習記録に追記する。
- Ruff固定版、Python版、`core.hooksPath=.githooks` を確認する。Python変更時は必要なimport整理、Ruff整形・lint、差分確認、関連テストを実行し、下記の関心ごとにローカルコミットを分ける。最後に `.venv/bin/python scripts/run_tests_parallel.py` を実行する。
- 実データによる学習・本比較は、実装・短い動作確認後に、入力一覧・出力先・実測に基づく所要時間の見積もりを示して別途承認を得てから開始する。

## レビューで確認する失敗経路

| 条件 | 期待する振る舞い | 担当 |
| --- | --- | --- |
| 重み2が一部の比較組にしか掛からない、または重み1で研究Bとずれる | その局面の全比較組へ掛け、均等時は研究Bと同じ更新履歴を得る | 1 |
| 棋譜の改変、両区分をまたぐ局面の重複 | 入力一覧との不一致を拒否し、重複局面は次の手数を調べる。候補不足なら対局前に停止する | 3 |
| 係数が先後入替えで固定の側に残る、旧成果物に新方式の項目が混入する | 係数を方式に追従させ、旧比較の方式別集計形を維持する | 2 |
| 再開時に候補・局面・seed・局結果が変わる | 保存した条件で照合し、未完了局だけを既存の比較CLIで再開する | 2・3 |
| 不完了や未裁定が勝敗扱いになる、選定と最終を合算する | 故障・中断は判定保留。未裁定は下限・上限で扱い、別々に集計する | 3 |

## タスク1　研究Bの学習器で局面の重みを扱う

**変更**　`kaname_shogi/evaluation_weight_research.py` と `tests/test_evaluation_weight_research.py`。

- [x] 局面に属する全比較組へ重みが掛かる合成例を追加する。駒得差0で棋譜手の安全度差が他の手より1高い比較組と、1低い比較組を各一つ用意する。前者だけを重み3にすると係数1の損失は2、係数0は4で係数1を選ぶ。重みが全て1の場合の更新・損失・停止履歴、比較組が空の場合、21手目と91手目のメタデータも確認する。
- [x] `.venv/bin/python -m unittest discover -s tests -p 'test_evaluation_weight_research.py' -v` で新契約が失敗することを確認する。
- [x] `WeightedPairs = tuple[tuple[Pairs, int], ...]` を使う `learn_weighted(get_groups: Callable[[int], WeightedPairs]) -> tuple[list[Update], str]` を実装する。各局面の比較組の損失和に重みを掛け、同点規則と停止規則は一か所で共有する。履歴の比較組数は重みを掛ける前の件数。既存 `learn(get_pairs)` は重み1としてこれを呼び、`update_weight` の公開契約も維持する。
- [x] `collect_samples(games: Iterable[InputGame], counts: SampleCounts) -> Iterator[TrainingSample]` を追加する。`TrainingSample` は既存の `Example`、着手済み手数 `ply`、記録着手数 `total_plies` を持つ。採取と除外を共有し、既存 `collect_examples` には `Example` を従来順で返す。既存の `sampled_moves` の戻り値も保つ。
- [x] 同じテストでGreen、研究Bの既存JSON契約、Refactorの要否を確認する。独立レビュー後、この単位を `feat: 学習局面ごとの重みを扱う` としてコミットする。

## タスク2　学習後の係数で既存の比較対局を動かす

**変更**　`kaname_shogi/movegen.py`、`kaname_shogi/evaluation_weight_research.py`、`kaname_shogi/comparison.py`、`kaname_shogi/comparison_io.py`、`kaname_shogi/comparison_result_io.py`。テストは `tests/test_training_position_weight_comparison.py` と既存の比較テスト。

- [x] 比較CLIの入口で異なる二係数を受理し、連続する二局で方式と係数が先後交換に追従するテストを追加する。安全度係数で選択手が変わる固定局面を使い、研究Bの深さ2の期待手と照合する。終局値を通常点で上書きしないこと、同点時に合法手順の先頭を採ることも確認する。
- [x] 条件JSONの有効値（深さ2・駒得10・指定安全度係数）と、実プロセスの一組を既存ローダーで再読込できることをテストする。完了済み一局を保持して欠けた一局だけを再開でき、係数変更で再開を拒むこと、旧方式の集計項目に新方式が混入しないことも確認する。
- [x] 新規のテストモジュールを `.venv/bin/python -m unittest discover -s tests -p 'test_training_position_weight_comparison.py' -v` で実行し、方式未受理など狙ったRedを確認する。
- [x] 安全度係数0〜8に対応する比較専用の方式を既存の `MoveSelectionPolicy` に追加する。保存用IDは `research-c-depth2-safety-0`〜`research-c-depth2-safety-8`。係数・IDの対応は比較側の一か所で定義し、CLIの名前解析、保存、再読込、既存方式の集計順へ同じ対応を使う。新方式は対局に含まれる場合だけ方式別集計へ追加する。通常メニューとUSIの登録は変更しない。
- [x] `choose_research_move(position: Position, weight: int) -> Move | None` を研究Bのモジュールに追加し、`collect_candidates` と `choose_reply` を用いて元の手番側が最大となる最初の手を選ぶ。研究Bの `_matches` と最良手の選定を共有する。比較の `run_game` から比較専用方式に限り呼び、既存の終局・履歴・ログ・保存・再開経路を使う。
- [x] 新規テストと `.venv/bin/python -m unittest discover -s tests -p 'test_*comparison*.py' -v` を実行しGreenを確認する。今後のコマンド例の方式名を `.venv/bin/python -m kaname_shogi.compare_games --help` で照合する。独立レビュー後、`feat: 研究Cの評価係数を比較対局に接続する` としてコミットする。

## タスク3　実験の準備、候補選定と独立した最終集計

**作成**　`kaname_shogi/training_position_weight_research.py` と `tests/test_training_position_weight_research.py`。開発用入口はこのモジュールに置く。研究Bの収集・学習と、既存の `comparison_io`、`comparison_seeds`、`comparison_result_io`、`comparison_analysis` を利用する。

- [x] `progress_band(ply: int, total_plies: int) -> int` のテストを追加する。総着手30で着手済み9、10、19、20が順に0、1、1、2。重み表は `uniform=(1,1,1)`、`late=(1,1,2)`、`early=(2,1,1)` と固定する。
- [x] 準備と集計のテストを追加する。入力と照合資料のハッシュ違い、16手で区分をまたいで重複した場合の18手への移動、候補不足、同じ係数の比較省略、候補間の同一係数、同点、下限ちょうど50%、故障・欠損・結果取り違え、最終比較の選定成績混入を行使する。
- [x] `.venv/bin/python -m unittest discover -s tests -p 'test_training_position_weight_research.py' -v` で狙ったRedを確認する。
- [x] `prepare(directory: Path, reference: Path, output_dir: Path) -> None` を実装する。参照JSONそのもののSHA-256を研究Bの記録値 `4da8861ef74a599ce9c69c6e87ad88398035c3c92f5a0263ad7801a50f3edb6b` と照合し、次に合法再生済み96局の名前・SHA-256・区分を比較する。学習例は48局から一度だけ収集し、各候補の全更新履歴・最終更新係数・停止理由・区分別の局面数と比較組数・除外件数を保存する。fixtureは参照照合以降の入力処理を合成資料で試す。
- [x] 準備では選定・最終それぞれの比較局面JSONと種一覧を既存形式で作る。棋譜の着手列を `format_usi_move` で変換し、局面JSONは既存の合法再生検査を通す。種一覧は `generate_seed_plan` を使い、両方とも `pilot` を指定する。研究Cの最終比較でも既存の統計判定は使わず、未裁定由来の得点幅を独自に報告するためである。選定・最終の局面セットと種一覧はそれぞれ `{selection,final}-positions.json` と `{selection,final}-seeds.json` として保存する。学習結果、各候補の代表と方式ID、開始局面の由来、比較条件、全選定候補および最終比較候補の予定と入力ファイルのSHA-256を `manifest.json` に記録する。出力先は新規に限り、manifestは全準備成功後に原子的に確定する。不完全な準備先は対局に使えない。
- [x] `select(output_dir: Path) -> dict` でmanifestのハッシュと各比較の条件・種一覧・係数・予定を照合し、`load_completed_comparison` による合法再生を経て `selection.json` を原子的に保存する。対局は `selection-late/`、`selection-early/` のうち必要なものだけ。均等との同一係数は比較せず、候補同士の同一係数はlateの成績を共有する。 `game_score_bounds` と `make_pair_score` を使い、Fractionで下限が1/2を超える候補だけを順位付けする。最高下限が同じ場合はlateを採る。
- [x] `summarize_final(output_dir: Path) -> dict` では選定結果を保存済み局から再照合し、選定済み候補と均等基準の `final/` だけを集計する。候補なしの場合は省略理由を出力する。候補ありの場合は勝・負・確定引き分け・未裁定、先後別件数、組ごとの得点幅、全体の上下限と設計の判定を `research-summary.json` に保存する。選定結果が再集計と一致しないか事前に記録したハッシュが違う場合は失敗し、成功集計を上書きしない。
- [x] 新規テストと研究B・比較関連テストを再実行する。独立レビュー後、`feat: 研究Cの候補選定と最終比較を集計する` としてコミットする。

## 実行と検証

- [x] 実装後、まず一時出力先と合成データで `prepare`、既存比較CLI、`select`、`summarize` を確認する。別途、係数の異なる方式を先後交換させる短い実プロセス比較で、両側の着手・終局・再開・合法再生を確認する。この短い比較は本結果に含めない。
- [x] 全体テスト、Ruff、差分検査、ブランチ全体の独立レビューを行う。既存の未追跡データへの変更がないことを確認する。
- [x] 本実行の承認後、以下の操作を行う。均等と異なる候補が2つなら選定96局、1つなら48局、なければ0局。選定を通過した場合だけ最終48局を行う。

```sh
research_c_run=/private/tmp/kaname-research-c-2026-12-11
.venv/bin/python -m kaname_shogi.training_position_weight_research prepare \
  --directory /tmp/kaname-research-b/heldout \
  --reference /tmp/kaname-research-b/result.json --output-dir "$research_c_run"
.venv/bin/python -m kaname_shogi.compare_games \
  --baseline "$uniform_policy" --candidate "$candidate_policy" \
  --positions "$research_c_run/selection-positions.json" --pairs-per-position 1 \
  --seed-list "$research_c_run/selection-seeds.json" --max-plies 256 --workers 4 \
  --output-dir "$research_c_run/selection-$candidate_id"
.venv/bin/python -m kaname_shogi.training_position_weight_research select --output-dir "$research_c_run"
.venv/bin/python -m kaname_shogi.compare_games \
  --baseline "$uniform_policy" --candidate "$selected_policy" \
  --positions "$research_c_run/final-positions.json" --pairs-per-position 1 \
  --seed-list "$research_c_run/final-seeds.json" --max-plies 256 --workers 4 \
  --output-dir "$research_c_run/final"
.venv/bin/python -m kaname_shogi.training_position_weight_research summarize --output-dir "$research_c_run"
```

`uniform_policy`、`candidate_policy`、`candidate_id` はmanifestの値を使い、選定の比較コマンドは実施対象ごとに一度呼ぶ。`selected_policy` は `selection.json` の値を使い、候補なしなら最終の比較コマンドを省く。停止後の対局は同じコマンドへ `--resume` を加え、同じ出力先・条件・worker数で再開する。出力先が既存の場合、準備を上書きしない。進捗と完了時の照合はAGENTS.mdの長時間実行規則に従う。

- [x] 予定局と完了局の対応、係数と先後、開始局面、棋譜の合法再生、得点幅を確認し、実際に実行した局数と省略理由を学習記録へ追記する。既存条件と切り分けて結果の適用範囲を記録し、学習記録と再開案内の更新をコミットする。

- [x] mainへの取り込みは本人の別承認後に取り込み先で検証する。
