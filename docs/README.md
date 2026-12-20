# kaname-shogi 文書案内

## この索引の使い方

この索引は、すべての文書を最初から順番に読むための一覧ではありません。
知りたいことに合う文書だけを選び、現在の情報と過去の経緯を混同せずに読むための入口です。

## 目的別の読み方

- 現在できることと使い方を知る：ルートの [README](../README.md)
- ShogiHomeへの接続・対局手順を知る：[ShogiHome接続手順書](shogihome-connection-guide.md)
- 作業を再開する：現在のGit状態と[再開案内](resume.md)を照合する。必要な仕様・計画・知識・学習記録はこの索引から現在テーマに応じて選ぶ。ルートの [README](../README.md) は機能・使い方・開発環境を確認するときに読む。引き継ぎはテーマ開始時点の背景として読む
- 期限付きの保全整理を再開する：[再開案内](resume.md)でAsia/Tokyoの現在日付と次の判定日を確認し、[整理の再開条件・検証手順](handover-residual-artifact-cleanup.md)に従う
- 文書整理・保守を行う：[文書更新ガイド](documentation-guide.md)と[文書整理スキル](../.agents/skills/documentation-maintenance/SKILL.md)
- 現在の確定仕様を調べる：下のテーマ別索引から対応する知識メモ
- 学習完了した教科書を見直す：[教科書（HTML、デモ付き）](textbook/README.md)（第1冊・第2冊）
- 判断理由や学習の経緯を調べる：対応する学習記録
- 実装する：承認済みの設計仕様、実装計画、関連コード、関連テスト

AIは最初からすべての学習記録、設計書、実装計画、引き継ぎを読みません。テーマ別索引から現在の確定知識と設計を選び、判断理由が必要になったときだけ学習記録や過去の引き継ぎへ進みます。過去の文書にあるGit状態、テスト件数、次の行動は、その時点の記録であって現在値ではありません。

## 文書種別の役割

| 文書 | 主な役割 | 主な読み手 | 読むタイミング | 更新契機 | 情報の性質 |
| --- | --- | --- | --- | --- | --- |
| ルートの `README.md` | 現在の概要と利用方法 | 初めて訪れた人、利用者 | 最初 | 利用方法または主要機能が変わったとき | 現在情報 |
| `docs/README.md` | 文書の地図と選択的な読み方 | 人間、AI | 詳細文書を探すとき | 各テーマの完了時 | 現在の入口と履歴への索引 |
| `docs/resume.md` | 現在の作業を再開する短い入口 | 人間、AI | セッション再開時 | 現在地・承認段階・未完了事項が変わったとき | 現在情報 |
| `docs/handover-*.md` | 対応テーマ開始時点の物理状態と再開手順 | 作業を引き継ぐ人、AI | 対応テーマの再開時、経緯確認時 | 次テーマを新しいセッションへ引き継ぐとき | 作成時点の情報 |
| `docs/knowledge/` | 現在の確定知識と実装上の参照事項 | 実装・保守を行う人、AI | 現在仕様を確認するとき | 確定知識が追加・変更されたとき | 現在の確定知識 |
| `docs/learning/` | 回答、合意、実施、レビュー、振り返り | 学習者、判断経緯を調べる人、AI | なぜその判断になったか調べるとき | 各学習回の進行時と完了時 | 学習と判断の履歴 |
| `docs/plans/*-design.md` | 設計案・仕様と判断履歴 | 本人、実装担当 | 設計レビュー時、実装前 | 設計案作成時と設計修正時 | 未承認案と承認済み仕様がある。各文書の承認状態を確認 |
| `docs/plans/` の実施・実装計画 | 設計を実行する手順と検証方法 | 実装担当 | 作成後に本人の承認を得てから実行 | 計画作成時、実際との差異が生じたとき | 計画案・承認・実施記録を区別する |
| `docs/design/` | 初期段階の設計 | 経緯を調べる人、AI | 初期実装の判断を調べるとき | 原則として更新しない | 初期設計の履歴 |
| `docs/02-project-direction.md` | 長期的な方向と節目の判断 | 本人、AI | 次テーマの選定時 | 大きな到達点や方向変更時 | 長期方針と判断履歴 |
| `docs/next-topics.md` | 完了テーマ後の候補と選定結果 | 本人、AI | 次テーマの選定時 | テーマ完了後の理解確認後 | 現在の候補と履歴への参照 |
| ロードマップ | 複数テーマの順序とGREEN条件 | 本人、AI | 長期作業の開始・切替時 | テーマ開始時と完了時 | 現在の進行と完了履歴 |

MCTS研究の全体学習と接続設計・実装計画の承認を終え、MCTS単独探索・静止探索接続・比較CLIと成果物readerを実装した。短い実探索2局でreaderへの再読込まで確認し、最終ブランチレビューで見つかった期限切れ終局試行の集計問題も修正して全体検証した。本人の別承認を受けてlocal mainへ統合し、取り込み先でもテストを確認した。最後の理解確認も完了。Minor 1件は保留、pushと長時間比較は未実施である。学習回答と実施結果は[学習記録](learning/mcts-qsearch-comparison.md)、現在地は[再開案内](resume.md)、[承認済み設計](plans/2026-11-12-mcts-qsearch-comparison-design.md)・[実装計画](plans/2026-11-12-mcts-qsearch-comparison-implementation-plan.md)を参照する。「コンピュータ将棋における大局観の実現を目指して」全体の学習は未完了の帰還目標として保持する。

直近の主線テーマ「支えのない被攻撃駒の価値を比較CLIへ接続して比較する」は、比較専用policy、独立7局面、pipeline、pilot、confirmation分析、最終独立レビュー、main統合・push、統合後検証、最後の理解確認まで完了した。confirmationでは登録7局面の比較判定が `improved` となったが、一般棋力向上とは解釈しない。ShogiHomeでのU枚数候補実践も一局・理解確認まで完了した。続くU価値合計+Vの通常CLI・USI接続は実装・検証・独立レビュー・CVC2局まで完了し、`d9a9d8e` として2026-11-03にmainへ統合・push済み。統合後の全体検証は1,073テスト・92モジュール成功。ShogiHomeでは価値合計+Vに続いて `MaterialUndefendedPieceCountPlusV` も一局を開始し、15回の後手応答を観察したが、盤上操作が継続できず投了で終わった。二局目のUSIログは閲覧していない。最初の局のログ検索では許可外行も表示されたため、観察と制限を学習記録へ残した。次の主線テーマ「成りに近づく進行度」を本人が2026-11-04に選定し、成りのルールと候補となる尺度を[学習](learning/promotion-progress-evaluation.md)し、本人判断で候補を保留した。経緯は[学習記録](learning/undefended-piece-coordination-evaluation.md)、[承認済み設計](plans/2026-11-03-undefended-piece-value-normal-cli-usi-design.md)、[実装計画](plans/2026-11-03-undefended-piece-value-normal-cli-usi-implementation-plan.md)、[次テーマ引き継ぎ](handover-promotion-progress-evaluation.md)、現在地は[再開案内](resume.md)を参照する。

現在の作業場所・承認段階・次の行動は[再開案内](resume.md)を正本とする。元ディレクトリへの移行、退避物と文書整備の経緯は[整理記録](learning/workspace-knowledge-consolidation.md)を参照する。

期限付きの比較CLI性能目標は[GOAL.md](../GOAL.md)を正本とする。最初の8時間枠は2026-11-03 21:35:22 JSTに終了。その後、2026-11-04にB24の同条件fresh4,074局を6,587.24秒で新規実測したが、30分目標は未達。42局のB0対B24比較は11.31倍短縮だが、全量倍率とは区別する。承認・全件照合・未達理由は[性能改善の学習記録](learning/comparison-cli-performance.md)と[実装計画](plans/2026-11-03-comparison-cli-performance-implementation-plan.md)、現在状態は[再開案内](resume.md)を参照。

次に性能改善へ戻るときは、[開始プロンプト](handover-comparison-cli-performance.md)の一文を新しいセッションに入力する。


非駒得評価の主線では、U（支えのない被攻撃駒の枚数差）とV（支えあり低価値駒脅威の枚数差）の通常CLI・USI接続を終えた。価値合計+Vの接続もmain統合・push・統合後検証まで完了した。ShogiHomeのU枚数候補は一局・理解確認まで完了し、価値合計+VとCountPlusVは一局の途中まで操作を確認した。いずれも棋力比較ではない。主線の候補「成りに近づく進行度」は学習後に保留した。現在地は[再開案内](resume.md)を正本とする。残存未追跡データと退避物の期限付き整理は[再開条件と検証手順](handover-residual-artifact-cleanup.md)を参照する。

## よく参照する現行資料

- [一手選択と駒得評価](knowledge/31-weak-move-selection.md)、[難易度選択の設計](plans/2026-10-05-weakest-mode-difficulty-selection-design.md)
- [USI応答](knowledge/usi-engine-response.md)、[探索比較](knowledge/search-comparison.md)、[探索停止](knowledge/search-stop.md)、[SFEN](knowledge/sfen-position-notation.md)
- [ShogiHome接続手順書](shogihome-connection-guide.md)、[接続用スキル](../.agents/skills/shogihome-connection/SKILL.md)
- [Python品質検査](knowledge/python-quality-checks.md)、[テストの検出力と範囲の点検](knowledge/test-coverage-review.md)
- [方向性](02-project-direction.md)、[次テーマ候補](next-topics.md)
- [プロジェクトの方向性の見直しへの引き継ぎ](handover-project-direction-review.md)
- [文書更新ガイド](documentation-guide.md)

## テーマ・学習回別索引

リンクがない文書種別は `—`。各行の実施状態はそのテーマ当時の記録であり、現在の作業状態は再開案内で確認する。

| テーマ | 学習記録 | 確定知識 | 設計仕様 | 実装計画 | 引き継ぎ |
| --- | --- | --- | --- | --- | --- |
| テスト時間予算の警告とプロパティテスト第一段階（補助・実装/検証/独立レビュー/記録済み、main取り込み・理解確認待ち） | [学習記録](learning/test-time-budget-property-tests.md) | [検出力点検](knowledge/test-coverage-review.md) | — | [承認済み実装計画](plans/2026-12-16-test-time-budget-property-tests-implementation-plan.md) | — |
| MCTS研究の全体学習と静止探索接続の比較CLI実装（実装・全体検証・短いCLI確認・最終レビュー指摘修正・local main統合・理解確認済み。Minor 1件保留、pushと長時間比較は未実施。次テーマ選択待ち） | [学習・本人回答・実施記録](learning/mcts-qsearch-comparison.md) | — | [承認済み設計](plans/2026-11-12-mcts-qsearch-comparison-design.md) | [承認済み実装計画](plans/2026-11-12-mcts-qsearch-comparison-implementation-plan.md) | [開始時の引き継ぎ](handover-mcts-qsearch-connection.md) |
| 静止探索を通常対局で使い、時間と成績を測る（通常CLI・USI・ShogiHome観察・各20局比較・main統合・理解確認まで完了。一般棋力と人間相手の完局性は未判定） | [合意・実装・比較結果・本人回答](learning/quiescence-search-game-evaluation.md)、[40局分析](../data/comparison/runs/quiescence-game-evaluation-main-2026-11-08/analysis-summary.json) | [USI応答](knowledge/usi-engine-response.md)、[探索停止](knowledge/search-stop.md)、[時計予算](knowledge/time-budget.md) | [本人承認済み設計](plans/2026-11-08-quiescence-main-comparison-design.md) | [承認済み計画・実績](plans/2026-11-08-quiescence-main-comparison-implementation-plan.md) | [開始時の引き継ぎ](handover-quiescence-search-game-evaluation.md) |
| 成りに近づく進行度を学び設計する（旧主線からの未完了帰還候補） | — | — | — | — | [再開手順とプロンプト](handover-promotion-progress-evaluation.md) |
| 比較CLIの同条件4,074局を30分以内にする（最初の期限到達・目標未達、期限後に単発全量実測済み。次の作業指示待ち） | [調査・実験記録](learning/comparison-cli-performance.md) | — | [承認済み設計](plans/2026-11-03-comparison-cli-performance-design.md) | [承認済み実装計画](plans/2026-11-03-comparison-cli-performance-implementation-plan.md)、[GOAL](../GOAL.md) | — |
| 支えのない被攻撃駒の価値評価を比較CLIへ接続・比較する（主線・実装/検証/レビュー/confirmation/main統合・push/統合後検証/理解確認済み） | [選定・設計回答・実装・検証・比較結果](learning/undefended-piece-value.md) | [集計・合成・比較方式](knowledge/undefended-piece-value.md)、[比較方法](knowledge/search-comparison.md) | [承認済み設計](plans/2026-11-02-undefended-piece-value-comparison-design.md) | [承認済み実施計画・結果](plans/2026-11-02-undefended-piece-value-comparison-implementation-plan.md) | [開始時の引き継ぎ](handover-undefended-piece-value-comparison.md) |
| 支えのない被攻撃駒の価値合計を評価へ反映する（主線・実装/テスト/独立レビュー・理解確認完了、topic commit `23306c01`。main統合・push済み） | [本人の回答・実装・検証](learning/undefended-piece-value.md) | [集計・合成仕様](knowledge/undefended-piece-value.md) | [本人承認済み設計](plans/2026-11-02-undefended-piece-value-design.md) | [本人承認済み計画・進捗](plans/2026-11-02-undefended-piece-value-implementation-plan.md) | [開始時の引き継ぎ](handover-mainline-after-documentation.md) |
| U二種類を区別する一手評価候補の通常CLI・USI接続（実装・検証・独立レビュー・CVC2局済み、main統合・push・統合後検証済み。ShogiHome新候補一局は途中まで操作確認） | [選定・回答・実施](learning/undefended-piece-coordination-evaluation.md) | [U評価](knowledge/undefended-piece-evaluation.md)、[価値合計](knowledge/undefended-piece-value.md)、[V評価](knowledge/supported-piece-lower-value-threat.md)、[USI応答](knowledge/usi-engine-response.md) | [承認済み設計](plans/2026-11-03-undefended-piece-value-normal-cli-usi-design.md) | [承認済み実装計画](plans/2026-11-03-undefended-piece-value-normal-cli-usi-implementation-plan.md) | — |
| 支えのない狙われた駒の評価・比較CLI接続（主線・B実装/理解確認、C比較実装/検証/レビュー・pilot/confirmation/分析完了、最後の理解確認回答済み。main統合・push未承認） | [本人回答・実装・検証・比較結果](learning/undefended-piece-coordination-evaluation.md) | [枚数差・重み付き評価・比較方式](knowledge/undefended-piece-evaluation.md) | [承認済み接続比較設計](plans/2026-10-30-undefended-piece-comparison-design.md) | [承認済み実装計画・進捗](plans/2026-10-30-undefended-piece-comparison-implementation-plan.md) | [開始時の引き継ぎ](handover-undefended-piece-evaluation-comparison.md) |
| Vの比較CLI接続・二段階比較（予備・確認分析完了、main統合・push・統合先検証・最後の理解確認済み） | [本人回答・承認・実施記録](learning/supported-piece-lower-value-threat.md) | [確定知識](knowledge/supported-piece-lower-value-threat.md) | [承認済み比較設計](plans/2026-10-31-supported-lower-value-threat-comparison-design.md) | [承認済み実装計画](plans/2026-10-31-supported-lower-value-threat-comparison-implementation-plan.md) | [開始時引き継ぎ](handover-supported-lower-value-threat-comparison.md) |
| Vの通常CLI・USI接続（実装・CVC 2局・検証・独立レビュー・文書確認・topic commit・main統合・push済み、最後の理解確認済み） | [本人回答・合意・実装・操作実証](learning/supported-piece-lower-value-threat.md) | [確定知識](knowledge/supported-piece-lower-value-threat.md) | [本人承認済み設計](plans/2026-11-01-v-normal-cli-usi-design.md) | [本人承認済み実装計画・結果](plans/2026-11-01-v-normal-cli-usi-implementation-plan.md) | [開始時引き継ぎ](handover-v-normal-cli-usi-connection.md)、[次の主線引き継ぎ](handover-mainline-next-evaluation-item.md) |
| 支えがある駒への低価値駒の利き V（A/B実装・検証・統合・理解確認済み） | [本人回答・承認・実施記録](learning/supported-piece-lower-value-threat.md) | [確定知識](knowledge/supported-piece-lower-value-threat.md) | [承認済み設計](plans/2026-10-31-supported-piece-lower-value-threat-design.md) | [承認済み計画・結果](plans/2026-10-31-supported-piece-lower-value-threat-implementation-plan.md) | — |
| 駒の連携評価の通常CLI・USI接続（主線・実装/検証/独立レビュー/main統合・push・最終理解確認済み） | [本人回答・実装・実測](learning/undefended-piece-coordination-evaluation.md) | [枚数差・重み付き評価](knowledge/undefended-piece-evaluation.md)、[一手選択](knowledge/31-weak-move-selection.md)、[USI応答](knowledge/usi-engine-response.md) | [承認済み設計](plans/2026-10-31-undefended-piece-normal-cli-usi-design.md) | [承認済み実装計画](plans/2026-10-31-undefended-piece-normal-cli-usi-implementation-plan.md) | [開始時の引き継ぎ](handover-undefended-piece-normal-cli-usi-connection.md) |
| ShogiHomeでU候補を実践する（補助の帰還目標・U枚数、価値合計+V、枚数+Vを各一局操作。後二局は入力不調で投了） | [選択・実践・限界](learning/undefended-piece-coordination-evaluation.md) | [U評価知識](knowledge/undefended-piece-evaluation.md)、[価値合計](knowledge/undefended-piece-value.md)、[ShogiHome接続手順](shogihome-connection-guide.md) | — | — | [開始時の引き継ぎ](handover-shogihome-u-candidate-practice.md) |
| B2：玉周辺安全度の実装（主線・実装/検証/レビュー/main統合・push・最後の理解確認済み） | [学習・本人回答・補足・実績](learning/king-safety-design.md) | [玉周辺安全度の合成評価](knowledge/king-safety-evaluation.md) | [承認済み設計](plans/2026-10-28-king-safety-design.md) | [承認済み実装計画・実績](plans/2026-10-28-king-safety-implementation-plan.md) | [B2開始時の背景](handover-b2-king-safety-implementation.md) |
| A2：玉の安全度の小さな指標を学び設計する（主線・学習/設計/計画承認/理解確認完了） | [学習・本人回答・個別合意](learning/king-safety-design.md) | [評価項目の候補と方針](roadmap-non-material-position-evaluation.md) | [承認済み設計](plans/2026-10-28-king-safety-design.md) | [承認済み実装計画](plans/2026-10-28-king-safety-implementation-plan.md) | [A2開始時の引き継ぎ](handover-a2-non-material-position-evaluation.md) |
| C1：飛車可動性の接続・比較評価（確認比較・分析完了、統計判定は判断不能。分析CLI再開は補助） | [学習・個別合意・pilot実績](learning/c1-rook-mobility-evaluation.md) | [比較CLI・分析](knowledge/search-comparison.md) | [承認済み設計](plans/2026-10-24-c1-rook-mobility-evaluation-design.md) | [C1実装計画](plans/2026-10-24-c1-rook-mobility-evaluation-implementation-plan.md)、[承認済み並列化計画・実績](plans/2026-10-24-c1-comparison-parallel-workers-implementation-plan.md)、[再開機能計画](plans/2026-10-25-c1-comparison-resume-plan.md) | [開始時の背景](handover-c1-rook-mobility-evaluation.md) |
| C1分析CLIの短時間化（補助・全4,080局照合済み。main統合・統合先全体検証済み） | [読解・TDD・性能測定・レビュー記録](learning/c1-analysis-performance-investigation.md) | [現行の検証契約](knowledge/search-comparison.md) | [承認済み合法手存在確認設計](plans/2026-10-25-c1-analysis-legal-witness-design.md) | [承認済み計画・実績](plans/2026-10-25-c1-analysis-legal-witness-implementation-plan.md) | — |
| C1分析CLIの局単位再開（補助・2026-10-27 main統合済み、`441345e`） | [実装・検出力・レビュー記録](learning/c1-analysis-resume.md) | [分析CLI再開契約](knowledge/search-comparison.md#分析cliの局単位再開) | [承認済み設計](plans/2026-10-26-analysis-cli-resume-design.md) | [承認済み実装計画](plans/2026-10-26-analysis-cli-resume-implementation-plan.md) | — |
| C1比較対局CLIの局内高速化（固定6局の同値性・計測・レビュー済み。main統合・統合先全体検証済み） | [6局計測・合意・実施・レビュー記録](learning/c1-comparison-game-internal-speedup.md) | [比較CLI・分析](knowledge/search-comparison.md) | [計測設計・実測](plans/2026-10-26-c1-comparison-game-internal-speedup-design.md) | [承認済み実装計画・実績](plans/2026-10-26-movegen-has-legal-move-short-circuit.md) | —
| A1：飛車だけの可動性（学習・設計・B1統合・検証・理解確認まで完了） | [学習・本人回答・個別合意](learning/rook-mobility-design.md) | — | [承認済み設計](plans/2026-10-24-rook-mobility-design.md) | [実装計画・結果](plans/2026-10-24-rook-mobility-implementation-plan.md) | [開始時の背景](handover-a1-non-material-position-evaluation.md) |
| Pythonユニットテストの並列実行（main統合・取り込み先637件検証・最後の理解確認回答済み） | [実装・計測・レビュー・本人回答記録](learning/python-unittest-parallel-runner.md) | [検出力点検](knowledge/test-coverage-review.md) | — | [実装計画・実施記録](plans/2026-10-21-parallel-unittest-runner-implementation-plan.md) | — |
| CLIの乱数・モード比較テストを固定時計で決定的にする（実装・全体検証・独立レビュー・main統合済み） | [後日実装修正記録](learning/cli-search-time-control-design.md) | [検出力点検](knowledge/test-coverage-review.md) | — | [実装計画・実施結果](plans/2026-10-21-cli-test-clock-determinism-implementation-plan.md) | — |
| 反復深化で留保したテスト2件の補強（main統合・取り込み先検証・最後の理解確認完了） | [学習記録](learning/iterative-deepening-test-strengthening.md) | [検出力の点検手順](knowledge/test-coverage-review.md) | — | [実装計画と結果](plans/2026-10-17-iterative-deepening-test-strengthening-plan.md) | [開始時の引き継ぎ](handover-iterative-deepening-test-strengthening.md) |
| 全幅4手とαβ枝刈り4手の対局接続（main統合・取り込み先検証・理解確認まで完了） | [設計の回答・承認](learning/four-ply-search-game-integration-design.md)、[計画・実施・最後の回答](learning/four-ply-search-game-integration-plan.md) | [探索比較](knowledge/search-comparison.md)、[探索停止](knowledge/search-stop.md)、[USI応答](knowledge/usi-engine-response.md) | [承認済み設計](plans/2026-10-19-four-ply-search-game-integration-design.md) | [計画・実施結果](plans/2026-10-19-four-ply-search-game-integration-implementation-plan.md) | [選定時の引き継ぎ](handover-four-ply-search-game-integration-design.md) |
| CLIの探索時間制御を学び設計する（設計承認・main取り込み・理解確認完了） | [学習・回答・個別合意](learning/cli-search-time-control-design.md) | [探索停止](knowledge/search-stop.md)、[時間予算](knowledge/time-budget.md)、[USI応答](knowledge/usi-engine-response.md) | [承認済み設計](plans/2026-10-20-cli-search-time-control-design.md) | — | [新セッション用引き継ぎ](handover-cli-search-time-control-design.md) |
| CLIの探索時間制御を実装（main統合・取り込み先検証・最後の理解確認まで完了） | [設計回答](learning/cli-search-time-control-design.md)、[計画・実施・最後の回答](learning/cli-search-time-control-plan.md) | [CLI進行と時計](knowledge/32-human-vs-computer-cli.md)、[棋譜保存](knowledge/30-game-record-file-save.md)、[探索停止](knowledge/search-stop.md)、[時間予算](knowledge/time-budget.md)、[検出力点検](knowledge/test-coverage-review.md) | [承認済み設計](plans/2026-10-20-cli-search-time-control-design.md) | [実装計画・結果](plans/2026-10-20-cli-search-time-control-implementation-plan.md) | [計画作成時の引き継ぎ](handover-cli-search-time-control-plan.md) |
| 時計つき棋譜を短いCLI操作で保存・再読込する（観察・最後の理解確認完了） | [観察・回答記録](learning/cli-clocked-record-roundtrip.md) | [CLI進行と時計](knowledge/32-human-vs-computer-cli.md)、[棋譜保存](knowledge/30-game-record-file-save.md) | [承認済み設計](plans/2026-10-20-cli-search-time-control-design.md) | — | [開始時の引き継ぎ](handover-cli-clocked-record-roundtrip.md) |
| 読込失敗時に棋譜と時計を保つ理由を固定例で確認する（紙上学習・最後の理解確認完了） | [固定例・本人回答・補足](learning/cli-record-load-failure.md) | [CLI進行と時計](knowledge/32-human-vs-computer-cli.md)、[棋譜保存](knowledge/30-game-record-file-save.md) | [既存の承認済み設計を参照](plans/2026-10-20-cli-search-time-control-design.md) | — | [開始時の引き継ぎ](handover-cli-record-load-failure.md) |
| CLIで読込失敗時の表示と状態保持を一回観察する（観察・最後の理解確認完了） | [実出力・JSON比較・本人回答と補足](learning/cli-record-load-failure-observation.md) | [CLI進行と時計](knowledge/32-human-vs-computer-cli.md)、[棋譜保存](knowledge/30-game-record-file-save.md) | [既存の承認済み設計を参照](plans/2026-10-20-cli-search-time-control-design.md) | — | [開始時の引き継ぎ](handover-cli-record-load-failure-observation.md) |
| 時計なし旧v1棋譜の通常CLI読込と起動時計補完（観察・最後の理解確認完了） | [実出力・保存JSON・本人回答と補足](learning/cli-legacy-v1-clock-completion-observation.md) | [CLI進行と時計](knowledge/32-human-vs-computer-cli.md)、[棋譜保存](knowledge/30-game-record-file-save.md) | [既存の承認済み設計を参照](plans/2026-10-20-cli-search-time-control-design.md) | — | [開始時の引き継ぎ](handover-cli-legacy-v1-clock-completion-observation.md) |
| ShogiHomeで全幅最大4手・αβ最大4手を実践検証する（合意した二局の観察・理解確認完了） | [実測・本人回答・振り返り](learning/shogihome-four-ply-practice-verification.md) | [USI応答](knowledge/usi-engine-response.md)、[探索停止](knowledge/search-stop.md)、[時間予算](knowledge/time-budget.md)、[ShogiHome対局](knowledge/usi-shogihome-gameplay.md) | [対局接続の承認済み設計](plans/2026-10-19-four-ply-search-game-integration-design.md) | [対局接続の実装計画](plans/2026-10-19-four-ply-search-game-integration-implementation-plan.md) | [開始時の引き継ぎ](handover-shogihome-four-ply-practice-verification.md) |
| 駒得以外の局面評価を一項目ずつ育てる（主線履歴。A1/B1/C1・A2/B2/C2・U・Vと接続テーマを完了し、2026-11-02に価値評価の比較Cを選定） | [A1/B1記録](learning/rook-mobility-design.md)、[A2/B2記録](learning/king-safety-design.md)、[C2記録](learning/c2-king-safety-evaluation.md)、[U記録](learning/undefended-piece-coordination-evaluation.md)、[V記録](learning/supported-piece-lower-value-threat.md)、[現在テーマの記録](learning/undefended-piece-value.md) | [飛車可動性](knowledge/rook-mobility-evaluation.md)、[玉周辺安全度](knowledge/king-safety-evaluation.md)、[U評価](knowledge/undefended-piece-evaluation.md)、[V評価](knowledge/supported-piece-lower-value-threat.md)、[価値合計評価](knowledge/undefended-piece-value.md) | [A1設計](plans/2026-10-24-rook-mobility-design.md)、[B2設計](plans/2026-10-28-king-safety-design.md)、[C2設計](plans/2026-10-28-c2-king-safety-evaluation-design.md)、[前テーマ設計](plans/2026-11-02-undefended-piece-value-design.md) | [B2計画](plans/2026-10-28-king-safety-implementation-plan.md)、[C2計画](plans/2026-10-28-c2-king-safety-evaluation-implementation-plan.md)、[前テーマ計画](plans/2026-11-02-undefended-piece-value-implementation-plan.md) | [現在の引き継ぎ](handover-undefended-piece-value-comparison.md) |
| 千日手ルールの学習・通常CLI実装（補助・ローカルmain統合・統合先検証・最終レビュー・理解確認済み） | [学習・本人回答・判断理由・実績](learning/repetition-rule-design.md) | [千日手の実装知識](knowledge/repetition-rule.md) | [承認済み設計](plans/2026-10-22-repetition-rule-design.md) | [承認済み計画・実施結果](plans/2026-10-22-repetition-rule-implementation-plan.md) | [現在の再開案内](resume.md) |
| 比較方法と比較用CLIを学び設計する（P1・設計承認・最後の理解確認完了） | [本人回答・補足・合意](learning/engine-comparison-design.md) | — | [比較設計](plans/2026-10-21-engine-comparison-design.md)、[ロードマップ](roadmap-non-material-position-evaluation.md) | — | [開始時引き継ぎ](handover-engine-comparison-design.md) |
| P2比較CLIの実装（main統合・統合先検証・最後の理解確認完了） | [承認・実施・検証・レビュー・本人回答](learning/engine-comparison-design.md) | [千日手API契約](knowledge/repetition-rule.md) | [承認済み比較設計](plans/2026-10-21-engine-comparison-design.md) | [承認済み実装計画・実績](plans/2026-10-22-comparison-cli-implementation-plan.md) | [開始時の引き継ぎ](handover-comparison-cli-implementation-plan.md) |
| 小さい局面で全幅とαβの訪問回数を比べる（出力観察・理解確認完了） | [学習記録](learning/search-visit-counts-comparison.md) | [探索比較](knowledge/search-comparison.md) | — | — | [開始時の引き継ぎ](handover-small-sfen-search-visit-counts.md) |
| CLIで新方式を選び、数手の対局を観察（AlphaBeta4で二応答・理解確認完了） | [今回の学習記録](learning/four-ply-cli-game-observation.md) | [探索比較](knowledge/search-comparison.md) | — | — | [開始時の引き継ぎ](handover-four-ply-cli-game-observation.md) |
| 小さいSFENで開発用コマンドを試し、出力を読む（実行・出力観察・理解確認完了） | [今回の学習記録](learning/controlled-iterative-search-command-output-reading.md) | [探索停止](knowledge/search-stop.md) | [承認済み設計](plans/2026-10-18-controlled-iterative-search-command-design.md) | [実装済みコマンドの計画・結果](plans/2026-10-18-controlled-iterative-search-command-implementation-plan.md) | [開始時の引き継ぎ](handover-controlled-iterative-search-command-output-reading.md) |
| 時間制御付き反復を試す開発用コマンドの実装（main統合・統合後検証・理解確認完了） | [計画・実施・本人回答](learning/controlled-iterative-search-command-implementation-plan.md) | [探索停止](knowledge/search-stop.md)、[検出力の点検](knowledge/test-coverage-review.md) | [承認済み設計](plans/2026-10-18-controlled-iterative-search-command-design.md) | [承認済み実装計画と結果](plans/2026-10-18-controlled-iterative-search-command-implementation-plan.md) | [実装計画作成時の引き継ぎ](handover-controlled-iterative-search-command-plan.md) |
| 時間制御付き反復を試す開発用コマンドの学習・設計（独立レビュー・設計全体承認済み） | [学習記録](learning/controlled-iterative-search-command-design.md) | [探索停止](knowledge/search-stop.md)、[探索比較](knowledge/search-comparison.md) | [承認済み設計](plans/2026-10-18-controlled-iterative-search-command-design.md) | — | [引き継ぎ](handover-controlled-iterative-search-command-design.md) |
| 時間制御付き反復深化（main統合・検証・最後の理解確認完了） | [学習・実施記録](learning/iterative-deepening-stop-time-control-implementation.md) | [探索停止](knowledge/search-stop.md)、[時計予算](knowledge/time-budget.md) | [承認済み設計](plans/2026-10-18-iterative-deepening-stop-time-control-design.md) | [実装計画](plans/2026-10-18-iterative-deepening-stop-time-control-implementation-plan.md) | [引き継ぎ](handover-iterative-deepening-stop-time-control-implementation.md) |
| 反復深化の停止と既存時間制御の接続を学び設計する（設計全体承認・main統合・最後の理解確認完了） | [学習記録](learning/iterative-deepening-stop-time-control-design.md) | [探索停止](knowledge/search-stop.md)、[時計予算](knowledge/time-budget.md)、[USI応答](knowledge/usi-engine-response.md) | [承認済み設計](plans/2026-10-18-iterative-deepening-stop-time-control-design.md) | — | [新セッション用引き継ぎ](handover-iterative-deepening-stop-time-control-design.md) |
| 反復深化を学び次段階を設計する（main統合・検証・最後の理解確認完了） | [学習・実装記録](learning/iterative-deepening-design.md) | [探索比較](knowledge/search-comparison.md) | [承認済み設計](plans/2026-10-17-iterative-deepening-design.md) | [承認済み計画](plans/2026-10-17-iterative-deepening-implementation-plan.md) | [開始前の引き継ぎ](handover-iterative-deepening-design.md) |
| 次のエンジン強化段階を設計する（main統合・検証・最後の理解確認完了） | [学習・実装記録](learning/engine-improvement-stage-design.md) | [探索比較](knowledge/search-comparison.md) | [承認済み設計](plans/2026-10-17-engine-search-comparison-design.md) | [計画案](plans/2026-10-17-engine-search-comparison-implementation-plan.md) | [開始時引き継ぎ](handover-engine-improvement-stage-design.md) |
| 文書活用・共同作業の文書整理（main統合・理解確認完了、README追加磨きmain統合済み） | [学習・実施記録](learning/documentation-practices.md) | — | — | [実施計画・結果](plans/2026-10-14-documentation-practices-implementation-plan.md) | — |
| 三つの選択方式の構成調査（完了・次の強化エンジンでは方式別分離を希望） | [構成調査記録](learning/three-policy-architecture.md) | [一手選択と駒得評価](knowledge/31-weak-move-selection.md) | — | — | [開始時点の背景・再開プロンプト](handover-three-policy-architecture.md) |
| Python更新（3.15移行実装・検証・レビュー・main統合・理解確認完了） | [学習・実施記録](learning/python-upgrade-impact.md)、[影響調査・移行案](plans/2026-10-14-python-upgrade-impact.md) | [Python品質検査の運用](knowledge/python-quality-checks.md) | — | [計画・事後結果](plans/2026-10-14-python-315-migration-implementation-plan.md) | [開始時点の背景](handover-python-upgrade-impact.md) |
| ShogiHome「対局中断」経路を資料から整理する条件（学習・記録・理解確認完了、探索中断の観測は未達） | [学習・作成記録](learning/shogihome-interruption-conditions.md) | — | [資料整理・条件案](plans/2026-10-13-shogihome-interruption-conditions.md) | — | [開始背景・再開プロンプト](handover-shogihome-interruption-conditions.md) |
| 直接USIで時計期限停止を確認する条件（実施・結果受け入れ・理解確認・main統合済み） | [学習・受け入れ・理解確認記録](learning/direct-usi-clock-deadline-conditions.md) | [時計予算](knowledge/time-budget.md)、[探索停止](knowledge/search-stop.md)、[USI応答](knowledge/usi-engine-response.md) | [条件・実施記録](plans/2026-10-13-direct-usi-clock-deadline-conditions.md) | — | [開始背景・再開プロンプト](handover-direct-usi-clock-deadline-conditions-handoff.md) |
| ShogiHomeで通常停止を観測する条件（経路未確認・実施条件不成立） | [結論・承認・事前確認](learning/shogihome-normal-stop-conditions.md) | [USI応答](knowledge/usi-engine-response.md)、[探索停止](knowledge/search-stop.md)、[時計予算](knowledge/time-budget.md) | — | [当初条件案の履歴](plans/2026-10-13-shogihome-normal-stop-conditions.md) | [開始背景](handover-shogihome-normal-stop-conditions.md) |
| ShogiHome時計期限による停止（外部stop未観測・結果受け入れ・理解確認・main取り込み済み・設定復帰済み） | [実施・証拠・復帰・理解確認](learning/shogihome-clock-deadline-conditions.md) | [時計予算](knowledge/time-budget.md)、[探索停止](knowledge/search-stop.md) | — | [当初の条件案](plans/2026-10-13-shogihome-clock-deadline-conditions.md) | — |
| 時計・停止接続後の実機確認条件（部分結果・main統合・理解確認完了） | [学習・レビュー](learning/clock-stop-real-check-conditions.md) | [USI現行仕様](knowledge/usi-engine-response.md) | [条件・実績](plans/2026-10-12-clock-stop-real-check-conditions.md) | — | [開始背景](handover-clock-stop-real-check-conditions.md) |
| 通常停止の再確認条件（直接USI観測・本人受け入れ・理解確認済み、main統合済み） | [学習・レビュー・実施・統合記録](learning/normal-stop-recheck-conditions.md) | [USI現行仕様](knowledge/usi-engine-response.md)、[探索停止](knowledge/search-stop.md)、[時計予算](knowledge/time-budget.md) | [承認済み条件・実施・統合結果](plans/2026-10-13-normal-stop-recheck-conditions.md) | — | [開始背景・再開プロンプト](handover-normal-stop-recheck-conditions.md) |
| 将棋の全体像（第1回） | [第1回](learning/01-shogi-overview.md) | [将棋の全体像](knowledge/01-shogi-overview.md) | — | — | — |
| 駒の動きと成り（第2回） | [第2回](learning/02-piece-movement-and-promotion.md) | [駒の動きと成り](knowledge/02-piece-movement-and-promotion.md) | — | — | — |
| 初期配置と盤上の座標（第3回） | [第3回](learning/03-initial-setup-and-coordinates.md) | [初期配置と盤上の座標](knowledge/03-initial-setup-and-coordinates.md) | — | — | — |
| 初期実装の設計と初期配置CLI（第4〜5回） | [第4回](learning/04-first-implementation-design.md)、[第5回](learning/05-initial-position-implementation.md) | [第1回実装の設計](knowledge/04-first-implementation-design.md) | [初期設計](design/01-board-and-initial-position.md) | [初期配置](superpowers/plans/2026-09-13-initial-position.md) | — |
| 歩の移動先候補（第6〜7回） | [第6回](learning/06-pawn-move-candidates.md)、[第7回](learning/07-pawn-candidates-implementation.md) | [歩](knowledge/06-pawn-move-candidates.md) | [初期設計](design/02-pawn-move-candidates.md) | — | — |
| 金の移動先候補（第8〜9回） | [第8回](learning/08-gold-move-candidates.md)、[第9回](learning/09-gold-candidates-implementation.md) | [金](knowledge/08-gold-move-candidates.md) | [初期設計](design/03-gold-move-candidates.md) | — | — |
| 銀の移動先候補（第10〜11回） | [第10回](learning/10-silver-move-candidates.md)、[第11回](learning/11-silver-candidates-implementation.md) | [銀](knowledge/10-silver-move-candidates.md) | [初期設計](design/04-silver-move-candidates.md) | — | [銀](handover-silver.md) |
| 香の移動先候補（第12〜13回） | [第12回](learning/12-lance-move-candidates.md)、[第13回](learning/13-lance-candidates-implementation.md) | [香](knowledge/12-lance-move-candidates.md) | [初期設計](design/05-lance-move-candidates.md) | — | — |
| 飛車の移動先候補（第14〜15回） | [第14回](learning/14-rook-move-candidates.md)、[第15回](learning/15-rook-candidates-implementation.md) | [飛車](knowledge/13-rook-move-candidates.md) | [初期設計](design/06-rook-move-candidates.md) | [実装計画](plans/2026-09-17-rook-move-candidates.md) | — |
| 角の移動先候補（第16〜17回） | [第16回](learning/16-bishop-move-candidates.md)、[第17回](learning/17-bishop-candidates-implementation.md) | [角](knowledge/14-bishop-move-candidates.md) | [初期設計](design/07-bishop-move-candidates.md) | [実装計画](plans/2026-09-19-bishop-move-candidates.md) | — |
| 桂馬の移動先候補（第18〜19回） | [第18回](learning/18-knight-move-candidates.md)、[第19回](learning/19-knight-candidates-implementation.md) | [桂馬](knowledge/15-knight-move-candidates.md) | [初期設計](design/08-knight-move-candidates.md) | [実装計画](plans/2026-09-20-knight-move-candidates.md) | — |
| 玉の移動先候補（第20回） | [第20回](learning/20-king-move-candidates.md) | — | [初期設計](design/09-king-move-candidates.md) | [実装計画](plans/2026-09-20-king-move-candidates.md) | — |
| 空マスへの移動適用（第21回） | [第21回](learning/21-empty-square-move-application.md) | — | [初期設計](design/10-empty-square-move-application.md) | [実装計画](plans/2026-09-21-empty-square-move-application.md) | — |
| 手番更新（第22回） | [第22回](learning/22-turn-update.md) | — | [設計仕様](plans/2026-09-22-turn-update-design.md) | [実装計画](plans/2026-09-22-turn-update.md) | — |
| 手番と駒の所有者（第23回） | [第23回](learning/23-turn-ownership.md) | [手番と所有者](knowledge/16-turn-ownership.md) | [初期設計](design/11-turn-ownership.md) | [実装計画](plans/2026-09-22-turn-ownership.md) | [引き継ぎ](handover-turn-ownership.md) |
| 候補内の空マスへの移動（第24回） | [第24回](learning/24-candidate-only-empty-square-move.md) | [候補内の空マス](knowledge/17-candidate-only-empty-square-move.md) | [初期設計](design/12-candidate-only-empty-square-move.md) | [実装計画](plans/2026-09-22-candidate-only-empty-square-move.md) | — |
| 駒取りと持ち駒（第25回） | [第25回](learning/25-capture-and-hands.md) | [駒取りと持ち駒](knowledge/18-capture-and-hands.md) | [初期設計](design/13-capture-and-hands.md) | [実装計画](plans/2026-09-22-capture-and-hands.md) | — |
| 持ち駒を打つ（第26回） | [第26回](learning/26-hand-drops.md) | [持ち駒を打つ](knowledge/19-hand-drops.md) | [初期設計](design/14-hand-drops.md)、[設計仕様](plans/2026-09-22-hand-drops-design.md) | [実装計画](plans/2026-09-22-hand-drops.md) | — |
| 二歩（第27回） | [第27回](learning/27-nifu.md) | [二歩](knowledge/20-nifu.md) | [初期設計](design/15-nifu.md)、[設計仕様](plans/2026-09-22-nifu-design.md) | [実装計画](plans/2026-09-22-nifu.md) | [引き継ぎ](handover-nifu.md) |
| 行き所のない駒（第28回） | [第28回](learning/28-no-legal-destination-drops.md) | [行き所のない駒](knowledge/21-no-legal-destination-drops.md) | [設計仕様](plans/2026-09-22-no-legal-destination-drops-design.md) | [実装計画](plans/2026-09-22-no-legal-destination-drops.md) | [引き継ぎ](handover-no-legal-destination-drops.md) |
| 成り・不成（第29回） | [第29回](learning/29-promotion-and-non-promotion.md) | [成り・不成](knowledge/22-promotion-and-non-promotion.md) | [設計仕様](plans/2026-09-23-promotion-and-non-promotion-design.md) | [実装計画](plans/2026-09-23-promotion-and-non-promotion.md) | [引き継ぎ](handover-promotion-and-non-promotion.md) |
| 成駒の移動（第30回） | [第30回](learning/30-promoted-piece-movement.md) | [成駒の移動](knowledge/23-promoted-piece-movement.md) | [設計仕様](plans/2026-09-23-promoted-piece-movement-design.md) | [実装計画](plans/2026-09-23-promoted-piece-movement.md) | — |
| 王手と合法手判定（第31回） | [第31回](learning/31-check-and-legal-moves.md) | [王手と合法手](knowledge/24-check-and-legal-moves.md) | [設計仕様](plans/2026-09-23-check-and-legal-moves-design.md) | [実装計画](plans/2026-09-23-check-and-legal-moves.md) | [引き継ぎ](handover-check-and-legal-moves.md) |
| 詰み・終局判定（第32回） | [第32回](learning/32-checkmate-and-game-end.md) | [詰み・終局](knowledge/25-checkmate-and-game-end.md) | [設計仕様](plans/2026-09-23-checkmate-and-game-end-design.md) | [実装計画](plans/2026-09-23-checkmate-and-game-end.md) | [引き継ぎ](handover-checkmate-and-game-end.md) |
| 打ち歩詰め（第33回） | [第33回](learning/33-uchi-fuzume.md) | [打ち歩詰め](knowledge/26-uchi-fuzume.md) | [設計仕様](plans/2026-09-23-uchi-fuzume-design.md) | [実装計画](plans/2026-09-23-uchi-fuzume.md) | [引き継ぎ](handover-uchi-fuzume.md) |
| CLIでの指し手入力と対局進行（第34回） | [第34回](learning/34-cli-gameplay.md) | [CLI対局](knowledge/27-cli-gameplay.md) | [設計仕様](plans/2026-09-23-cli-gameplay-design.md) | [実装計画](plans/2026-09-23-cli-gameplay.md) | [引き継ぎ](handover-cli-gameplay.md) |
| 終局理由の拡張（第35回） | [第35回](learning/35-game-end-reasons.md) | [終局理由](knowledge/28-game-end-reasons.md) | [設計仕様](plans/2026-09-23-game-end-reasons-design.md) | [実装計画](plans/2026-09-23-game-end-reasons.md) | [引き継ぎ](handover-game-end-reasons.md) |
| 棋譜・局面のメモリ内保存（第36回） | [第36回](learning/36-game-record-and-position-save.md) | [棋譜と局面](knowledge/29-game-record-and-position-save.md) | [設計仕様](plans/2026-09-23-game-record-and-position-save-design.md) | [実装計画](plans/2026-09-23-game-record-and-position-save.md) | [引き継ぎ](handover-game-record-and-position-save.md) |
| 棋譜・局面のJSONファイル保存（第37回） | [第37回](learning/37-game-record-file-save.md) | [JSONファイル保存](knowledge/30-game-record-file-save.md) | [設計仕様](plans/2026-09-24-game-record-file-save-design.md) | [実装計画](plans/2026-09-24-game-record-file-save.md) | [引き継ぎ](handover-game-record-file-save.md) |
| 弱い自動指し手（第38回） | [第38回](learning/38-weak-move-selection.md) | [合法手列挙と一手選択](knowledge/31-weak-move-selection.md) | [設計仕様](plans/2026-09-25-weak-move-selection-design.md) | [実装計画](plans/2026-09-25-weak-move-selection.md) | [引き継ぎ](handover-weak-move-selection.md) |
| 人間対コンピュータのCLI進行（第39回） | [第39回](learning/39-human-vs-computer-cli.md) | [人間対コンピュータ](knowledge/32-human-vs-computer-cli.md) | [設計仕様](plans/2026-09-26-human-vs-computer-cli-design.md) | [実装計画](plans/2026-09-26-human-vs-computer-cli.md) | [引き継ぎ](handover-human-vs-computer-cli.md) |
| 駒打ち順の保守（第40回） | [第40回](learning/40-drop-order-maintenance.md) | [駒打ち順](knowledge/32-drop-order-maintenance.md) | [設計仕様](plans/2026-09-26-drop-order-maintenance-design.md) | [実装計画](plans/2026-09-26-drop-order-maintenance.md) | [引き継ぎ](handover-drop-order-maintenance.md) |
| 対局モードの選択（第41回） | [第41回](learning/41-game-mode-selection.md) | [対局形式](knowledge/33-game-mode-selection.md) | [設計仕様](plans/2026-09-27-game-mode-selection-design.md) | [実装計画](plans/2026-09-27-game-mode-selection.md) | [引き継ぎ](handover-game-mode-selection.md) |
| CLIでの明示的な保存・読込（第42回） | [第42回](learning/42-cli-save-load.md) | [JSONファイル保存](knowledge/30-game-record-file-save.md) | [設計仕様](plans/2026-09-27-cli-save-load-design.md) | [実装計画](plans/2026-09-27-cli-save-load.md) | [引き継ぎ](handover-cli-save-load.md) |
| 文書構成の棚卸しと入口設計（第43回） | [第43回](learning/43-document-structure-audit.md) | — | [設計仕様](plans/2026-09-27-repository-document-navigation-design.md) | — | [引き継ぎ](handover-repository-foundation-docs-audit.md) |
| 文書ナビゲーションの最小改善（第44回） | [第44回](learning/44-document-navigation.md) | — | [設計仕様](plans/2026-09-27-repository-document-navigation-design.md) | [実装計画](plans/2026-09-27-repository-document-navigation.md) | [開始時点の引き継ぎ](handover-repository-foundation-document-navigation.md) |
| 古い文書記述の是正（第45回） | [第45回](learning/45-stale-document-correction.md) | — | [設計仕様](plans/2026-09-27-stale-document-correction-design.md) | [実装計画](plans/2026-09-27-stale-document-correction.md) | [開始時点の引き継ぎ](handover-repository-foundation-stale-document-correction.md) |
| コードとユニットテストの構造レビュー（第46回） | [第46回](learning/46-code-and-unit-test-structure-review.md) | — | [設計仕様](plans/2026-09-28-code-and-unit-test-structure-review-design.md) | [実装計画](plans/2026-09-28-code-and-unit-test-structure-review.md) | [開始時点の引き継ぎ](handover-code-and-unit-test-structure-review.md) |
| CLI実行入口のスモークテスト配置を明確にする（第47回） | [第47回](learning/47-cli-entrypoint-smoke-test-placement.md) | — | [設計仕様](plans/2026-09-29-cli-entrypoint-smoke-test-placement-design.md) | [実装計画](plans/2026-09-29-cli-entrypoint-smoke-test-placement.md) | [開始時点の引き継ぎ](handover-cli-entrypoint-smoke-test-placement.md) |
| `test_movegen.py` の局面スナップショット補助を一つにする（第48回） | [第48回](learning/48-movegen-position-snapshot-helper.md) | — | [設計仕様](plans/2026-09-29-movegen-position-snapshot-helper-design.md) | [実装計画](plans/2026-09-29-movegen-position-snapshot-helper.md) | [開始時点の引き継ぎ](handover-movegen-position-snapshot-helper.md) |
| CLIの駒名入出力対応を一つの定義から導く（第49回） | [第49回](learning/49-cli-piece-name-single-definition.md) | — | [設計仕様](plans/2026-09-30-cli-piece-name-single-definition-design.md) | [実装計画](plans/2026-09-30-cli-piece-name-single-definition.md) | [開始時点の引き継ぎ](handover-cli-piece-name-single-definition.md) |
| CLIコマンド解析の公開境界を設計し直す（第50回） | [第50回](learning/50-cli-command-parsing-public-boundary.md) | — | [設計仕様](plans/2026-09-30-cli-command-parsing-public-boundary-design.md) | [実装計画](plans/2026-09-30-cli-command-parsing-public-boundary.md) | [開始時点の引き継ぎ](handover-cli-command-parsing-public-boundary.md) |
| CLIの `help` 表示（第51回） | [第51回](learning/51-cli-help-display.md) | — | [設計仕様](plans/2026-10-01-cli-help-display-design.md) | [実装計画](plans/2026-10-01-cli-help-display.md) | [開始時点の引き継ぎ](handover-cli-help-display.md) |
| 対局中の持ち駒表示（第52回） | [第52回](learning/52-cli-hand-display.md) | [持ち駒表示](knowledge/34-cli-hand-display.md) | [設計仕様](plans/2026-10-01-cli-hand-display-design.md) | [実装計画](plans/2026-10-01-cli-hand-display.md) | [開始時点の引き継ぎ](handover-cli-hand-display.md) |
| `test_movegen.py` の `_hand_counts` 重複再評価（第53回） | [第53回](learning/53-movegen-hand-counts-review.md) | — | — | — | [開始時点の引き継ぎ](handover-movegen-hand-counts-review.md) |
| ShogiHomeとUSIの接続範囲（第54回） | [第54回](learning/54-usi-shogihome-connection-scope.md) | — | — | — | [開始時点の引き継ぎ](handover-usi-shogihome-connection-scope.md) |
| USI指し手表記と内部の一手の対応（第55回） | [第55回](learning/55-usi-move-notation.md) | [USI一手表記](knowledge/usi-move-notation.md) | [設計仕様](plans/2026-10-02-usi-move-notation-design.md) | [実装計画](plans/2026-10-02-usi-move-notation-implementation-plan.md) | [開始時点の引き継ぎ](handover-usi-move-notation.md) |
| USIの平手手順から局面を再現（第56回） | [第56回](learning/56-usi-position-replay.md) | [局面再現](knowledge/usi-position-replay.md) | [設計仕様](plans/2026-10-02-usi-position-replay-design.md) | [実装計画](plans/2026-10-02-usi-position-replay-implementation-plan.md) | [開始時点の引き継ぎ](handover-usi-position-replay.md) |
| USIエンジンとして一手を返す（第57回・実装、レビュー、記録承認、main取り込み済み） | [第57回](learning/57-usi-engine-response.md) | [USIエンジン応答](knowledge/usi-engine-response.md) | [設計仕様](plans/2026-10-03-usi-engine-response-design.md) | [実装計画](plans/2026-10-03-usi-engine-response-implementation-plan.md) | [開始時点の引き継ぎ](handover-usi-engine-response.md) |
| USIコマンド型・独立状態APIの導入要否を再検討（第58回・main取り込み、理解確認、全281テスト完了） | [第58回](learning/58-usi-command-state-api-review.md) | [USIエンジン応答](knowledge/usi-engine-response.md) | [設計仕様](plans/2026-10-04-usi-command-state-api-review-design.md) | [実装計画](plans/2026-10-04-usi-command-state-api-review-implementation-plan.md) | [開始時点の引き継ぎ](handover-usi-command-state-api-review.md) |
| ShogiHomeで平手対局する（第59回・main取り込み、全283テスト、理解確認まで完了） | [第59回](learning/59-shogihome-even-game.md) | [ShogiHome平手対局](knowledge/usi-shogihome-gameplay.md) | — | [実装計画](plans/2026-10-04-shogihome-gameplay-implementation-plan.md) | [開始時点の引き継ぎ](handover-usi-shogihome-gameplay.md) |
| 息子によるShogiHome試用（第60回・実対局、理解確認まで完了） | [第60回](learning/60-shogihome-son-trial.md) | [ShogiHome平手対局](knowledge/usi-shogihome-gameplay.md) | — | — | [開始時点の引き継ぎ](handover-son-shogihome-trial.md) |
| ShogiHome自動投了時のUSI通信確認（第61回・実機観察と理解確認まで完了） | [第61回](learning/61-shogihome-auto-resign-logs.md) | [ShogiHome平手対局](knowledge/usi-shogihome-gameplay.md) | — | — | [開始時点の引き継ぎ](handover-shogihome-auto-resign-logs.md) |
| ShogiHome接続手順書の作成（第62回・実証、理解確認まで完了） | [第62回](learning/62-shogihome-connection-guide.md) | [ShogiHome接続手順書](shogihome-connection-guide.md)、[専用Codexスキル](../.agents/skills/shogihome-connection/SKILL.md) | — | — | [開始時点の引き継ぎ](handover-shogihome-connection-guide.md) |
| 最弱モードを残す難易度選択の最小設計（第63回・設計と理解確認完了） | [第63回](learning/63-weakest-mode-difficulty-selection.md) | [USIエンジン応答](knowledge/usi-engine-response.md) | [本人承認済み設計仕様](plans/2026-10-05-weakest-mode-difficulty-selection-design.md) | — | [開始時点の引き継ぎ](handover-weakest-mode-difficulty-selection.md) |
| 最弱モードを残す難易度選択の実装（第64回・レビュー、main取り込み、全305テスト、理解確認まで完了） | [第64回](learning/64-weakest-mode-difficulty-selection-implementation.md) | [一手選択](knowledge/31-weak-move-selection.md)、[USI応答](knowledge/usi-engine-response.md) | [承認済み設計仕様](plans/2026-10-05-weakest-mode-difficulty-selection-design.md) | [実装計画](plans/2026-10-05-weakest-mode-difficulty-selection-implementation-plan.md) | [開始時点の引き継ぎ](handover-weakest-mode-difficulty-selection-implementation.md) |
| ShogiHomeでDifficulty設定を確認（第65回・実機観察、理解確認完了） | [第65回](learning/65-shogihome-difficulty-verification.md) | — | — | — | [開始時点の引き継ぎ](handover-shogihome-difficulty-verification.md) |
| ShogiHomeでMaterialの着手への影響を確認（第66回・実機観察、理解確認完了） | [第66回](learning/66-shogihome-material-move-effect.md) | — | — | — | [開始時点の引き継ぎ](handover-shogihome-material-move-effect.md) |
| SFEN局面変換（第67回・main統合、全326テスト、理解確認まで完了。ShogiHome実機確認は未実施） | [第67回](learning/67-sfen-position-conversion.md) | [SFEN局面表記](knowledge/sfen-position-notation.md) | [設計仕様](plans/2026-10-07-sfen-position-conversion-design.md) | [実装計画](plans/2026-10-07-sfen-position-conversion-implementation-plan.md) | [開始時点の引き継ぎ](handover-sfen-position-conversion.md) |
| ShogiHome画面へのSFEN貼り付け確認（第68回・実機確認、理解確認完了） | [第68回](learning/68-shogihome-sfen-paste.md) | [SFEN局面表記](knowledge/sfen-position-notation.md) | — | — | [開始時点の引き継ぎと実施結果](handover-shogihome-sfen-paste.md) |
| ShogiHomeからkaname-shogiへSFEN局面を渡す（第69回・実機で一例確認、理解確認完了） | [第69回](learning/69-shogihome-sfen-engine.md) | [SFEN局面表記](knowledge/sfen-position-notation.md)、[ShogiHome対局](knowledge/usi-shogihome-gameplay.md) | — | — | [開始時点の引き継ぎ・実施後追記](handover-shogihome-sfen-engine.md) |
| SFEN手数欄が4から1になった理由（第70回・調査・理解確認・記録内容確認済み） | [第70回](learning/70-shogihome-sfen-move-number.md) | [SFEN局面表記](knowledge/sfen-position-notation.md) | — | — | [開始時点の引き継ぎ](handover-shogihome-sfen-move-number.md) |
| ShogiHome専用スキルの現行化（第71回・main統合・文書検証・理解確認回答済み、理解確認完了） | [第71回](learning/71-shogihome-connection-skill-update.md) | [専用スキル](../.agents/skills/shogihome-connection/SKILL.md)、[接続手順書](shogihome-connection-guide.md) | — | — | [開始時点の引き継ぎ](handover-shogihome-connection-skill-update.md) |
| READMEのSFEN説明更新（第72回） | [第72回](learning/72-readme-sfen-update.md) | — | — | — | [開始時引き継ぎ](handover-readme-sfen-update.md) |
| 現行知識・ロードマップの更新（第73回） | [第73回](learning/73-sfen-move-number-docs-update.md) | — | — | — | [開始時引き継ぎ](handover-sfen-move-number-docs-update.md) |
| 接続手順の時計条件更新（第74回） | [第74回](learning/74-shogihome-clock-guide-update.md) | — | — | — | [開始時引き継ぎ](handover-shogihome-clock-guide-update.md) |
| SFEN付き履歴の一局面確認（第75回） | [第75回](learning/75-shogihome-sfen-moves-verification.md) | — | — | — | [開始時引き継ぎ](handover-shogihome-sfen-moves-verification.md) |
| Ruff導入 | [記録](learning/ruff-local-quality-gate.md) | [品質検査](knowledge/python-quality-checks.md) | — | — | — |
| Ruff B追加 | [記録](learning/ruff-bugbear-rules.md) | [品質検査](knowledge/python-quality-checks.md) | — | — | — |
| Ruff I追加 | [記録](learning/ruff-import-order.md) | [品質検査](knowledge/python-quality-checks.md) | — | — | — |
| Ruff追加検査・運用方針 | [記録](learning/ruff-practical-rules.md) | [品質検査](knowledge/python-quality-checks.md) | — | — | — |
| 評価・探索前の文書整理 | [記録](learning/documentation-chapter.md) | [更新ガイド](documentation-guide.md) | — | — | [開始時引き継ぎ](handover-documentation-chapter.md) |
| 一手駒得評価の次段階の設計（設計テーマ完了、実装状況は再開案内へ） | [学習記録](learning/evaluation-next-stage.md) | — | [設計書](plans/2026-10-10-evaluation-next-stage-design.md) | — | [開始時引き継ぎ](handover-evaluation-next-stage.md) |
| 二手先読みの実装計画（計画テーマ完了、実装状況は再開案内へ） | [学習記録](learning/two-ply-implementation-plan.md) | — | — | [計画案](plans/2026-10-10-two-ply-implementation-plan.md) | [開始時引き継ぎ](handover-two-ply-implementation-plan.md) |
| 通常の二手比較を実装する（タスク1完了、main取り込み・検証・理解確認済み） | [学習記録](learning/two-ply-basic-comparison.md) | [選択方針](knowledge/31-weak-move-selection.md) | [承認済み設計](plans/2026-10-10-evaluation-next-stage-design.md) | [承認済み計画のタスク1](plans/2026-10-10-two-ply-implementation-plan.md) | [引き継ぎ](handover-two-ply-basic-comparison.md) |
| 詰み優先を確認する（2項目と補強をmain統合・検証・理解確認済み） | [学習記録](learning/two-ply-mate-priority.md) | [選択方針](knowledge/31-weak-move-selection.md) | [承認済み設計](plans/2026-10-10-evaluation-next-stage-design.md) | [承認済み計画タスク2の最初の2項目](plans/2026-10-10-two-ply-implementation-plan.md) | [引き継ぎ](handover-two-ply-mate-priority.md) |
| 同点最高の候補だけを抽選することを確認する（1項目main統合・検証・理解確認済み） | [学習記録](learning/two-ply-equal-best.md) | [選択方針](knowledge/31-weak-move-selection.md) | [承認済み設計](plans/2026-10-10-evaluation-next-stage-design.md) | [承認済み計画タスク2の次の1項目](plans/2026-10-10-two-ply-implementation-plan.md) | [引き継ぎ](handover-two-ply-equal-best.md) |
| 勝ち同士・負け同士の同点抽選を確認する（1項目main統合・検証・理解確認済み） | [学習記録](learning/two-ply-outcome-ties.md) | [選択方針](knowledge/31-weak-move-selection.md) | [承認済み設計](plans/2026-10-10-evaluation-next-stage-design.md) | [承認済み計画タスク2の次の1項目](plans/2026-10-10-two-ply-implementation-plan.md) | [引き継ぎ](handover-two-ply-outcome-ties.md) |
| 勝ち＞通常＞負けの選択を確認する（1項目main統合・検証・理解確認済み） | [学習記録](learning/two-ply-outcome-order.md) | [選択方針](knowledge/31-weak-move-selection.md) | [承認済み設計](plans/2026-10-10-evaluation-next-stage-design.md) | [承認済み計画タスク2](plans/2026-10-10-two-ply-implementation-plan.md) | [引き継ぎ](handover-two-ply-outcome-order.md) |
| 空候補で抽選しないことを確認する（1項目main統合・検証・理解確認済み） | [学習記録](learning/two-ply-empty-candidates.md) | [選択方針](knowledge/31-weak-move-selection.md) | [承認済み設計](plans/2026-10-10-evaluation-next-stage-design.md) | [承認済み計画タスク2](plans/2026-10-10-two-ply-implementation-plan.md) | [引き継ぎ](handover-two-ply-empty-candidates.md) |
| 相手の応手がなく、詰みでもない場合の通常評価（指定1項目main統合・検証・理解確認済み） | [学習記録](learning/two-ply-no-reply.md) | [選択方針](knowledge/31-weak-move-selection.md) | [承認済み設計](plans/2026-10-10-evaluation-next-stage-design.md) | [承認済み計画タスク2](plans/2026-10-10-two-ply-implementation-plan.md) | [引き継ぎ](handover-two-ply-no-reply.md) |
| 二手後に自分の手がなく、詰みでもない場合の通常評価（指定1項目main統合・検証・理解確認済み） | [学習記録](learning/two-ply-leaf-no-move.md) | [選択方針](knowledge/31-weak-move-selection.md) | [承認済み設計](plans/2026-10-10-evaluation-next-stage-design.md) | [承認済み計画タスク2](plans/2026-10-10-two-ply-implementation-plan.md) | [引き継ぎ](handover-two-ply-leaf-no-move.md) |
| 例外を隠さず伝える確認（指定1項目main統合・検証・理解確認済み） | [学習記録](learning/two-ply-invalid-move-errors.md) | [選択方針](knowledge/31-weak-move-selection.md) | [承認済み設計](plans/2026-10-10-evaluation-next-stage-design.md) | [承認済み計画タスク2](plans/2026-10-10-two-ply-implementation-plan.md) | [引き継ぎ](handover-two-ply-invalid-move-errors.md) |
| 二手で駒得探索を止める確認（指定1項目main統合・検証・理解確認済み） | [学習記録](learning/two-ply-depth-boundary.md) | [選択方針](knowledge/31-weak-move-selection.md) | [承認済み設計](plans/2026-10-10-evaluation-next-stage-design.md) | [承認済み計画タスク2](plans/2026-10-10-two-ply-implementation-plan.md) | [引き継ぎ](handover-two-ply-depth-boundary.md) |
| 枝の独立性の確認（指定1項目main統合・検証・理解確認済み） | [学習記録](learning/two-ply-branch-independence.md) | [選択方針](knowledge/31-weak-move-selection.md) | [承認済み設計](plans/2026-10-10-evaluation-next-stage-design.md) | [承認済み計画タスク2](plans/2026-10-10-two-ply-implementation-plan.md) | [引き継ぎ](handover-two-ply-branch-independence.md) |
| 時計入力を受けて応答を止める仕組みの学習・設計だけ（設計・main統合・理解確認完了、実装未着手） | [学習・合意](learning/clock-input-time-management.md) | [USI応答](knowledge/usi-engine-response.md) | [承認済み設計](plans/2026-10-11-clock-input-time-management-design.md) | — | [引き継ぎ](handover-clock-input-time-management.md) |
| 時計設定・時間配分（main統合・検証・理解確認完了） | [学習・確認](learning/time-budget-implementation-plan.md) | [設定・計算](knowledge/time-budget.md) | [全体設計](plans/2026-10-11-clock-input-time-management-design.md) | [計画案](plans/2026-10-12-time-budget-implementation-plan.md) | [引き継ぎ](handover-time-budget-implementation-plan.md) |
| USI時計受付・設定接続（main統合・理解確認完了） | [学習・レビュー](learning/usi-clock-settings-implementation-plan.md) | — | [承認済み全体設計](plans/2026-10-11-clock-input-time-management-design.md) | [承認済み計画・実績](plans/2026-10-12-usi-clock-settings-implementation-plan.md) | [引き継ぎ](handover-usi-clock-settings-implementation-plan.md) |
| 探索停止・途中結果（main統合・理解確認済み） | [学習・実装レビュー](learning/search-stop-implementation-plan.md) | [探索部品](knowledge/search-stop.md) | [承認済み全体設計](plans/2026-10-11-clock-input-time-management-design.md) | [承認済み計画・実績](plans/2026-10-12-search-stop-implementation-plan.md) | [開始時引き継ぎ](handover-search-stop-implementation-plan.md) |
| 入力並行処理・USI接続（main統合・検証・理解確認済み） | [学習・作成記録](learning/input-concurrency-usi-plan.md) | — | [承認済み全体設計](plans/2026-10-11-clock-input-time-management-design.md) | [計画案](plans/2026-10-12-input-concurrency-usi-implementation-plan.md) | [開始時引き継ぎ](handover-input-concurrency-usi-plan.md) |
| 時計・停止接続後の実機確認条件（部分結果・main統合・理解確認完了） | [学習・レビュー](learning/clock-stop-real-check-conditions.md) | — | [条件・実績](plans/2026-10-12-clock-stop-real-check-conditions.md) | — | [開始時引き継ぎ](handover-clock-stop-real-check-conditions.md) |
| CLIの三方式選択（タスク3、新セッション準備のみ） | — | [選択方針](knowledge/31-weak-move-selection.md) | [承認済み設計](plans/2026-10-10-evaluation-next-stage-design.md) | [承認済み計画タスク3](plans/2026-10-10-two-ply-implementation-plan.md#タスク3cliから三方式を選ぶ) | [引き継ぎ](handover-cli-three-policies.md) |

## 例外と履歴の読み方

- 初期段階の設計は `docs/design/` にあります。後期の設計仕様は `docs/plans/*-design.md` にあり、今後の設計仕様もこちらへ置きます。既存ファイルは移動しません。
- `docs/knowledge/32-drop-order-maintenance.md` と `docs/knowledge/32-human-vs-computer-cli.md` は番号が重複しています。番号ではなく「駒打ち順」「人間対コンピュータ」という題名とテーマで識別します。
- `docs/superpowers/plans/2026-09-13-initial-position.md` は初期配置実装時の計画履歴です。
- 引き継ぎに記録されたブランチ、HEAD、テスト件数、次の行動は作成時点の情報です。現在値は `git status --short --branch` と現役の再開案内で確認します。

## 更新規則と入口の履歴

更新時は[文書更新ガイド](documentation-guide.md)に従う。再開用プロンプトの本文は対応する引き継ぎに置き、再開案内からその節へリンクする。

整理前の入口文書は[再開案内の履歴](resume-history.md)、[候補・選定履歴](next-topics-history.md)、[方向性の履歴](project-direction-history.md)に保存している。

CLIの三方式選択（計画タスク3、main取り込み・検証・理解確認完了）は[実施記録](learning/cli-three-policies.md)、開始時点は[引き継ぎ](handover-cli-three-policies.md)を参照する。

USIへの三方式の通知・受付（計画タスク4先頭2項目のみ、main取り込み・検証・最後の理解確認完了）は[実施記録](learning/usi-three-policies.md)、開始背景と再開手順は[引き継ぎ](handover-usi-three-policies.md)を参照する。

USI新方式の局中固定・次局継承（計画タスク4の1項目のみ、main取り込み・検証・理解確認完了）は[実施記録](learning/usi-policy-lifetime.md)、開始背景は[引き継ぎ](handover-usi-policy-lifetime.md)を参照する。

USI新値後の未知値保持（計画タスク4の1項目のみ、main取り込み・検証済み、理解確認完了）は[実施記録](learning/usi-invalid-value.md)、開始背景は[引き継ぎ](handover-usi-invalid-value.md)を参照する。

関数境界でのUSI新方式の実応答（計画タスク4の1項目のみ、main取り込み・検証・理解確認完了）は[実施記録](learning/usi-function-response.md)、開始背景は[引き継ぎ](handover-usi-function-response.md)を参照する。

実プロセスのUSI新方式応答（計画タスク4の実プロセス項目のみ）は[実施記録](learning/usi-process-response.md)、開始背景は[引き継ぎ](handover-usi-process-response.md)、現在地は[再開案内](resume.md)を参照する。

三方式の選択時間計測（承認済み計画タスク5の時間計測1項目のみ）は[条件・結果・実施記録](learning/selection-timing.md)、開始背景は[引き継ぎ](handover-selection-timing.md)を参照する。

タスク5全体の最終確認は[照合・検証・残件の記録](learning/two-ply-final-check.md)、開始背景・再開手順は[引き継ぎ](handover-two-ply-final-check.md)、現在地は[再開案内](resume.md)を参照する。

実用性判断の追加条件案は[ShogiHome使用感確認案](plans/2026-10-11-two-ply-usability-check.md)を参照する。承認後の実施・時計誤設定の訂正・ログ照合・欠測・設定復帰は[実施記録](learning/two-ply-final-check.md#承認後のshogihome確認実績2026-10-11事後記録)へ保存した。今回の待ち時間は本人が「許容できる」と回答。main統合・取り込み先検証・最後の理解確認まで完了。

40手目の長考調査の[範囲・結果](plans/2026-10-11-long-think-scope-design.md)と[実施記録](learning/long-think-scope-design.md)を参照する。選定・開始時の背景・証拠パスは[引き継ぎ](handover-long-think-scope.md)、現在地は[再開案内](resume.md)を参照する。

本人が選んだ次テーマ「時計入力を受けて応答を止める仕組みの学習・設計だけ」の開始背景・物理状態・再開用プロンプトは[引き継ぎ](handover-clock-input-time-management.md)、現在地は[再開案内](resume.md)を参照する。2026-10-12に設計全体を承認。実装計画作成・実装は未承認で未着手。main統合は本人の別承認後に完了し、最後の理解確認も完了。

時計入力の確認方法と比較資料は[確認範囲の抜け漏れ点検](plans/2026-10-12-clock-input-verification-review.md)を参照。

探索停止・途中結果の実装計画だけの開始資料は[新セッション引き継ぎ](handover-search-stop-implementation-plan.md)。引き継ぎは準備時点の履歴。現在の実装・統合承認段階は[再開案内](resume.md)、検証とレビューは[学習・作成記録](learning/search-stop-implementation-plan.md)を参照する。

入力並行処理・USI接続は計画承認後に実装開始済み。[計画案](plans/2026-10-12-input-concurrency-usi-implementation-plan.md)、[学習・作成記録](learning/input-concurrency-usi-plan.md)、現在の承認段階は[再開案内](resume.md)を参照する。開始時の背景は[引き継ぎ](handover-input-concurrency-usi-plan.md)に保持する。

## 研究A

- [玉の危険度と勝率曲線の学習記録](learning/king-unsafety-research.md)
- [既存の玉周辺安全度を勝率曲線で検証する計画](plans/2026-12-03-king-unsafety-research.md)

## 研究C

- [局面の重みを対局成績で選ぶ実装計画](plans/2026-12-11-training-position-weight-research-implementation-plan.md)
- [局面の重みを対局成績で選ぶ承認済み設計](plans/2026-12-11-training-position-weight-research-design.md)
- [学習に使う局面の重みの学習記録](learning/training-position-weight-research.md)
- [学習に使う局面の重みの引き継ぎ](handover-training-position-weight-research.md)

## 研究B

- [棋譜から評価項目の重みを学ぶための引き継ぎ](handover-evaluation-weight-research.md)
- [研究Bの学習記録](learning/evaluation-weight-research.md)
- [玉周辺安全度の重み学習の承認済み設計](plans/2026-12-09-evaluation-weight-research-design.md)
- [玉周辺安全度の重み学習の実装計画](plans/2026-12-09-evaluation-weight-research-implementation-plan.md)
