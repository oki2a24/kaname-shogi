# 方式一覧表

USI Difficultyの15方式について、作られた順序と、強さ順測定の
結果をまとめる。既存14方式の強さ順は2026-12-14〜15に2段階で
測定し、15方式目のAlphaBeta4Lv1Orderedは2026-12-16〜17に
AlphaBeta4Lv1との直接対局で測定した（後述）。

1. 隣接13組・320局（事前宣言:
   [2026-12-14-strength-order-predeclaration.md](plans/2026-12-14-strength-order-predeclaration.md)）
2. 追加直接対局7組・160局（事前宣言:
   [2026-12-15-strength-order-extra-predeclaration.md](plans/2026-12-15-strength-order-extra-predeclaration.md)）。
   隣接測定だけでは直接対局していない方式同士の順序が推定に
   依存し直感と合わない部分があったため、推定の弱い組を
   直接対局させた。

測定条件は両段階とも1分＋10秒秒読み、先後交換、共通8手
ランダム序盤、各組20局（得点率40〜60%の組は40局へ延長）、
並列4である。既存14方式の強さ順位は全20組・480局の結果から
Bradley-Terryモデル（引き分けは0.5勝、全敗・全勝の方式でも
推定できるよう弱い正則化付き）で推定したレーティングの
降順である。正則化の強さを変えても順位は変わらなかった。

注意: 20組でも全91組の総当たりではないため、直接対局して
いない方式同士の順序には推定の不確かさが残る。特に
MaterialはAlphaBeta4Q2との直接対局で13勝7敗と勝ち越したが、
推定ではAlphaBeta4Q2が上位になった（AlphaBeta4Q2は深さ4
方式相手に引き分けを多く取っているため）。

## 強さ順位（測定結果）

| 順位 | 方式名 | 作られた日付 | 内容 |
| --- | --- | --- | --- |
| 1 | AlphaBeta4Lv1Ordered | 2026-12-16 | Lv1手作り評価、αβ深さ上限4手＋駒取り・成り優先の手の並び替え |
| 2 | AlphaBeta4Lv1 | 2026-12-13 | Lv1手作り評価、αβ深さ上限4手 |
| 3 | AlphaBeta2Lv1 | 2026-12-13 | Lv1手作り評価、αβ深さ上限2手（強さ調整段階） |
| 4 | AlphaBeta3Lv1 | 2026-12-13 | Lv1手作り評価、αβ深さ上限3手（強さ調整段階） |
| 5 | TwoPlyMaterial | 2026-10-11 | 二手先読み。駒得評価の2手探索 |
| 6 | AlphaBeta4 | 2026-10-17〜19 | 駒得評価、αβ最大4手 |
| 7 | MaterialUndefendedPieceValuePlusV | 2026-10-28〜11-03 | 一手評価。駒得＋支えのない被攻撃駒の価値合計＋支えのある駒への脅威（V） |
| 8 | FullWidth4 | 2026-10-17〜19 | 駒得評価、全幅最大4手 |
| 9 | AlphaBeta4Q4 | 2026-11-08 | 駒得評価、αβ最大4手＋静止探索Q4 |
| 10 | MaterialUndefendedPieceCount | 2026-10-28〜11-03 | 一手評価。駒得＋支えのない被攻撃駒の個数 |
| 11 | MaterialUndefendedPieceCountPlusV | 2026-10-28〜11-03 | 一手評価。駒得＋支えのない被攻撃駒の個数＋V |
| 12 | AlphaBeta4Q2 | 2026-11-08 | 駒得評価、αβ最大4手＋静止探索Q2 |
| 13 | Material | 2026-10-05 | 一手駒得 |
| 14 | AlphaBeta1Lv1 | 2026-12-13 | Lv1手作り評価、αβ深さ上限1手（強さ調整段階） |
| 15 | Random | 2026-09-25 | ランダム。最初の自動指し手 |

「Lv1」は別プロジェクト
[shogi-ai-muse](https://github.com/oki2a24/shogi-ai-muse)
（Rust製将棋エンジンと強さ実験の別リポジトリ）の最弱レベル
「Lv1」の手作り評価を移植したものである。

深さ2Lv1が深さ3Lv1より上位なのは、持ち時間内に深さ3まで
読み切れず深さ2の結果を使うことが多いためで、直接対局でも
深さ2が勝ち越した（下表の組6）。深さ4Lv1は深さ2Lv1との
直接対局で21勝8分11敗と勝ち越した。その後、並び替えを加えた
AlphaBeta4Lv1Orderedが深さ4Lv1との直接対局（本判定80局）で
53勝3分24敗・得点率0.681と勝ち越し、最上位になった。
Difficulty宣言順もこの順に並べ替えたため、将棋所の初期選択
（2番目）はAlphaBeta2Lv1からAlphaBeta4Lv1に変わる。

## 作られた順序

1. Random（2026-09-25）
2. Material（2026-10-05に難易度選択へ）
3. TwoPlyMaterial（2026-10-11）
4. FullWidth4 / AlphaBeta4（2026-10-17〜19）
5. MaterialUndefendedPieceCount / CountPlusV / ValuePlusV
   （2026-10-28〜11-03に接続）
6. AlphaBeta4Q2 / AlphaBeta4Q4（2026-11-08）
7. AlphaBeta4Lv1、続いてAlphaBeta1〜3Lv1（2026-12-13）
8. AlphaBeta4Lv1Ordered（2026-12-16、駒取り・成り優先の手の並び替え）

## 測定結果（隣接13組）

上位方式（見立て順）から見た勝ち・引き分け・負けと得点率。
得点率50%未満の組は順序の逆転があった組である。

| 組 | 上位（見立て） | 下位（見立て） | 局数 | 勝-分-敗 | 得点率 | 逆転 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | AlphaBeta4Lv1 | AlphaBeta4Q4 | 20 | 12-7-1 | 0.775 |  |
| 2 | AlphaBeta4Q4 | AlphaBeta4Q2 | 40 | 9-28-3 | 0.575 |  |
| 3 | AlphaBeta4Q2 | AlphaBeta4 | 20 | 0-10-10 | 0.250 | ○ |
| 4 | AlphaBeta4 | FullWidth4 | 40 | 10-26-4 | 0.575 |  |
| 5 | FullWidth4 | AlphaBeta3Lv1 | 20 | 1-2-17 | 0.100 | ○ |
| 6 | AlphaBeta3Lv1 | AlphaBeta2Lv1 | 20 | 5-4-11 | 0.350 | ○ |
| 7 | AlphaBeta2Lv1 | TwoPlyMaterial | 20 | 16-0-4 | 0.800 |  |
| 8 | TwoPlyMaterial | AlphaBeta1Lv1 | 20 | 20-0-0 | 1.000 |  |
| 9 | AlphaBeta1Lv1 | MaterialUndefendedPieceValuePlusV | 20 | 0-0-20 | 0.000 | ○ |
| 10 | MaterialUndefendedPieceValuePlusV | MaterialUndefendedPieceCountPlusV | 20 | 15-0-5 | 0.750 |  |
| 11 | MaterialUndefendedPieceCountPlusV | MaterialUndefendedPieceCount | 40 | 20-0-20 | 0.500 |  |
| 12 | MaterialUndefendedPieceCount | Material | 20 | 20-0-0 | 1.000 |  |
| 13 | Material | Random | 20 | 20-0-0 | 1.000 |  |

無効局は0局。延長した組は2・4・11である。

## 測定結果（追加直接対局7組）

候補側（先に書いた方式）から見た勝ち・引き分け・負けと
得点率。

| 組 | 候補側 | 相手側 | 局数 | 勝-分-敗 | 得点率 |
| --- | --- | --- | --- | --- | --- |
| extra01 | MaterialUndefendedPieceValuePlusV | AlphaBeta2Lv1 | 20 | 0-0-20 | 0.000 |
| extra02 | MaterialUndefendedPieceValuePlusV | AlphaBeta4Lv1 | 20 | 0-0-20 | 0.000 |
| extra03 | TwoPlyMaterial | MaterialUndefendedPieceValuePlusV | 20 | 19-0-1 | 0.950 |
| extra04 | Material | AlphaBeta4Q2 | 20 | 13-0-7 | 0.650 |
| extra05 | AlphaBeta3Lv1 | TwoPlyMaterial | 20 | 19-0-1 | 0.950 |
| extra06 | AlphaBeta4Lv1 | AlphaBeta2Lv1 | 40 | 21-8-11 | 0.625 |
| extra07 | MaterialUndefendedPieceValuePlusV | MaterialUndefendedPieceCount | 20 | 16-0-4 | 0.800 |

無効局は0局。延長した組はextra06である。
隣接測定で最上位に推定されていた
MaterialUndefendedPieceValuePlusVは、深さ2・深さ4のLv1と
二手先読みに大きく負け越し、推定順位は6位に下がった。

各局の記録は `data/strength-order/` 配下のJSON Linesにある。

## 測定結果（並び替え対局、2026-12-16〜17）

事前宣言:
[2026-12-16-move-ordering-verification-predeclaration.md](plans/2026-12-16-move-ordering-verification-predeclaration.md)。
候補AlphaBeta4Lv1Ordered対AlphaBeta4Lv1、深さと評価を揃え
並び替えだけの効果を測った。条件は1分＋10秒秒読み、先後交換、
共通8手ランダム序盤、並列4である。

| 段階 | 局数 | 勝-分-敗 | 得点率 | LLR | 判定 |
| --- | --- | --- | --- | --- | --- |
| 選別 | 20 | 12-3-5 | 0.675 | 0.830 | 通過（35%超） |
| 本判定 | 80 | 53-3-24 | 0.681 | 3.473 | 採用（SPRT上側境界2.944到達、最大200局の途中で早期終了） |

無効局は両段階とも0局。終局理由は本判定で詰み73局、
千日手3局、連続王手の千日手による負け4局である。
各局の記録は `data/move-ordering/` 配下のJSON Linesにある。
