# 静止探索の本比較とShogiHome確認 実装計画

> **状態:** 2026-11-08、本人が本設計と本実装計画を明示承認。Task 1〜3の実装・検証・独立レビュー・文書記録は完了。本人から実施段階の別承認を得てTask 4の40局CVCを完了し、全局の合法再生と分析を記録した。Task 5のShogiHome操作は実施段階の別承認待ち。最終ブランチレビューはCritical 0 / Important 0 / Minor 1で、Minor（中断ログ時計の不整合）は保留。main統合・pushも未承認。
>
> **AIエージェントへの指示:** REQUIRED SUB-SKILL: この計画を実行するにはexecuting-plansスキルを使用する。承認前はコード・テストを変更せず、CVC・ShogiHomeの比較も実行しない。

**目標:** 通常CLI CVCでq2/q4を再現可能な共通序盤・時計・結果ログのもとで比較し、ShogiHomeのUSI選択へq2/q4を追加して各一局の操作を確認する。

**アーキテクチャ:** 既存の制御付き探索方針をUSI Difficultyへ写像する。通常CLI CVCには固定seedの8手ランダム序盤を任意に追加し、指定がない対局は従来動作を維持する。既存一局JSONLを使い、序盤のpolicyと比較対象のpolicyを分けて解析する。

**技術スタック:** Python 3.14以上、標準ライブラリ、既存unittest、JSON Lines、ShogiHome USI。

**仕様 (Spec):** [設計案](2026-11-08-quiescence-main-comparison-design.md)

## グローバル制約

- 通常探索深さ・静止探索上限・評価値・時計予算式・停止制御は変更しない。
- 既存CLI方式番号とUSI Difficulty値、デフォルトRandom、ログなし対局の挙動を維持する。
- 8手の共通序盤とseed指定はCVCの任意機能とし、CVC以外または一局ログなしでは開始前に拒否する。
- パブリックなクラス・メソッドのdocstringは日本語で記す。テストメソッドには日本語のwhy:コメントを置く。
- テスト十分性は件数でなく、契約・代表ケース・検出対象・未検証で説明する。
- 既存未追跡比較データ、.antigravity/tasks、migration-preservation、worktree-preservationを変更・整理しない。
- main統合・push・40局の長時間比較・ShogiHome操作は、本計画のコード実装承認だけで始めず、各実行段階で必要な明示承認を得る。

## レビューフォーカス

1. q2/q4のUSI値を逆に写像すると表示と実探索がずれるため、option列と最初のgoの内部policyを個別に照合する。
2. 序盤切替をply 7または9で行うと共通8手条件が崩れるため、ply 0〜7の両側Random、ply 8の比較policyを検査する。
3. seedを無視・取り違えると先後入替局で共通序盤にならないため、同seedの8手列・ply 8局面が一致することを検査する。
4. seedオプションを人間対局またはログなしCVCへ適用すると再現条件を失うため、CVC以外または--game-logなしではゲーム開始前に拒否する。
5. game_startのseed/序盤長や一手ごとのpolicyが欠けると解析区間を誤分類するため、記録内容と実着手のply・SFEN・policyを照合する。

## テスト契約と範囲

| 契約 | 代表ケース | 検出対象 | 既存テストの補完 | 未検証範囲 |
| --- | --- | --- | --- | --- |
| USI表示値と探索policyが一致する | q2・q4それぞれでoption応答と最初のgoを確認 | 値の逆転、option未通知、既定Randomの変更 | 既存のUSI大小文字・未知値・局内固定テスト | ShogiHomeの全版でのUI表示 |
| 共通序盤の長さ・乱数が再現可能 | ply 0〜7、ply 8境界、同seedの先後入替、異seed | 切替境界の1手ずれ、片側のみRandom、seed無視 | 既存の先後別policy・CVCイベント・時計テスト | 10 seed以外の全seed値、別Python実装 |
| seed付き起動はCVCに限る | CVC成功、HVC/HVHで開始前拒否、seedなし互換 | 不正モードでの設定適用、既存起動の変更 | 既存のモード別引数・ログ拒否テスト | 対応外の将来CLIオプション組合せ |
| 共通序盤の手数指定を検証する | 非負整数、負数、実数、真偽値、人間対コンピュータ | 負数・実数・boolや人間対局への注入 | 既存の対局開始前設定検査 | Python外部API以外の型変換経路 |
| ログから序盤と評価手を分離できる | game_startのseed/序盤長、turnイベントのpolicy/ply、各SFENを再生局面と照合 | 解析区間の誤分類、手番・方式の取り違え、SFEN手数のずれ | 既存のJSONL flush・終局・時計ログテスト | 強制電源断時の永続保証（今回保証しない） |

主要テストの想定assertion例:

```python
def test_opening_policy_switches_after_eight_plies(self):
    # why: 8手境界がずれると、共通序盤でなく比較方式の手が混ざる。
    self.assertEqual(policies[:8], [MoveSelectionPolicy.RANDOM] * 8)
    self.assertEqual(policies[8], selected_policy)
```

```python
def test_answers_usi_with_quiescence_difficulty_values(self):
    # why: q2/q4を逆に公開すると、画面の方式名と実探索上限が食い違う。
    self.assertIn("var AlphaBeta4Q2", option_line)
    self.assertIn("var AlphaBeta4Q4", option_line)
    self.assertIs(
        mapping["alphabeta4q2"], MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2
    )
    self.assertIs(
        mapping["alphabeta4q4"], MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q4
    )
```

## 実装対象ファイル

| ファイル | 役割 |
| --- | --- |
| kaname_shogi/usi_engine.py | USI Difficulty一覧と内部policy写像 |
| tests/test_usi_engine.py | option通知、設定値、局内固定、未知値保持 |
| tests/test_usi_engine_launcher.py | 実行ファイル入口のDifficulty応答列 |
| tests/test_usi_four_ply.py | USI入口の探索policy・合法bestmove |
| tests/test_cli_game_log.py | 既存のUSI非公開アサーションを新しい公開契約へ更新 |
| kaname_shogi/cli.py | CVCの8手Random序盤と選択policyへの切替 |
| kaname_shogi/__main__.py | --opening-seed解析、CVC制約、seed付きrngとログ来歴 |
| tests/test_cli.py | 先後ごとの序盤切替、時計・着手挙動 |
| tests/test_cli_entrypoint.py | 引数検証、CVC限定、seed伝播 |
| tests/test_cli_game_log.py | seed/序盤長/policy列のログと既存経路回帰 |
| README.md | seed付きCVC序盤とUSI Difficultyの利用案内 |
| docs/knowledge/usi-engine-response.md | q2/q4のUSI設定・局内固定仕様 |

## タスク 1: q2/q4をUSI Difficultyへ追加

USI文字列AlphaBeta4Q2はFOUR_PLY_ALPHA_BETA_Q2、AlphaBeta4Q4はFOUR_PLY_ALPHA_BETA_Q4へ対応させる。静止探索上限2/4の実装は既存game_searchを再利用する。

- [x] tests/test_usi_engine.pyへoption一覧と設定後最初のgoのテストを追加する。テスト名はtest_answers_usi_with_quiescence_difficulty_values、test_applies_quiescence_difficulty_to_matching_search_policy等とし、各テストメソッドに日本語のwhy:コメントを記す。
- [x] tests/test_usi_four_ply.pyに実入口で各値を設定し、Difficulty一覧が値を通知し、平手初手後の局面から返るbestmoveが合法で余分な診断出力がないことを検査するテストを追加する。
- [x] tests/test_cli_game_log.pyに残っていた「USIではq2/q4を公開しない」旧アサーションを、新しい公開契約の確認へ更新する。
- [x] 対象テストを実行し、未対応optionまたは内部policyのassertion失敗としてRedを確認する。読み込みエラーはRedに数えない。
- [x] kaname_shogi/usi_engine.pyのDifficulty一覧と写像へ二値を追加する。大小文字無視・未知値保持・usinewgame後の設定継承は既存契約を保つ。
- [x] 対応テストを再実行し、option表示・q2/q4写像・合法bestmoveのGreenを確認する。
- [x] q2/q4写像を入れ替える変異、option行から一値を除く変異が対象assertionで失敗することを隔離コピーで確認する。
- [x] READMEとdocs/knowledge/usi-engine-response.mdにUSI値、通常深さ4と追加上限2/4、既定値が変わらないことを記す。
- [x] ステージ対象を明示し、Conventional Commit形式で実装をコミットする。コミット本文にはUSIへ選択肢を加える理由を日本語で記す。

## タスク 2: 再現可能な共通8手序盤をCVCへ追加

cli.run_gameへkeyword-only引数opening_random_plies: int = 0を追加する。0は既存動作、正値はCVCだけに許し、現在plyが指定数未満の両側の探索方針をRANDOMにする。__main__.mainは--opening-seed INTがある場合だけrandom.Random(INT)を注入し、8 pliesを指定してgame_startへseedとopening_random_plies=8を追加する。

- [x] tests/test_cli.pyへtest_opening_policy_switches_after_eight_pliesを追加する。日本語why:コメントを置き、ply 0〜7は両側RANDOM、ply 8から側ごとの選択policyとなることをturn_start/turn_resultのpolicy・plyと実着手でassertする。
- [x] tests/test_cli.pyへtest_seeded_opening_is_same_across_swapped_policiesを追加する。日本語why:コメントを置き、同seed・逆先後で最初の8手とply 8局面が一致し、異なるseedの固定fixtureでは序盤が異なることをassertする。
- [x] tests/test_cli.pyへtest_rejects_invalid_opening_random_pliesを追加する。日本語why:コメントを置き、負数・実数・真偽値とCVC以外の正値指定を対局開始前に拒否することをassertする。
- [x] tests/test_cli_entrypoint.pyへtest_opening_seed_is_restricted_to_cvc_and_forwardedを追加する。日本語why:コメントを置き、seedがrngとrun_gameへ渡ること、CVC以外・--game-logなし・不正seedでは対局前に拒否すること、seedなし呼出しが変わらないことをassertする。
- [x] tests/test_cli_game_log.pyへtest_opening_seed_metadata_and_policy_sequence_are_loggedを追加する。日本語why:コメントを置き、game_startのseed/8 plies、turnイベントのRandom序盤から比較policyへの切替をassertする。既存ファイル保護とログ故障の経路も維持する。
- [x] 対象テストを実行し、未対応API/optionのRedと序盤policy・seed比較を確認する。metadataテストは未実装signatureで先に失敗しており、metadata欠落だけのRedとしては扱わず、完成後のseed欠落変異で同 assertion が失敗することを別に確認する。読み込み失敗は失敗証拠にしない。
- [x] cli.run_gameにCVC限定・非負整数の検証を追加し、ply境界でRANDOMからスナップショット済みの選択policyへ切り替える。時計・合法手適用・終局処理は共通経路を使う。公開メソッドのdocstringを日本語で更新する。
- [x] __main__.mainへ--opening-seed INTを追加し、seed指定時にCVCかつ--game-log指定であることを対局開始前に検証して、random.Random(seed)・8 plies・game_start metadataへ伝える。
- [x] 対応テストを再実行し、policy境界・同seed序盤・モード拒否・ログmetadataのGreenを確認する。
- [x] 境界を7/9へ動かす、後手だけRandomにする、seedを無視する、game_startからseedを除く変異が意図したassertionで失敗することを隔離コピーで確認する。
- [x] READMEへseed付きCVC実行を追記する。seedなしの通常CLIは従来の平手開始・一局固定policyを保つ。
- [ ] ステージ対象を明示し、Conventional Commit形式で実装をコミットする。コミット本文には同一棋譜の過剰反復を避ける理由とseed再現性を日本語で記す。

## タスク 3: 実装後の検証と記録

- [x] import変更時は.venv/bin/ruff check --select I --fix .を実行して差分確認し、続けて.venv/bin/ruff format .、.venv/bin/ruff check .、git diff --checkを実行する。
- [x] 対応する単独unittestを実行後、通常の全体検証python3 scripts/run_tests_parallel.pyを実行する。
- [x] 正の秒読みを使う短い実プロセスCVCで、共通Random序盤、切替後のq policy、seed付きJSONL、合法な実着手を確認する。これは40局比較の代用ではない。
- [x] 一局ログを合法再生し、同seed序盤一致、各turn_start/turn_resultとgame_endのSFEN全体・ply、時計式、終局行の対応を確認する。
- [x] Refactor要否を判断し、変更の有無にかかわらず独立コードレビューを行う。Critical/Importantを直した場合は対応テスト・全体検証・レビューを再実施する。レビューでは契約、代表ケース、検出対象、既存テストの補完、未検証事項を記す。
- [x] 学習記録・設計・README・知識・再開案内・索引を実績に合わせて更新する。main統合・pushはしない。
- [x] 記録を確認後、必要な実装・検証記録だけをConventional Commit形式でコミットする。コミット本文は日本語とする。

## タスク 4: 40局のCVC本比較（実装後の別承認）

- [x] 実装HEAD、追跡差分、Python/Ruff/hooksPath、clock設定を確認し、新規出力先data/comparison/runs/quiescence-game-evaluation-main-2026-11-08/が未存在であることを確認する。
- [x] seed manifestを作成し、2026110801〜2026110810の各seedについて8手列の合法性・一意性をpreflightで確認する。各seedはq2・q4の先後入替2局ずつ、合計40局を一局一JSONLで逐次実行する。CLI方式番号はbaseline 5、q2 9、q4 10、時計10/30、平手開始。
- [x] 各対局は終局まで行う。タイムアウトは結果として残し、故障・不完全ログがあれば後続を停止して原因確認する。既存ログを上書きしない。
- [x] 進捗確認・完了照合を別に行う。報告にはJSTの今回/次回確認時刻、完了seed組・完了局数、終局/未開始/進行中/故障/中断、経過・予測残り時間を含める。途中結果から強さを判定しない。
- [x] 全ログを合法再生し、開始SFEN・seed・序盤8手・先後policy・時計・時間切れ・最終SFEN・終局を照合する。勝敗/点数はseed別と先後別、探索時間分布はply 8以降のpolicy別にまとめる。分析用一時スクリプトは標準ライブラリのみとし、汎用分析CLIは追加しない。
- [x] 完了後に結果を記録する。20局/組は探索的材料で、統計的有意差や一般棋力を結論しない。

### Task 4 実施結果（2026-11-08）

本人から40局比較の実施段階で明示承認を受け、40局を終局まで実行した。全局status `completed`、時間切れ・故障・中断0。40件のJSONLを合法再生し、2,466手、時計差引き・期限・seed序盤・最終SFEN・終局の照合に成功した。壁時計経過は開始・完了時刻差で24,611.5秒、進捗JSONの単調時計累計は23,300.2秒（停止・再開の間を含まない）。

q2は1勝12分7敗・7.0点/20（baseline 13.0点）、q4は1勝11分8敗・6.5点/20（baseline 13.5点）。候補先手/後手別の点数はq2が2.5/4.5、q4が1.0/5.5。ply 8以降の探索時間中央値はbaseline 16.368秒、q2 0.428秒、q4 0.685秒。時間切れ0だが静止探索上限で探索状態が中断した応答がq2 603件・q4 432件ある。少数局の記述結果なので棋力差や統計的有意差を結論しない。全分布、実行上の検証器キー誤認と再開、ETA欄の制限は、学習記録および `data/comparison/runs/quiescence-game-evaluation-main-2026-11-08/analysis-summary.json` に記録した。

## タスク 5: ShogiHomeでq2/q4各一局を確認（実装・レビュー後の別承認）

- [ ] shogihome-connectionスキルと接続ガイドを再確認し、現在画面の版、登録先ランチャー、USI_Ponder、監視タブ、未保存棋譜、USIログ設定を照合する。
- [ ] ログ設定・登録・Ponderの変更が必要な場合、現在値・具体変更・保存・再起動・復帰手順を提示し、実機操作の明示承認を得る。未承認の設定変更は行わない。
- [ ] q2・q4各一局を平手初期局面・人間先手（アシスタント）・エンジン後手・10分＋30秒で終局まで行う。人間側は合法手を選び、勝敗をCVCへ混ぜない。
- [ ] USIログからDifficulty設定、position/go/bestmoveの応答を確認し、画面結果・棋譜との食い違いを記録する。監視タブでセッション終了を確認し、ログ設定を元へ戻して反映を確かめる。

## 未検証・未承認

- Task 1のUSI接続は実装済み。未対応option・誤写像のRedを確認し、対象75件/4モジュールと全1,175件/97モジュールが成功。Ruff、差分検査、二種類の変異確認、独立レビューを完了。
- Task 2の共通8手序盤とseed付きJSONL、Task 3のSFEN/ply整合・実プロセスCVC・合法再生・全体検証・独立レビューでの修正再確認を完了。seed metadata専用の初回RedはAPI署名Redに先行を遮られたため、同条件のseed省略変異がテストで失敗することを別に確認した。
- 最終レビューのMinor（保留）: 着手適用後・turn_result保存後に盤面表示でCtrl-Cになる場合、外側clockの代入前なのでinterrupted game_endのremaining_nsが一手前の値。完局のみを本比較へ使い、後続は未完ログで停止する計画のため今回は変更しない。
- Task 4の40局比較は完了した。全局を合法再生し、q2/q4に時間切れはなかったが、20局/組の結果から方式の棋力を結論しない。
- ShogiHomeの現在画面・設定値・登録パス・USIログ・q2/q4実起動は未確認。
- main統合・push・大テーマ全体の完了は未承認。
