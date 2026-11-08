# 静止探索の通常CLI接続・分析ログ・4局予備観察の実装計画

> **AIエージェントへの指示:** 実装時は`executing-plans`を使用し、独立コードレビューには別のレビュアーを使用する。本計画は2026-11-07に本人から「承認する」と明示承認された。Task 1〜3は完了し、Task 4の全体検証・4局予備観察はこれから行う。mainへの統合・pushは別承認が必要。

**目標:** 通常CLIでbaseline・q2・q4を選べるようにし、一回の探索の情報と対局時計を記録して、合意済み4局の時間面を分析する。

**アーキテクチャ:** `game_search`に詳細結果の境界を追加し、旧入口は互換変換として残す。CLIが時計・着手・終局の事実をイベント化し、専用のJSON Lines保存操作へ渡す。既存の静止探索・時計・予算・千日手処理を使い、USIには新方式を公開しない。

**技術スタック:** 現行READMEのPython 3.14以上、標準ライブラリ、unittest、固定Ruff 0.16.10。今回確認済み環境はPython 3.15.2。

**仕様:** [承認済み設計](2026-11-07-quiescence-game-evaluation-design.md)。本人は2026-11-07、設計書全体に「yes」、本実装計画全体に「承認する」と回答した。コード変更と本計画の4局予備観察は承認済み。mainへの統合・pushは含まれない。

## グローバル制約

- 作業先は`/Users/oki2a24/kaname-shogi`、ブランチは`codex/quiescence-game-evaluation`。別worktree・cloneを作らない。未追跡比較データ・保全資料は保持し、一括stageしない。
- 既存選択肢・番号・既定値を保持する。baselineは既存AlphaBeta4。q2・q4は通常最大4手と末端追加最大2・4手。探索・評価・予算式・時計・千日手規則を改良しない。
- 未完了の評価・手を採用せず、最終完了反復か合法予備手を使う。応答抑制を投了へ変換しない。予備手と浅い完了反復を区別する。
- 計時は予算計算前から探索結果返却まで。局面のログ専用準備は計時前、書込・表示は計時後。合法候補返却時の経過が開始残り＋秒読み以上なら時間切れで非着手。
- ログは任意、CVC限定、新規作成専用、UTF-8 JSON Lines、一手ごとにflush。既存ファイルを上書きせず、書込故障では明示して停止。途中再開・OS障害に対する保存保証は追加しない。
- 4局は平手・各側10分＋秒読み30秒・逐次実行。時間切れは置き換えず残りを続行。故障時は後続を止めて原因確認。本比較・USI接続・ShogiHome条件は別途相談。
- 日本語で説明・docstring・記録。型はデータか操作かを説明。公開操作には引数・戻り値・副作用・前提・理由を記す。テスト名は英語、日本語docstringに検出対象を記す。
- 各振る舞いについてRed理由→最小実装→Green→Refactor要否→独立レビュー→記録。importエラーだけでRed完了としない。Critical/Importantを解消して再検証・再レビューする。
- import変更時は`.venv/bin/ruff check --select I --fix .`、続いて`.venv/bin/ruff format .`、`.venv/bin/ruff check .`、差分確認と関連テスト。通常全体は`.venv/bin/python3 scripts/run_tests_parallel.py`。hookを回避しない。
- main統合・pushはそれぞれ別の本人承認が必要。今回の計画承認を統合承認に読み替えない。

## レビューフォーカス

1. 後手・初回上限未完了でも予備手を深さ1完了と偽らず、前回完了手へ戻す（Task 1・3）。
2. 残り0・期限同値・手なし・抑制が重なる場合に時間切れ／投了／中断を混同しない（Task 3）。
3. 着手後や終局保存中の書込故障で、実際に指した手や元の例外がログから消えない（Task 2・3）。
4. 既存CLIの旧方式・既定起動・USIの手選択と公開一覧を変えず、追加の観測で再探索しない（Task 1・3・4）。
5. 部分行・終了行なし・未完了の探索開始を完局や勝者へ補完せず、Git取得不能を製品故障にしない（Task 2・4）。

## ファイル構成と境界

| 対象 | 責任 |
| --- | --- |
| `kaname_shogi/movegen.py` | policy列挙へq2/q4だけ追加。旧一手探索アルゴリズムは変更しない |
| `kaname_shogi/game_search.py` | 詳細探索と旧結果への変換、方式に応じた操作セット選択 |
| 新規`kaname_shogi/game_log.py` | JSON Lines書込・来歴取得。対局規則や探索を担当しない |
| `kaname_shogi/cli.py` | 選択肢・詳細結果・時計・実着手・終局からイベントを生成 |
| `kaname_shogi/__main__.py` | 任意の`--game-log`、CVC検査、保存先の所有・終了処理 |
| 新規`tests/test_game_log.py`・`tests/test_cli_game_log.py` | 保存契約・対局イベント・故障の検査 |
| 既存`test_game_search`・`test_cli`・`test_cli_time_control`・`test_cli_entrypoint` | 接続変更の固有検証・回帰。探索の偽装箇所を新境界へ追従 |
| README・今回の設計/学習記録・再開案内・索引 | 利用方法、承認、実績、未検証を更新 |

詳細結果を表す不変データ`GameSearchResult`は、`response: movegen.SearchResult`、`search_completion: ControlledCompletion | None`、`completed_depth: int | None`、`used_fallback: bool | None`を持つ。`response`は旧応答、後三欄は詳細。通常四手・q2・q4・全幅は詳細を持ち、旧一手方式は取得できない深さ・予備手情報をNoneにする。手なし・抑制の`used_fallback`はFalseとし、抑制時に完了手を応答へ復活させない。

`game_search.search_move_detailed(position: Position, policy: MoveSelectionPolicy, rng: Random, control: SearchControl) -> GameSearchResult`を追加する。既存`search_move`は一度だけこれを呼び`.response`を返す。`FOUR_PLY_ALPHA_BETA_Q2/Q4`をpolicyへ追加し、制御付きのこの入口からだけ静止探索を使う。旧無制御`choose_move`は新policyを受け付けない。CLIメニューは9=q2、10=q4、5=baselineを維持する。静止探索上限は旧応答ではINTERRUPTED、詳細ではQUIESCENCE_LIMITを保持する。

`game_log.GameLog(path: Path)`は新規ファイルを所有する保存操作。`write(event: dict[str, object]) -> None`、`close() -> None`とコンテキスト管理を提供する。入出力故障は`GameLogError`へ原因付きで包む。`collect_provenance() -> dict[str, object]`はPython版、Git HEAD、追跡差分有無と差分のSHA-256を取得する。shellを介さないsubprocess、各2秒のtimeout、失敗時は該当欄Noneと理由を返す。未追跡物を列挙せず、差分本文や秘密情報をログに出さない。呼出しは対局開始前の一回だけ。

`cli.run_game`の末尾に任意の`event_sink: Callable[[dict[str, object]], None] | None = None`と`log_metadata: Mapping[str, object] | None = None`を追加する。既定の戻り値`GameRecord`と既存引数は維持する。sinkはCVC以外では開始前ValueError。通常CLIはログの有無によらず詳細探索を一回だけ呼び、ログなしならSFEN化・来歴取得・ファイル出力をしない。

## ログ形式の具体化

全行に`format="kaname-shogi-game-log-v1"`と`event`を付ける。イベントは`game_start`、`turn_start`、`turn_result`、`game_end`。先後は`sente/gote`、方式はpolicy.nameの文字列（既存policy.valueはauto由来の整数なので使わない）。時刻はUTCのISO形式（表示報告はAsia/Tokyo）、消費・残り・余裕は整数nsとする。

- `game_start`：`started_at`、`initial_sfen`、`policies`、`clock_settings`、`time_config`、`provenance`。Fractionの設定値は分子・分母を保持し、floatへ変換しない。
- `turn_start`：`turn_id`（1から連続）、`ply`（成功手数）、`side`、`policy`、`sfen_before`。既存`SfenPosition`・`format_sfen`で成功手数＋1をSFEN手数へ渡す。保存後に計時開始。
- `turn_result`：同じ`turn_id/ply/side/policy`、`candidate_move`（USI表記またはnull）、`applied`、`elapsed_ns`、`remaining_before_ns/remaining_after_ns`（両側）、`target_ms/maximum_ms`、`deadline_margin_ns`、`expired`、`response_completion`、`search_completion`、`completed_depth`、`move_source`。
- `move_source`は`completed_iteration/legal_fallback/none/unknown`。手なし・抑制はnone、四手系は最終完了記録の有無で決定、それ以外はunknown。時間切れでも返却候補の出所を保持するが`applied=false`。
- `game_end`：`status=completed/interrupted/fault`、`reason`、`winner`、`ply`、`final_sfen`、`remaining_ns`。reasonは`resignation/checkmate/timeout/repetition/perpetual_check_loss/unresolved_double_perpetual_check/suppressed/eof/keyboard_interrupt/exception`。双方連続王手未裁定はstatus=interrupted、winner=null。例外は型名だけを記録し、元の例外を再送出する。

一手の時計判定・実着手を確定してから結果イベントを保存する。局面適用中の故障なら開始行が未完了のまま残り、正常な着手結果を捏造しない。成功手の結果保存後、千日手や投了等を判定した既存箇所から終了行を一度だけ保存する。ログ書込失敗後は同じsinkへの追加書込を試さず、元の原因を標準エラーへ出して終了する。他の探索例外の終了記録に失敗しても元の探索例外を優先する。closeも既存の故障を上書きせず、既存故障がなかった場合だけclose故障を主原因にする。

## Task 1：詳細探索境界とq2/q4の接続

**変更** `movegen.py`・`game_search.py`。**テスト** `tests/test_game_search.py`。

**消費** 既存`search_controlled`・`make_controlled_operations`・`make_quiescence_operations`。**生産** 上記`GameSearchResult`・`search_move_detailed`・新policy。

- [x] 準備として環境版・hook・Git差分を再確認し、`.venv/bin/python3 scripts/run_tests_parallel.py`で今回の製品変更前baselineを記録する。過去の件数を流用しない。
- [x] 通常完了・深さ2完了後の通常停止／静止探索上限・初回上限・手なし・抑制を先後両側で表にし、小さい既存結果データを使ったテストを一つずつ作る。読み込みを通す最小の宣言後、情報欠落や誤変換によるassertion failureを確認する。
- [x] `test_q_limit_retains_last_completed_move`では予備手A・完了手Bを別にし、`response.move == B`、`completed_depth == 2`、`used_fallback is False`、`search_completion is QUIESCENCE_LIMIT`をassertする。初回上限はA・深さNone・予備手True、抑制は応答手Noneを期待する。
- [x] 操作生成spyでq2=2・q4=4、最大通常深さ4、pruning=True、同じcontrol・開始側をassertする。旧方式では既存操作と旧応答が同じで、一回だけ探索することを検査する。
- [x] 最小実装後、`.venv/bin/python3 -m unittest discover -s tests -p 'test_game_search.py' -v`と関連する既存探索テストを実行する。捕獲小局面で実部品の詳細結果も確認し、mock接続だけで終えない。
- [x] 代表変異「2と4を反転」「上限をCOMPLETEへ変換」「初回上限を深さ1完了へ偽装」を隔離コピーで入れ、意図したassertion failureと復元後成功を確認する。
- [x] Refactor要否を記録し、独立レビューのCritical/Important/Minorと対応を学習記録へ残す。整形・lint・差分・関連テスト後、対象ファイルだけstageしてコミットする。


**実績（2026-11-07）** baselineは1,152 tests/95 modules・18.838秒で成功。Redは新policyが未定義である意図したAssertionError（読み込みエラーではない）。Task後の`test_game_search`は19/19成功。q2/q4の差別化・互換入口・上限詳細を実部品でも確認した。捕獲SFENでq2の合法手返却を実行。隔離コピーの上限入替・未完了をCOMPLETEへ変換・初回未完了深さの偽装の3変異は全て意図したassertion failure。Refactorは不要。ruff check・format・`git diff --check`成功。コードは`movegen.py`と`game_search.py`、テストは`test_game_search.py`。Task 1用コミットに含める文書は設計/計画承認・対話記録・現在地。

## Task 2：JSON Lines保存と来歴

**作成** `game_log.py`・`tests/test_game_log.py`。**消費** イベント辞書。**生産** 上記`GameLog`・`GameLogError`・`collect_provenance`。

- [x] TemporaryDirectoryと注入した偽stream/subprocessで、UTF-8一行一JSON・順序・flush・新規作成・既存内容保護・書込/flush/close故障のテストを順に作り、振る舞いのRedを確認する。
- [x] `test_existing_log_is_preserved`は先に`original\n`を書き、作成失敗後もバイト列が同じとassertする。`test_write_failure_keeps_cause`は保存故障のcauseが注入したOSErrorであることをassertする。
- [x] Gitなし・timeout・非Git環境を偽装し、既知のPython版と不明欄が返ること、未追跡一覧取得がないことをassertする。dirty時は追跡diffのハッシュだけで本文を保存しないことを検査する。
- [x] 最小実装し、`.venv/bin/python3 -m unittest discover -s tests -p 'test_game_log.py' -v`を実行する。既存ファイルを`w`で開く変異、書込例外を握り潰す変異を隔離検出する。
- [x] Refactor要否・独立レビュー・検証を記録し、整形・lint・差分確認後、対象を個別stageしてコミットする。


**実績（2026-11-07）** TDD Redを確認（未実装をAssertionErrorとして検出）。`test_game_log.py` 6件成功。隔離コピーで既存ファイルを切り詰める変異と書込例外を握り潰す変異を意図したassertion failureで検出。Gitなし・timeout、diffハッシュのみの来歴を偽プロセスで確認し、現環境での実呼出しはGit HEAD・Python 3.15.2・取得エラーなしを返した。依存import整理・format・Ruff check・差分検査成功。Refactorは不要。Task別レビューは行わず最終独立レビューを全Task後に実施する。

## Task 3：通常CLIの方式選択・時計・イベントを接続

**変更** `cli.py`・`__main__.py`、既存CLIテスト。**作成** `tests/test_cli_game_log.py`。**消費** Task 1の詳細結果・Task 2の保存操作。**生産** メニュー9/10、任意`--game-log`、一局のイベント列。

- [x] `__main__.main(argv: list[str] | None = None) -> int`でargparseを導入する。プロセス入口でargvを渡し、既存の直接呼出しテストは`main([])`へ明示する。CVC以外のログ指定・ファイル作成失敗は開始前に終了1、引数不正は2。ログなしの通常起動を保持する。
- [x] 先に9/10の方式選択・開始表示と旧番号・空入力保持のテストを作ってRedを確認し、最小接続する。USI一覧へ追加しないことを確認する。
- [x] 一手ごとの偽時計を使い、開始残り10ms・秒読み30msで経過39,999,999nsは非期限切れ、40,000,000nsと40,000,001nsは期限切れ、余裕は順に1/0/-1nsとassertする。先後を反転し、非手番の時計不変、期限切れの非着手を検査する。残り0の秒読み境界も検査する。
- [x] 完了・通常停止・上限・予備手・合法手なし・抑制のイベント値をTask 1の期待値表から独立にassertし、探索呼出し1回を確認する。既存CLIテストのpatch先を詳細入口へ追従させ、従来の禁止操作spyを削らない。
- [x] ログ専用SFEN化・writeを偽時計で識別し、計時前のturn_start、返却後の時計読取、計時後のturn_resultの順序をassertする。表示文字列を解析してイベントを作る実装にはしない。
- [x] CVCで到達可能な詰み・千日手・連続王手負け・未裁定・EOF/Ctrl-C・探索例外の終了イベントを既存の小局面/偽探索で確認する。winner=nullと引き分け・中断を区別する。人間対人間・人間対コンピュータのログ指定を拒否する。人間の投了はCVC限定ログでは到達不能なため終了イベントとしては未検証で、既存の非ログCLIテストが投了操作を補完する。
- [x] 開始書込失敗は探索0回、結果書込失敗はそれ以上進行しない、終局書込失敗は完了と報告しないことを検査する。探索故障＋終了保存故障でも元の探索例外を保持する。close故障も終了1として明示し、正常終了扱いにしない。
- [x] 関連モジュールを`.venv/bin/python3 -m unittest discover -s tests -p 'test_cli*.py' -v`で実行する。境界`>=`を`>`へ、時間切れ手を適用、上限理由の消去、結果記録のための再探索、書込失敗後の続行の代表変異を隔離検出する。
- [x] Refactor要否、独立レビューと対応、整形・lint・差分・関連検証を記録し、対象だけstageしてコミットする。

**実績（2026-11-07）** q2/q4を通常CLIの9・10番へ追加し、既存番号・空入力・USI公開一覧は維持した。`--game-log`はCVC限定、新規JSON Linesファイル、ログ故障時は非0終了とした。ログなしでは来歴取得・SFENログ準備・ファイル作成を行わない。時計境界は39,999,999nsで余裕+1、40,000,000nsで0、40,000,001nsで-1となり、期限到達候補は非着手。イベントは一回の詳細探索から生成し、終了・故障区分を保存する。

TDDではEOF/KeyboardInterruptをevent sinkが送出したときに終局記録を再試行する誤りをテストで再現し、sinkへの二度目の書込を止めるcause付きエラー処理を追加した。CLI関連109テストが5.488秒で成功（先行する焦点テスト26件は0.274秒）。5つの隔離変異（期限境界、期限切れ手の適用、静止探索上限状態の消去、ログのための再探索、書込失敗後の続行）は各対象テストで意図したassertion failure。Ruff import整理・format・check成功。

Refactorは不要と判断。独立レビューでImportant 1件（sinkのKeyboardInterrupt/EOFError後に終局イベントを再試行する）が見つかり、Redを確認して修正、再レビューでCritical/Importantの残件なし。Minor指摘なし。人間の投了はCVC限定のログ対象経路にないためログ記録は未検証。main統合・pushは未承認。Task 3変更は`aef7764f`としてコミット済み。

## Task 4：全体検証と予備観察・分析

**変更** ルートREADME、今回の学習記録、resume、現在地索引、実装計画。**成果物** 新しい専用出力ディレクトリの4ログ・標準出力・標準エラー・終了コードと照合/集計結果。既存比較runを再利用しない。

- [x] 実プロセスCVCで新規ログを読み戻し、開始→探索開始→一手結果→中断終局の接続を確認した。CLIは標準平手から始まりSFEN指定入口を持たないため、Random同士・0分/30秒で起動し、少なくとも一手結果flush後にCtrl-Cを送り、完了した着手と中断時の探索開始を含むJSONL終局行・終了コード0を確認した。メニュー・argv・保存故障の終了コードはCLI関連テストで補完する。この短い実プロセス確認は4局の代わりにはしない。
- [x] 強制終了で終端イベントがないJSONLと部分行の模擬入力を使い、分析時に完局へ数えないことを確認した。標準ライブラリだけの一時検査で、終端イベントなしの3有効行は完局0、さらに未完のJSON部分行を足した場合も有効行3・部分行あり・完局0となった。実ログ分析の前に確認済み。
- [x] `.venv/bin/ruff check .`、`.venv/bin/ruff format --check .`、`git diff --check`、`.venv/bin/python3 scripts/run_tests_parallel.py`を実行。全1,173テスト・97モジュールが19.222秒で成功し、USI既存一覧・応答、診断入口を含む全体を確認した。初回全体実行では比較系15モジュールが失敗したため、原因修正後に全体を再実行した。詳細はTask 4実績に記録する。
- [x] 全体独立コードレビューへ計画・差分範囲・契約・代表ケース・検出対象・既存テストによる補完・未検証範囲を渡した。独立レビュアーの結論はCritical 0 / Important 0 / Minor 0、計画との主な契約は一致、変更不要。READMEにはTask 3で使い方・制約を反映済み。最終レビュー結果とTask 4実績を学習記録へ追加し、文書のみをコミットする。
- [x] 4局開始前に実装HEAD・追跡差分・環境・予算設定を照合し、新規出力先を確定して報告した。HEADは文書記録を含む`c66fa71d90af3157fee08ad3cc0bc8315c9804c3`、追跡差分なし。Python 3.15.2、Ruff 0.16.10、hooksPath `.githooks`。設定は20手配分・最大倍率2・秒読み目標3/4・応答余裕2,000ms。出力先`data/comparison/runs/quiescence-game-evaluation-pilot-2026-11-07/`は未存在を確認して作成し、保全対象の既存未追跡物は変更していない。4ログの来歴HEADは同一で追跡dirty=false。
- [x] 入力列`3→5→9→10→30`、`3→9→5→10→30`、`3→5→10→10→30`、`3→10→5→10→30`を各局別の新規ログ先で通常CLIへ順番に渡した。各局のJSONL・stdout・stderr・exit codeを分けて保存。全4局を一局ずつ完了させ、成功局への置換・再開はしていない。
- [x] 実行中、直近手数・先後の残り時計・終端状態を確認してJSTで進捗を報告した。時間切れ・故障・中断は発生せず、後続局を停止する条件はなかった。途中勝敗から強さは判断していない。
- [x] 各プロセスの終了コード・終端行・初期条件・先後方式を照合した。全手を既存`GameRecord`の合法手適用で再生し、手番・手数・時計差引き・予算・期限余裕・最終SFEN・終局を検算した。4局ともexit 0、stderr空、終局行と合法再生が整合した。stdoutの勝者はログと一致したが、4局目の表示は「後手が投了しました」、ログ理由は`checkmate`（合法手なし）で、終局表現のみ異なる。現行表示と構造化理由の差として記録し、予備計測後のコード・テストは変更していない。
- [x] 部分行と終端行なしを先に検算した標準ライブラリの一時処理で、方式別の候補数・期限内率・時間切れ・中央値/最大時間・最小余裕・深さ/停止理由分布・予備手・残り0開始を集計した。集計は[`analysis-summary.json`](../../data/comparison/runs/quiescence-game-evaluation-pilot-2026-11-07/analysis-summary.json)に保存。分析専用の恒久CLIや汎用基盤は追加していない。
- [x] 4局の勝敗・終局理由・秒読み観察の有無を学習記録へ残した。結果は3引き分け、q4先手の1勝、時間切れ0。残り時計0で開始した手はなく、秒読みだけで始まる手は未観察。4局から棋力改善・同等性を結論しない。
- [x] 本人は2026-11-08、本比較を通常CLIのCVC、ShogiHomeを接続・操作確認に使う役割分担を了承した。
- [x] 本人と本比較の方式（baseline対q2、baseline対q4）、各組20局、先後各10局、勝ち1/引き分け0.5/負け0の探索的集計、10分＋30秒、平手初期局面、10 seedの8手共通序盤を相談した。q2/q4のUSI接続を追加し、ShogiHomeで各1局、AIが人間先手、終局まで、USIログ採取を行う条件も合意した。
- [x] 第2段階の[設計](2026-11-08-quiescence-main-comparison-design.md)と[実装計画](2026-11-08-quiescence-main-comparison-implementation-plan.md)を本人に提示し、2026-11-08に明示承認を得た。承認後にコード・テスト変更を開始した。長時間比較・ShogiHome操作は別承認待ち。
- [x] 文書リンク・差分・記録を確認し、結果をREADME・学習記録・resume・索引・本計画へ反映して`627ca0de`としてコミットした。
- **main統合状態**：今回計画の承認にmain統合・pushは含まれないため、作業ブランチのまま保持する。統合と統合先検証は別途明示承認後に行う。4局予備観察は完了したが、本比較条件は未決定であり、大テーマ全体は完了扱いにしない。

### Task 4の途中経過：全体回帰の発見と修正（2026-11-07）

- CVCのログ確認は通常CLI実プロセスからJSON Linesを読み戻し、game_start・turn_start・turn_result・game_endを検査した。平手初期局面のためRandom同士でも中断まで複数手が高速に進んだ。最終確認は完成着手1手と中断時に未完了のturn_start 1件を含み、終局reason=keyboard_interrupt、status=interrupted、終了コード0だった。CLIに小局面を指定する入口はないため、計画作成時の「短い小局面」という具体条件から通常の平手初期局面へ変更した。既存の偽探索テストは小局面・時間境界・終局を個別に検査する。
- **不完全ログ検査**：終端イベントなしの合成JSONLと、同じログ末尾に改行なしのJSON断片を追加した入力を標準ライブラリの一時検査へ通した。前者は有効3行・完局0、後者は有効3行・部分行あり・完局0。実ログの一時分析でも、改行で終わる有効な`game_end`の`status=completed`だけを完局とする。
- **全Task独立レビュー**：別レビュアーがbase `5b770af227ba6a127cd9d59e533d30522fd1b4f3`からHEAD `8be5f60cec8f000acd3d66ef0510b5712d4bfd93`までのソース・テスト差分を読み取り専用で確認した。q2/q4通常CLI接続・USI非公開、イベント/時計/例外経路、比較summary互換を含む計画上の契約を確認し、Critical 0 / Important 0 / Minor 0。修正提案なし。
- 初回全体テストは1,173件/97モジュール中、比較系15モジュールで失敗。直列再実行でも15/15失敗し、並列干渉ではないことを確認。共通例外は`MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2`の`KeyError`。Task 1が通常CLI専用q2/q4を共通enumへ追加した一方、`comparison.summarize`と`comparison_result_io._summary_policy_order`が全enumを列挙し、比較CLIでは許可されないq2/q4を除外していなかった。後続の方式名変換・保存が失敗し、summary欠落や読み込み例外へ連鎖していた。
- 2箇所の比較summary列挙からq2/q4を除外し、比較CLIの明示許可リストや通常CLI接続は変えなかった。既存の集計契約テストでRedを確認。失敗した比較系15モジュールを直列で137テスト再実行し全成功。その後全体1,173テスト/97モジュールが19.222秒で成功。Ruff check・format check・`git diff --check`も成功。
- **独立レビュー**：変更2ファイルを独立レビューし、Critical 0 / Important 0 / Minor 0。summary順序をより明示的に検査する任意提案は、既存の`test_unselected_v_policies_keep_legacy_summary_timing_order`・`test_unselected_undefended_policies_do_not_change_legacy_summary_order`が方式順tupleを直接assertしているため追加変更をしない判断。この時点ではTask 4の4局・最終全体レビューは未完了だった。後続実績を次節に記録する。

### Task 4完了実績：通常CLIの4局予備観察（2026-11-07）

- 4局は平手・各側10分＋秒読み30秒、設定`allocation_turns=20`・`maximum_multiplier=2`・`byoyomi_target_ratio=3/4`・`response_margin_ms=2000`で逐次実施。各ログのHEADは`c66fa71d90af3157fee08ad3cc0bc8315c9804c3`、追跡dirty=false。各局の秒数は開始イベント時刻から終了コード記録ファイルのmtimeまでの概算。
- `01-baseline-sente-q2-gote`は29手・千日手引き分け・約533.5秒、`02-q2-sente-baseline-gote`は76手・千日手引き分け・約596.3秒、`03-baseline-sente-q4-gote`は29手・千日手引き分け・約470.1秒、`04-q4-sente-baseline-gote`は95手・詰み・先手勝ち・約750.8秒。合計約2,350.6秒（39分10.6秒）。各局exit 0・stderr空。q2は先後とも引き分け、q4は後手引き分け・先手勝ちだが、4局は棋力差の判定に使わない。
- 方式別の合法候補はbaseline 115/115、q2 52/52、q4 62/62が期限内。期限切れ探索は0、開始時残り0の手も0。候補探索時間の中央値はbaseline 11,580.8ms、q2 325.9ms、q4 706.5ms。最大はそれぞれ55,594.1ms、9,050.2ms、54,416.1ms。最小期限余裕はbaseline 38.476秒、q2 532.654秒、q4 470.775秒。これらは4局で実際に現れた局面・機械だけの実測で、任意局面の上限保証ではない。持ち時間0から秒読みだけで開始する手は観察していない。
- baselineの完了深さは深さ1=14、2=48、3=39、4=14、詰み判定の深さなし=1。通常停止101、探索完了14、合法手なし1。q2は静止探索上限52/52、合法予備手28、通常完了反復からの着手24。完了深さなし28、深さ1=10、2=1、3=13。q4は静止探索上限60/62・通常停止2、合法予備手12、通常完了反復からの着手50。完了深さなし12、深さ1=38、2=6、3=6。静止探索上限と予備手を通常深さ完了として数えていない。
- stdoutの勝者は全局ログと一致した。4局目だけ、stdoutの終局文は「後手が投了しました」だがログは`reason=checkmate`（合法手なし）。勝者は先手で一致し、構造化理由の方が対局判定箇所を表す。表示上の呼称とログ理由の差を記録し、今回の計測コードを後から変えない。修正の要否は後続で相談する。
- 合成不完全ログ検査、4局のJSONL全行・合法再生・時計/予算・先後・初期SFEN・最終SFEN・stdout・process照合に成功。詳細なSHA-256と集計値は専用`analysis-summary.json`を参照。

## 検証の範囲と承認後の追跡

新テストは接続・観測・期限境界・保存故障に集中し、既存静止探索アルゴリズムの全テストを複製しない。単独では将棋規則全般や協調停止のあらゆるOS遅延を保証せず、既存合法手・探索・USIテストが補完する。実測4局は実行環境・平手・指定時計の観察で、任意局面の期限保証・統計的棋力差・ShogiHomeの体験を証明しない。

本書を作成後、仕様の各節とTask 1〜4、型・フィールド・消費/生産関係、5件のレビューフォーカスを自己点検する。実装APIがこの計画の契約を満たせないと判明した場合は先に変更内容と理由を提示し、範囲や契約の変更は本人承認後に進める。各Taskの実績・Refactor判断・レビュー結論は学習記録へ残し、本書のチェックを実施後だけ更新する。

## 計画作成時の自己点検（実装の検証とは別）

仕様の探索境界はTask 1、保存・来歴はTask 2、選択・時計・イベント・故障はTask 3、回帰・4局・照合と分析はTask 4へ対応させた。既存policy.valueが整数であるため、ログの方式識別をpolicy.nameへ修正した。後続で使うデータ・操作名と引数を前節へ定義し、5件のレビューフォーカスをTask固有の検査へ割り当てた。unittestのdiscoverコマンドは既存tests構成と照合したが、未実装モジュールを含むコマンドや対局コマンドを実行済みとは扱わない。
