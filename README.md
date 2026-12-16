# kaname-shogi

## プロジェクト概要

将棋のルールを学びながら、小さな段階で育てる自作の将棋プログラムです。強さや完成速度よりも、各処理が必要な理由を説明できることを優先します。息子と将棋を通じて成長を共有することも目的です。

## まず試す

Python 3.14以上が必要です。対局にはPython標準ライブラリだけを使うため、追加パッケージの導入は不要です。リポジトリを取得して、ルートディレクトリから起動します。

```sh
git clone https://github.com/oki2a24/kaname-shogi.git
cd kaname-shogi
python3 --version  # 3.14以上であることを確認
```

確認した版が3.14未満なら、Python 3.14以上を用意し、`python3` がその版を指すようにしてください。3.14以上なら、次のコマンドで起動します。

```sh
python3 -m kaname_shogi
```

## できること

### CLIでの対局

平手の初期配置から、次の形式で対局できます。

1. 人間対人間
2. 人間対コンピュータ（先手が人間、後手がコンピュータ）
3. コンピュータ対コンピュータ

盤上移動、成り・不成、駒取り、持ち駒、駒打ち、二歩、行き所のない駒、王手、自玉を王手にさらす手の禁止、詰み、打ち歩詰め、投了を扱います。持ち駒は盤の上と下に分けて表示します。人間の手番では局面と指し手履歴をJSON形式で保存し、後から読み込んで再開できます。

コンピュータが参加する対局では、次の一手選択方針を選べます。人間対コンピュータでは後手の方針を一度選びます。コンピュータ対コンピュータでは同じ候補を先手、後手の順に選び、開始前に両側の選択名を表示します。各選択の空入力はランダムです。

- **1: ランダム**：合法手から選びます。既定の方針です。
- **2: 一手駒得**：一手指した後の盤上と持ち駒の参考点数差を比べます。
- **3: 二手先読み（駒得）**：自分の一手と相手の応手を読み、相手から見て最も有利な応手を考慮します。
- **4: 全幅読み（最大4手）**：深さ1から4へ反復深化し、枝を省略せず探索します。
- **5: αβ枝刈り（最大4手）**：深さ1から4へ反復深化し、αβ枝刈りで探索を省略します。
- **6: 一手評価：駒得＋狙われ駒の枚数（10M+U枚数）**：Uは、相手に狙われ味方の支えがない盤上の非玉駒を一枚ずつ数えた差です。
- **7: 一手評価：駒得＋U枚数＋支えあり駒への低価値駒の利き（10M+U枚数+V）**：Uは枚数差、Vは支えられた駒へ価値の低い相手駒が利いている枚数差です。Vの比較は事前固定した6局面・一手選択・指定条件の範囲で改善を支持しましたが、一般局面の棋力向上を示すものではありません。
- **8: 一手評価：駒得＋U価値合計＋支えあり駒への低価値駒の利き（10M+U価値合計+V）**：U価値合計は狙われて支えのない駒の参考価値を合計した差です。U枚数は重ねて加えません。
- **9: αβ枝刈り＋静止探索（q2）**：通常深さ最大4手の反復深化を行い、各末端で最大2手の静止探索を加えます。
- **10: αβ枝刈り＋静止探索（q4）**：通常深さ最大4手の反復深化を行い、各末端で最大4手の静止探索を加えます。
- **11: αβ最大4手＋Lv1手作り評価**：深さ1から4へ反復深化するαβ探索の末端評価に、駒位置テーブル・持ち駒・玉安全度・大駒の利き等からなる手作り評価を使います。数値の出所は別プロジェクト [shogi-ai-muse](https://github.com/oki2a24/shogi-ai-muse)（Rust製将棋エンジンと強さ実験の別リポジトリ）の最弱レベル「Lv1」で、人が調整した手調整値です。
- **12・13・14: αβ最大1手／最大2手／最大3手＋Lv1手作り評価（強さ調整）**：11と同じLv1手作り評価のまま、探索深さの上限だけを1・2・3手に下げた強さ調整の段階です。深さが浅いほど読みが短く、相手として弱くなります。段階は追加方式で、旧段階は消しません。

起動後に対局形式を1〜3から選び、コンピュータが参加する場合は必要な側の方針に続いて持ち時間（分）と秒読み（秒）を設定します。空入力は10分・30秒で、持ち時間と秒読みを両方0にはできません。人間対人間にはコンピュータ方針・時計・時間予算設定を求めません。方針と時計条件は一局中固定です。二手先読み・四手探索・q2・q4は各コンピュータ手で深さ1から探索をやり直し、候補7は一手後の `10M+U枚数+V`、候補8は一手後の `10M+U価値合計+V` 評価を使います。平手・10分＋30秒の4局予備観察では、q2は52/52、q4は62/62の候補が時計期限内に返り、時間切れはありませんでした。ただし秒読みのみで始まる手はなく、他局面・環境での時間保証にはなりません。4局の3引き分け・q4先手1勝から棋力効果は判断できません。

コンピュータ同士の対局（CVC）は、起動時に `--game-log <新規ファイル>` を指定すると一局の分析ログをUTF-8 JSON Lines形式で保存できます。同じ対局条件で序盤を再現するには `--opening-seed <整数>` を併用します。seedを指定したCVCでは、平手から先後両側が最初の8手をRANDOMで指し、その後は選択した方式へ戻ります。seedはログ必須で、ログの`game_start`にseedと序盤長を記録します。CVC以外またはログなしのseed指定は、対局開始前に拒否します。例：

```sh
mkdir -p results
python3 -m kaname_shogi --game-log results/game-01.jsonl
python3 -m kaname_shogi --game-log results/seeded-game.jsonl --opening-seed 2026110801
```

指定先は既存ファイルにできません。このログは探索の完了深さ・停止状態・時計・実着手・終局を記録し、人間が参加する対局では使えません。詳しい設計と確認状況は[学習記録](docs/learning/quiescence-search-game-evaluation.md)を参照してください。

コンピュータ側だけが時計を持ち、人間の入力・保存・表示にかかった時間は差し引きません。探索が返った時に時計の時間切れを判定し、持ち時間と秒読みを使い切っていれば返された手を適用しません。通常停止の手は時計内なら使います。時間内の探索結果では探索状態、消費時間、残り時間を表示します。時間切れ時は時間切れと時計、探索抑制時は抑制メッセージを表示します。停止は探索の確認点で処理するため、期限ちょうどの応答や一定時間内の完了、深さ4完了は保証しません。

時計のある棋譜は、既存の棋譜v1を内包するCLIセッションJSONへ局面履歴と先後の残り時間をまとめて保存します。既存v1棋譜も読み込めます。コンピュータ対局で時計情報のないv1を読むと、そのCLI起動時に選んだ初期条件から時計を開始します。時計のない人間同士の対局は従来のv1形式で保存します。盤は先手視点で、左から9〜1筋、上から一〜九段です。`+` は先手、`-` は後手、`・` は空マスを表します。日本語を表示できる等幅フォントの端末を想定しています。

通常CLIは、対局開始局面と成功した実着手の履歴から千日手を判定します。通常の同一局面4回目は案内を表示して指し継ぎ、打開後に同じ局面が再出現すると千日手として一局を終了します。連続王手の千日手では王手を続けた側の負けを表示します。棋譜読込時は保存済みの全手から判定状態を再構成し、千日手成立後の手が続く棋譜は拒否します。公式対局の自動指し直し、早期合意の入力、比較CLI・USI・探索中の千日手判定は扱いません。

### USIエンジン

USI対応アプリから起動する専用エンジン入口があります。標準入出力から直接起動する場合は、リポジトリ直下で次を実行します。

```sh
python3 -m kaname_shogi.usi_engine
```

ShogiHomeで使う場合は、[開発環境をセットアップ](#別pcでの開発環境セットアップ)してから、リポジトリ直下の `kaname-shogi-usi` を実行ファイルとして登録します。[接続手順書](docs/shogihome-connection-guide.md)に手順と確認条件があります。

- `position startpos moves <1手以上>` と `position sfen <SFEN>`（指し手履歴の追加も可）から局面を再現します。`position startpos` 単独には対応していません。
- `Difficulty` 設定で `Random`・`Material`・`TwoPlyMaterial`・`FullWidth4`・`AlphaBeta4`・`AlphaBeta4Q2`・`AlphaBeta4Q4`・`AlphaBeta4Lv1`（αβ最大4手＋Lv1手作り評価）・`AlphaBeta4Lv1Ordered`（深さ4・Lv1手作り評価のまま駒取り・成り優先の手の並び替えを加えた方式）・`AlphaBeta1Lv1`・`AlphaBeta2Lv1`・`AlphaBeta3Lv1`（強さ調整として深さ上限を1・2・3手に下げたLv1手作り評価）・`MaterialUndefendedPieceCount`（10M+U枚数）・`MaterialUndefendedPieceCountPlusV`（10M+U枚数+V）・`MaterialUndefendedPieceValuePlusV`（10M+U価値合計+V）を選べます。q2/q4は通常探索を最大4手まで行い、各末端へ最大2手/4手の静止探索を加えます。過去の設定との互換のため `MaterialUndefendedPiece` と `MaterialSupportedPieceThreat` も受信時の別名として受け付けます。未設定時は従来どおり `Random` です。方式は最初の `go` で局内固定し、`usinewgame` 後の局から新しい設定を使います。
- 新二方式は各 `go` で深さ1から最大4まで反復深化します。USIでは既存の時計予算・停止制御を利用しますが、上限時間内の応答や深さ4完了は保証しません。
- SFENは構文と内部モデルで表現できることを検査しますが、駒総数や実戦で到達可能な局面かどうかは検査しません。

### 開発用の探索比較

一つのSFEN局面を、二・三・四手の全幅読みとαβ枝刈り付き探索で比較できます。リポジトリ直下で実行します。

```sh
python3 -m kaname_shogi.search.compare --sfen "8k/9/9/9/9/9/9/9/K8 b - 1"
```

評価は開始側から見た駒得差と詰み優先です。各方式の評価値・選択手（USIと日本語）・訪問回数、および評価一致と最善候補への所属を表示します。同点なら既存の合法手生成順で最初の最善手を選びます。訪問回数は探索本体へ入った回数で、合法手生成・詰み判定内部の確認局面は含みません。

この玉だけの例の二手探索は、両方の評価が0、訪問は全幅13回・αβ9回です。このコマンドは対局中の手選択ではなく、同一局面の独立した探索結果を比べる開発用です。対局では別途、最大4手の全幅読み・αβ枝刈りを選べます。比較コマンド自体は反復深化・時計制御・定跡を使いません。駒や合法手の多い局面では四手でも長時間かかるため、小さい局面から使ってください。SFENは履歴を持たず、千日手等の履歴判定は行いません。

### 開発用の比較対局

登録済みの一手選択方式を、合法な準備手順で指定した開始局面から対局させる専用CLIです。リポジトリ直下で、例の動作確認用局面セットを使う場合は次のように実行します。

```sh
python3 -m kaname_shogi.compare_games \
  --baseline material --candidate random \
  --positions data/comparison/start-positions-v1.json \
  --pairs-per-position 1 --seed 17 --max-plies 80 \
  --output-dir results/comparison-example
```

`--baseline` と `--candidate` は異なる方式から選び、全条件と局面セットを検証してから対局を始めます。一組は同じ盤面・駒の所属で二局を行い、二局目は方式の先後だけを交換します。指定局面ごとに `--pairs-per-position` 組を実行し、`--seed` から方式別の乱数種を再現可能に割り当てます。`--max-plies` は比較開始後の必須手数上限です。探索深さは各方式の既存設定のまま固定し、このCLIでは時計制御をしません。

Vの比較では `--baseline material-piece-threat-v0 --candidate material-piece-threat-v1` を指定します。V0は `10M+U+0V`、V1は `10M+U+1V` で、同じ評価器・一手選択器を使います。V0は比較CLI専用です。通常CLI・USIではV1だけを選べます。比較結果は固定した6局面・一手選択・指定条件の範囲に限られ、一般局面の棋力向上を保証しません。

指定局面は `data/comparison/start-positions-v1.json` と同じ形式のUTF-8 JSONで、平手初期局面から合法手順を再生して作ります。出力先は新しいパスを指定してください。`conditions.json`、局ごとの `game-NNNNNN.json`、実行のたびに更新する `summary.json` を保存します。通常千日手は勝者なしの別件数として一局で終了し、指し直し・自動再戦をしません。4回目の通常出現では続行し、5回目は直近4出現を判定します。片側の連続王手負けは相手側の方式の勝ち、双方連続王手は勝者なしの未裁定として別件数にします。手数上限は未決着として記録します。

このコマンドは条件に沿った動作確認と記述的な集計を行うもので、棋力の統計判定や方式の自動採用はしません。千日手出現回数は一局内の判定であり、独立した複数対局の証拠とは数えません。入力不正は終了コード2、対局・保存の故障は1、Ctrl-Cは130です。具体的なJSON契約と検証範囲は[承認済みP2実装計画と実績](docs/plans/2026-10-22-comparison-cli-implementation-plan.md)を参照してください。

### 飛車可動性を比較する開発用実験

C1では、現行の一手駒得 `material` と飛車可動性を含む `material-rook-mobility` を比較できます。通常対局CLI・USIでは選べません。予備比較と確認比較は別の乱数種一覧を使います。

```sh
mkdir -p results
python3 -m kaname_shogi.prepare_comparison_seeds \
  --positions data/comparison/c1-rook-mobility-positions-v1.json \
  --pairs-per-position 1 --purpose pilot \
  --output results/c1-pilot-seeds.json

python3 -m kaname_shogi.compare_games \
  --baseline material --candidate material-rook-mobility \
  --positions data/comparison/c1-rook-mobility-positions-v1.json \
  --pairs-per-position 1 --seed-list results/c1-pilot-seeds.json \
  --max-plies 256 --workers 4 --output-dir results/c1-pilot

python3 -m kaname_shogi.analyze_comparison \
  --input-dir results/c1-pilot --output results/c1-pilot-analysis.json
```

準備CLIは各局面・各組・各方式の乱数種を事前保存し、同じ一覧を比較CLIへ渡します。比較CLIは `--seed` または `--seed-list` の一方を必須とし、二局一組の先後を交換します。結果には局ごとの棋譜、条件、進行summaryが保存されます。分析CLIは完了した全局を照合・再集計して候補方式視点の得点区間を出します。`pilot` は時間・未決着率などを見る目的で、改善/悪化判定は行いません。`confirmation` の95%区間も、各実験で事前固定した局面群を等重みに扱う一つの総合比較に限り、局面別成績は記述集計です。上限未決着と双方未裁定は得点 `[0,1]` として幅へ残します。

`--workers` は省略時1で、1〜4を指定できます。2〜4ではspawn方式のプロセス並列で局を実行し、条件・局JSON・summaryの書込みは親CLIに集約します。通常実行は逐次時にconditions v1/v2・summary v1、複数worker時にconditions v3・summary v2で保存します。再開後はsummary v3となり、分析CLIは対応する組合せを受け付けます。並列化はCPU負荷や局ごとの長さに左右され、4倍速を保証しません。Ctrl-Cでは親が新規投入を止め、workerは初期化後にSIGINTを無視して実行中局を完了し、親が回収するため、中断応答が遅れる場合があります。worker初期化前の短い起動中における実端末SIGINTは未検証です。局の故障では新規投入を止めて他workerを回収します。強制終了後の棋譜途中復旧はありません。

長時間比較は同じコマンドへ `--resume` を足すと、保存済みの出力先から再開できます。方式・局面内容・seed一覧・組数・手数上限・worker数・実行環境・Pythonソース指紋を照合し、不一致なら結果を変更せず停止します。合法性を再検証した完了局は保持し、未着手局と中断・故障局だけを同じseedで開始局面から実行します。Ctrl-Cは新しい局を止めて実行中の局を完了するまで待ちます。強制終了で結果が保存されなかった局は次回に最初からやり直します。再開したsummary v3は `elapsed_lower_bound` を記録します。強制終了前の最後の保存以降の時間は復元できないため、表示時間は下限です。`.comparison.lock` が残った場合は、PIDが動作中でないことを確認してから削除してください。

分析CLIも検証済み局を出力JSONの隣にある `<出力名>.checkpoint/` へ保存します。Ctrl-Cで終了コード130になったら、同じ入力と出力を指定し、`--resume` を付けて再実行してください。保存済み局は元JSONのSHA-256を照合して棋譜の合法再生を省き、残りの局を検証します。入力・summary・Pythonソースfingerprintが違う場合、またはcheckpointが壊れている場合は、checkpointを残して終了コード2で停止します。再開するか、進捗を捨てて初回からやり直すかを確認してから、不要と判断したcheckpointだけを手動で削除してください。

```sh
python3 -m kaname_shogi.analyze_comparison \
  --input-dir results/c1-pilot \
  --output results/c1-pilot-analysis.json

# Ctrl-C後は同じパスへ --resume を追加する
python3 -m kaname_shogi.analyze_comparison \
  --input-dir results/c1-pilot \
  --output results/c1-pilot-analysis.json \
  --resume
```

分析結果の新規保存が成功するとcheckpointを削除します。保存中に中断した場合は完成JSONを作らず、保存済み局から最終保存を再試行します。最終JSONが既に存在する場合は上書きしないため、削除に失敗したcheckpointが残っていても同じ出力先へ再実行しないでください。JSON保存直後にCtrl-Cが入った場合は保存内容が今回の分析結果と一致するかを確かめ、一致すればcheckpoint削除へ進んで終了コード0を返します。保存後のcleanup中にCtrl-Cが入った場合も終了コード0を返し、残ったcheckpointの確認を案内します。lock解除中に中断された場合は終了コードを変えず、lockが残っているときはPID確認後に手動で解除してください。強制終了後に `<出力名>.lock` が残った場合も、ファイル内のPIDが動作中でないことを確認してから解除します。C1（飛車可動性）の当時の比較は本人が端末から実行しました。現在テーマの実行担当と進捗確認は、その承認済み設計に従います。

分析CLIが受け付けるのは `--seed-list` で乱数種一覧を保存した実験です。従来の `--seed` による逐次・並列実行は対局できますが、現在の分析CLIには接続していません。

結果のJSON契約、終了コード、統計上の仮定と未検証事項は[比較と探索の知識メモ](docs/knowledge/search-comparison.md#対局方式の比較とc1分析)を参照してください。

### 玉周辺安全度を比較する

比較CLIでは基準方式に `material-king-safety-material-only`、候補方式に `material-king-safety` を指定できます。両方とも同じ一手選択と詰み優先を使い、駒得重み10に対して安全度重みは基準0・候補1です。基準も安全度の計算と両玉の検査を行います。既存の `material` とは選択経路が異なります。

比較準備用の局面候補は `data/comparison/c2-king-safety-positions-v1.json` です。平手、角道による玉周辺への利き、角交換後、歩打ち後の4局面を含みます。2026-10-28の確認比較では、4局面各509組、各局256手上限、worker 4を使用しました。95%得点区間は `[0.227, 0.305]` で、登録4局面の条件では候補方式の悪化を支持しました。この結果は他局面や通常対局全体の棋力を示しません。条件・分析・限界は[C2学習記録](docs/learning/c2-king-safety-evaluation.md)を参照してください。新しい比較ではC2専用の種一覧・出力先を使い、分析には `--seed-list` を指定します。C1の組数・手数上限・worker数を自動で流用しません。通常CLI・USIにはこの方式を追加していません。

### 駒の連携評価を比較する開発用実験

比較CLIでは、同じ一手選択器・一手詰み優先を使う `material-undefended-piece-material-only`（`material=10, undefended=0`）と `material-undefended-piece`（`material=10, undefended=1`）を比較できます。差はUの重みだけです。通常CLIとUSIにも10M+Uを選択肢として追加していますが、通常CLIの既存Material方式とは一手詰み優先の経路も異なるため、その対局だけでUの効果を分離できません。候補の強さや一般的な棋力向上を保証するものではありません。

承認済み局面セットは `data/comparison/undefended-piece-positions-v1.json` です。pilotは5局面各10組、1局1024手上限、`--workers 4` で実行します。pilot成績は強さ判定へ使わず、confirmationとも合算しません。

```sh
python3 -m kaname_shogi.prepare_comparison_seeds \
  --positions data/comparison/undefended-piece-positions-v1.json \
  --pairs-per-position 10 --purpose pilot \
  --output data/comparison/runs/undefended-piece-evaluation-pilot-2026-10-30-seeds.json

python3 -m kaname_shogi.compare_games \
  --baseline material-undefended-piece-material-only \
  --candidate material-undefended-piece \
  --positions data/comparison/undefended-piece-positions-v1.json \
  --pairs-per-position 10 \
  --seed-list data/comparison/runs/undefended-piece-evaluation-pilot-2026-10-30-seeds.json \
  --max-plies 1024 --workers 4 \
  --output-dir data/comparison/runs/undefended-piece-evaluation-pilot-2026-10-30

python3 -m kaname_shogi.analyze_comparison \
  --input-dir data/comparison/runs/undefended-piece-evaluation-pilot-2026-10-30 \
  --output data/comparison/runs/undefended-piece-evaluation-pilot-2026-10-30-analysis.json
```

独立confirmationは別の `purpose=confirmation` 種一覧を作り、5局面各407組・計2035組で実施します。予定出力先がすべて未使用であることを確認してから実行してください。承認済み条件、確認方法、未実施の比較は[設計](docs/plans/2026-10-30-undefended-piece-comparison-design.md)と[学習記録](docs/learning/undefended-piece-coordination-evaluation.md)を参照してください。

### 支えのない被攻撃駒の価値合計を比較する

比較CLIでは、従来の `material-piece-threat-v1`（`10 × M（駒得）+ U（支えのない被攻撃駒の枚数差）+ V（支えあり低価値駒脅威の枚数差）`）と `material-piece-threat-value-v1`（`10 × M（駒得）+ 1 × 支えのない被攻撃駒の価値合計差 + V（支えあり低価値駒脅威の枚数差）`）を比較できます。後者の比較用policy IDは比較CLI専用ですが、同じ固定評価は通常CLI候補8とUSI `MaterialUndefendedPieceValuePlusV` から選べます。新方式の旧U枚数は加算せず、価値合計差へ置き換えます。ShogiHomeのDifficultyでは比較用IDそのものを選ばず、明示名のUSI optionを指定します。

局面セットは新規の `data/comparison/undefended-piece-value-positions-v1.json` で、対象なし、低・高価値、同数異価値、枚数と価値の順位逆転、両側複数、U/V混在の7局面です。無対象対照は先後の端香を一手ずつ進めた局面です。標準初期局面は過去のU・C2開始局面にも含まれていたため使わず、回帰テストで追跡済みU/V/C2開始局面とのSFEN非重複を確認します。V-onlyの作用は既存の固定評価テストで確認し、比較局面には足しません。対局は各組で方式の先後を交換します。勝ち1・引き分け0.5・負け0の二局平均は既存CLIの集計契約で、二局を一つの独立観測として扱います。このテーマでは組得点を主判定にし、手の選択や危険駒の捕獲は固定局面の作用確認に限り、対局中の捕獲状況を追加集計しません。

実施計画はpilotが各局面2組、confirmationが各局面291組（計2037組・4074局）、各局512手上限、いずれも `--workers 4` です。二段階は目的別の別seed一覧で実施し、pilotをconfirmationと合算しません。統計・独立期待値・結果の限界は[承認済み設計](docs/plans/2026-11-02-undefended-piece-value-comparison-design.md)、[実施計画](docs/plans/2026-11-02-undefended-piece-value-comparison-implementation-plan.md)、[学習記録](docs/learning/undefended-piece-value.md)を参照してください。

confirmationは完了済みです。analysis CLIの候補側組得点平均区間は `[0.6823, 0.7036]`、95% paired Hoeffding区間は `[0.6522, 0.7337]` で、登録した7局面の比較判定は `improved` でした。この値は当該局面群・一手選択・512手上限・実行環境に限られ、一般局面の棋力向上を意味しません。[保存分析結果](data/comparison/runs/undefended-piece-value-comparison-confirmation-2026-11-02-analysis.json)

反復深化の比較は、次の専用コマンドで実行します。

```sh
.venv/bin/python -m kaname_shogi.search.compare_iterative --sfen "8k/9/9/9/9/9/9/9/K8 b - 1"
```

深さ1〜4の各完了結果を全幅探索と比較し、単独αβの訪問回数・反復の今回分・完了した深さまでの累計を表示します。前回の最善手は同じ開始局面で次の深さを調べる順序にだけ使います。玉だけの例では今回分が4・9・29・64、累計は4・13・42・106です。累計には確認用探索と中断した反復の訪問を含めません。開始局面に合法手がなければ深さ1で終了し、確認用探索で中断した場合は反復完了と比較未完了を分けて表示します。時間制御・通常対局への接続・深さ指定オプションはありません。詳細は[探索比較メモ](docs/knowledge/search-comparison.md)を参照してください。

### 時間制御付き反復探索を一回試す

制御付き反復探索の動きを見る専用開発用コマンドです。SFEN、最大深さ、目標期間、上限期間を明示し、一回の探索結果として終了状態・選択手とその由来・最後に完了した反復の記録を表示します。

```sh
.venv/bin/python -m kaname_shogi.search.run_controlled_iterative \
  --sfen "8k/9/9/9/9/9/9/9/K8 b - 1" \
  --max-depth 4 --target-ms 50 --maximum-ms 100
```

`--max-depth`は1以上、期間は整数msで `0 ≤ target-ms ≤ maximum-ms` を指定します。期間は予算として探索へ直接渡します。上限期間は実応答時間や期限内の完了を保証する値ではありません。このコマンド自体は通常対局を開始しません。q2・q4は通常CLIの一手選択肢とUSI Difficultyの `AlphaBeta4Q2`・`AlphaBeta4Q4` として使えます。USIエンジンのテストでは応答を確認していますが、ShogiHome実機での接続・操作は未確認です。USIと通常CLIは既存の時計予算・停止制御を共用します。終了状態と結果の意味は[探索停止メモ](docs/knowledge/search-stop.md)を参照してください。

### 一局面で静止探索を診断する

駒だけの小局面などで、通常深さを4に固定して基準・追加2手・追加4手の探索を一度実行します。時間は時計設定ファイルから予算化し、終了状態・選択手と由来・完了した通常深さ・各反復と全体の調査回数を表示します。

```sh
.venv/bin/python -m kaname_shogi.search.diagnose_quiescence \
  --sfen "8k/9/9/9/9/9/9/9/K8 b - 1" \
  --variant q4 --remaining-ms 600000 --byoyomi-ms 30000
```

`--variant`は `baseline`（末端追加なし）、`q2`（最大2手）、`q4`（最大4手）です。残り持ち時間と秒読みは自分側の整数msで必須です。実応答時間は環境や局面で変わり、時計予算内の完了は保証しません。`QUIESCENCE_LIMIT`は静止探索の追加手数上限による未完了で、時間切れ負けを意味しません。通常調査回数と静止探索呼出し回数は異なる操作の呼出し数で、固有局面数でも合算可能なノード数でもありません。このコマンドは開発用の単一局面診断です。q2・q4は通常CLIとUSI Difficultyへ接続済みですが、ShogiHome実機での操作と対局成績への効果は未確認です。対象範囲と実測は[静止探索の学習記録](docs/learning/quiescence-search.md#task-4一局面の診断コマンド)を参照してください。

探索部品は既存の時間制御を使い、停止時に合法予備手または最新の完了結果を返します。抑制時は選択手を返さず、以前に完了した記録を保持する場合があります。

結果は標準出力、診断は標準エラーへ出します。終了コードは成功0、比較不一致1、入力不正2、Ctrl+C中断130。内部例外は原因を追えるよう伝播します。中断時は完了済み行を残し、実行中は未完了と表示します。詳しくは[設計](docs/plans/2026-10-17-engine-search-comparison-design.md)と[学習・実装記録](docs/learning/engine-improvement-stage-design.md)を参照してください。

## 制約と確認範囲

- **未対応:** 持将棋、入玉、自動保存、反則による勝敗判定。千日手判定は通常対局CLIと比較対局CLIの一局内履歴が対象です。USIで渡された局面の履歴や探索木内部の反復は判定しません。通常対局CLIの時計はコンピュータ側だけで、人間側の時間は計りません。比較対局CLIは時計制御をしません。
- **エンジンの強さ:** 評価方式は同点候補からランダムに選ぶことがあります。通常対局で選べる探索は最大4手ですが、棋力向上や一定の強さは保証しません。全幅四手は合法手の多い局面で長時間かかる場合があります。
- **コンピュータ同士の対局:** 手数上限はありません。詰み、合法手なし、千日手成立、または `Ctrl-C` で停止します。
- **ShogiHome:** Mac版1.28.1・1.28.2の限られた局面と設定で確認しました。Random、Material、TwoPlyMaterial、全幅4手、αβ4手、U枚数方式は過去の個別記録にある実機例です。`MaterialUndefendedPieceValuePlusV` と `MaterialUndefendedPieceCountPlusV` は1.28.2でDifficulty選択・保存後に複数回の応答を観察しましたが、どちらも盤上入力を続けられず先手投了で終わりました。CountPlusVの一局は15回の後手応答を画面で確認しましたが、USIログ照合はしていません。これらの少数・未完局例から方式の強さ・棋力や全局面の互換性、応答時間の上限は判断できません。詳しくは[四手方式の実践確認記録](docs/learning/shogihome-four-ply-practice-verification.md)、[使用感確認の記録](docs/learning/two-ply-final-check.md)、[U方式の実践・限界](docs/learning/undefended-piece-coordination-evaluation.md)、[時計付き停止の確認記録](docs/learning/clock-stop-real-check-conditions.md)、[USI応答の仕様](docs/knowledge/usi-engine-response.md)を参照してください。

## CLI操作

人間の手番では、次のコマンドを入力できます。

対局中に `help` と入力すると、コマンドの書式と短い説明を表示します。表示後は同じ手番で入力を続けられます。

```text
help
```

表示される操作は、盤上の駒を動かす `move <出発筋> <出発段> <到着筋> <到着段> [+]`、持ち駒を打つ `drop <歩|香|桂|銀|金|角|飛> <筋> <段>`、`resign`、`save <path>`、`load <path>` です。`+` は成りを指定し、筋・段には全角数字も使えます。パスは空白を含まない一語です。保存成功後は同じ手番を続け、読込成功後は読み込んだ局面から再開します。

### 盤上の駒を動かす

```text
move <出発筋> <出発段> <到着筋> <到着段>
move <出発筋> <出発段> <到着筋> <到着段> +
```

最後の `+` は成りを指定します。例えば、先手の歩を７七から７六へ動かす入力は次のとおりです。

```text
move 7 7 7 6
```

### 持ち駒を打つ

```text
drop <歩|香|桂|銀|金|角|飛> <筋> <段>
```

例えば、歩を５五へ打つ入力は次のとおりです。

```text
drop 歩 5 5
```

### 投了する

```text
resign
```

投了した側の相手を勝者として表示し、局面と棋譜の指し手履歴を変更せずに終了します。コンピュータは投了しません。

### 棋譜を保存・読込する

```text
save records/game.json
load records/game.json
```

パスは空白を含まない一語で、相対パスと絶対パスを指定できます。保存先の親ディレクトリは自動作成しません。保存成功後は同じ手番を続け、読込成功後は読み込んだ局面を表示して、その局面の手番から続けます。

保存・読込の失敗、入力形式の誤り、不合法手は理由を表示し、局面・手番・履歴を変更せず、同じ人間手番で再入力を求めます。詰み、投了、EOF、`Ctrl-C` などで対局が終了した後は入力を受け付けません。

操作語と成りの `+` は半角です。区切りと筋・段には半角・全角の空白・数字を使えます。実装はPythonの `str.split()` を使うため、その他のUnicode空白も区切りになります。

## テスト

日常の全体確認は、標準ライブラリだけを使う並列ランナーで実行できます。
標準discoveryと同じ有効な `test*.py` モジュールとpackage initializerを一度ずつ標準 `unittest -v` の別プロセスとして起動し、既定で最大4 workerを使います。失敗したモジュールが一つでもあれば非0で終了します。

```sh
python3 scripts/run_tests_parallel.py
```

worker数を指定する場合は `--workers` を使います。1未満は受け付けません。

```sh
python3 scripts/run_tests_parallel.py --workers 2
```

従来の逐次実行も残しています。モジュール間の共有状態や実行順に依存する問題を切り分けるときは、こちらでも確認します。

```sh
python3 -m unittest discover -s tests -v
```

2026-10-21の実測では、41モジュール・637件の逐次実行が53.318秒、並列実行3回が20.089〜20.308秒（平均20.167秒）でした。マシンやテスト構成で変わるため、実測条件と限界は[並列実行の学習・実施記録](docs/learning/python-unittest-parallel-runner.md)を参照してください。

テストメソッド名は検索や個別実行に使える英語とし、日本語docstringで確認する振る舞いと検出したい誤りを説明しています。`-v` を付けると、その日本語説明も表示されます。

## 別PCでの開発環境セットアップ

Python 3.14以上（`venv`・`pip`を利用可能な環境）、Git、初回パッケージ取得用のインターネット接続が必要です。セットアップ対象OSはmacOS/Linuxです。実測環境はmacOS 27.0.1 arm64・CPython 3.14.8と3.15.0で、LinuxとWindowsネイティブは未実測です。Windowsと別Git worktreeへの導入は今回の対応範囲に含みません。

```sh
python3 --version  # 3.14以上であることを確認
git --version
git clone https://github.com/oki2a24/kaname-shogi.git
cd kaname-shogi
python3 scripts/setup_dev.py
.venv/bin/ruff format --check .
.venv/bin/ruff check .
python3 -m unittest discover -s tests -v
```

すでにcloneしている場合は、そのリポジトリへ移動してセットアップコマンドから実行します。スクリプトは `.venv` の作成、`requirements-dev.txt` に固定したRuffの導入、バージョン確認、`git config --local core.hooksPath .githooks` を行います。グローバルのPython環境やGit設定は変更しません。既存フックとの競合は上書きせず停止します。依存関係の取得に失敗した場合も、フックを新たに有効化しません。

セットアップに使う `python3` がPython 3.14以上か、実行前に必ず確認してください。HomebrewのCPython 3.15を選ぶ場合は、実行ファイルを明示できます。

```sh
"$(brew --prefix python@3.15)/bin/python3.15" --version
"$(brew --prefix python@3.15)/bin/python3.15" scripts/setup_dev.py
```

`.venv` とローカルGit設定はcloneで引き継がれません。PCごと・cloneごとに実行してください。`.venv` を別PCへコピーせず、同じ手順で作成します。セットアップは再実行可能ですが、既存の `.venv` のPythonは切り替えません。Pythonを更新するときは、旧 `.venv` を削除せずclone外または別名へ退避し、選ぶ版の実行ファイルからセットアップを行います。失敗時は新しい `.venv` を別名へ退避して旧環境を元の `.venv` へ戻します。移行中は `/usr/bin/python3`、全体PATH、ShogiHomeの保存済み登録設定を変更しません。

### 日常の整形・検査とコミット

```sh
.venv/bin/ruff check --select I --fix .
.venv/bin/ruff format .
.venv/bin/ruff check .
git diff
python3 -m unittest discover -s tests -v
# 内容を確認して対象をgit addし、git commitする
```

Ruffの対象はPythonファイルです。行長88・Python 3.14（`py314`）を対象とし、リンターは `E4,E7,E9,F,B,I,UP,PIE,RUF024,RUF026,RUF100` を有効にしています。`B` はflake8-bugbear由来の、既定引数のリスト共有など気付きにくい誤りを検査するルール群です。型検査や将棋ルールの正しさの保証ではありません。B追加の理由と検証は[Bの学習記録](docs/learning/ruff-bugbear-rules.md)、import順序を統一するIの追加は[Iの学習記録](docs/learning/ruff-import-order.md)を参照してください。importの自動整理は整形の前に実行し、差分を確認します。追加ルールの選定は[追加検査の記録](docs/learning/ruff-practical-rules.md)を参照してください。unsafeな自動修正は一括適用せず、指摘の意図と影響を個別に確認します。

Ruffの厳格化はいったんここで区切り、現設定を基準として維持します。実際の不具合、繰り返すレビュー指摘、用途変更があった場合に、対応するルールを個別に検討します。Ruff更新時は診断と整形差分を確認します。判断理由と更新手順は[品質検査の運用方針](docs/knowledge/python-quality-checks.md#ルール追加と更新の方針)を参照してください。

通常の `git commit` では、**ステージした全Pythonファイルと設定**を一時領域へ複写し、整形とリンターの両検査を実行します。未ステージの変更と未追跡ファイルは検査に混ぜません。失敗するとコミットが止まるので、修正・差分確認・再ステージしてから再試行してください。フックは自動修正や再ステージ、パッケージ取得を行いません。Pythonファイルや設定のシンボリックリンクは拒否します。Gitの `--no-verify` で回避する運用は採用しません。

フック設定と固定版の確認：

```sh
git config --local --get core.hooksPath
.venv/bin/ruff --version
```

期待値は `.githooks` と `ruff 0.16.10` です。フックの検査は単体テスト・レビューの代わりにはなりません。

### 手動構築と環境の再作成

スクリプトが行う主要な操作は次のとおりです。既存フックがある場合は、統合方法を決めてから設定してください。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/ruff --version
git config --local core.hooksPath .githooks
```

Python更新やディレクトリ移動で `.venv` が動かなくなった場合は、使用中の仮想環境を終了し、`.venv` を削除せず別名へ退避してセットアップを再実行してください。退避先は既存の名前と重複させないでください。スクリプトは壊れた環境や既存ファイルを自動削除しません。Linuxで `venv`・`pip` がない場合は、利用するPython配布元の手順で用意してから再実行してください。

設計理由・検証・レビューは[開発環境整備の記録](docs/learning/ruff-local-quality-gate.md)、実装計画は[Ruff導入計画](docs/plans/2026-10-09-ruff-local-quality-gate.md)を参照してください。

## 文書案内

- [文書索引：目的・テーマ・学習回から資料を選ぶ](docs/README.md)
- [ShogiHomeへの接続手順：通常対局・KIF再開・USIログ](docs/shogihome-connection-guide.md)
- [プロジェクトの背景](docs/01-project-background.md)
- [プロジェクトの方向性](docs/02-project-direction.md)
- [学習・開発の再開案内](docs/resume.md)

## 名前について

`Kaname` は、息子の名前「要」に由来します。「全体を支える大切なところ」という意味も、このプロジェクトが少しずつ積み上がっていく姿に重なります。

## ライセンス

未定です。公開の形や利用範囲を考える段階で決めます。
