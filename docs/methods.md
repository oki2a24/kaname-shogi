# 方式一覧表

USI Difficultyの14方式について、作られた順序と、2026-12-14〜15の
強さ順測定（事前宣言:
[2026-12-14-strength-order-predeclaration.md](plans/2026-12-14-strength-order-predeclaration.md)）
の結果をまとめる。測定条件は1分＋10秒秒読み、先後交換、
共通8手ランダム序盤、隣接13組・各20局（得点率40〜60%の組は
40局へ延長）、並列4である。強さ順位は全13組の結果から
Bradley-Terryモデルで推定したレーティングの降順である。

注意: 隣接対局のみの測定では、直接対局していない方式同士の
順序は推定に依存する。特に引き分けの多い深さ4方式同士や、
AlphaBeta1Lv1を挟んだTwoPlyMaterialと
MaterialUndefendedPieceValuePlusVの関係は、追加の直接対局で
確かめる余地がある。

## 強さ順位（測定結果）

| 順位 | 方式名 | 作られた日付 | 内容 |
| --- | --- | --- | --- |
| 1 | MaterialUndefendedPieceValuePlusV | 2026-10-28〜11-03 | 一手評価。駒得＋支えのない被攻撃駒の価値合計＋支えのある駒への脅威（V） |
| 2 | AlphaBeta2Lv1 | 2026-12-13 | Lv1手作り評価、αβ深さ上限2手（強さ調整段階） |
| 3 | MaterialUndefendedPieceCount | 2026-10-28〜11-03 | 一手評価。駒得＋支えのない被攻撃駒の個数 |
| 4 | MaterialUndefendedPieceCountPlusV | 2026-10-28〜11-03 | 一手評価。駒得＋支えのない被攻撃駒の個数＋V |
| 5 | AlphaBeta3Lv1 | 2026-12-13 | Lv1手作り評価、αβ深さ上限3手（強さ調整段階） |
| 6 | TwoPlyMaterial | 2026-10-11 | 二手先読み。駒得評価の2手探索 |
| 7 | AlphaBeta4Lv1 | 2026-12-13 | Lv1手作り評価、αβ深さ上限4手 |
| 8 | AlphaBeta4 | 2026-10-17〜19 | 駒得評価、αβ最大4手 |
| 9 | FullWidth4 | 2026-10-17〜19 | 駒得評価、全幅最大4手 |
| 10 | AlphaBeta4Q4 | 2026-11-08 | 駒得評価、αβ最大4手＋静止探索Q4 |
| 11 | Material | 2026-10-05 | 一手駒得 |
| 12 | AlphaBeta4Q2 | 2026-11-08 | 駒得評価、αβ最大4手＋静止探索Q2 |
| 13 | AlphaBeta1Lv1 | 2026-12-13 | Lv1手作り評価、αβ深さ上限1手（強さ調整段階） |
| 14 | Random | 2026-09-25 | ランダム。最初の自動指し手 |

「Lv1」は別プロジェクト
[shogi-ai-muse](https://github.com/oki2a24/shogi-ai-muse)
（Rust製将棋エンジンと強さ実験の別リポジトリ）の最弱レベル
「Lv1」の手作り評価を移植したものである。

## 作られた順序

1. Random（2026-09-25）
2. Material（2026-10-05に難易度選択へ）
3. TwoPlyMaterial（2026-10-11）
4. FullWidth4 / AlphaBeta4（2026-10-17〜19）
5. MaterialUndefendedPieceCount / CountPlusV / ValuePlusV
   （2026-10-28〜11-03に接続）
6. AlphaBeta4Q2 / AlphaBeta4Q4（2026-11-08）
7. AlphaBeta4Lv1、続いてAlphaBeta1〜3Lv1（2026-12-13）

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
各局の記録は `data/strength-order/` 配下のJSON Linesにある。
