# 強さ順の追加直接対局の事前宣言（2026-12-15）

対局開始前に条件を固定する。結果を見てから条件を変えない。
条件は2026-12-15に本人が承認した（追加の直接対局で確かめる）。

## 目的

2026-12-14〜15の隣接13組・300局の測定
（[2026-12-14-strength-order-predeclaration.md](2026-12-14-strength-order-predeclaration.md)、
結果は `docs/methods.md`）では、直接対局していない方式同士の
順序がBradley-Terry推定に依存し、直感と合わない部分があった。
推定の弱い組を直接対局させ、全データで推定をやり直して
強さ順を確定する。

## 対戦カード

候補側（先に書いた方式）の得点率で読む。

1. MaterialUndefendedPieceValuePlusV vs AlphaBeta2Lv1
2. MaterialUndefendedPieceValuePlusV vs AlphaBeta4Lv1
3. TwoPlyMaterial vs MaterialUndefendedPieceValuePlusV
4. Material vs AlphaBeta4Q2（推定で逆転していた組の確認）
5. AlphaBeta3Lv1 vs TwoPlyMaterial（深さ3の位置確認）
6. AlphaBeta4Lv1 vs AlphaBeta2Lv1（深さ4と深さ2の直接確認）
7. MaterialUndefendedPieceValuePlusV vs
   MaterialUndefendedPieceCount（被攻撃駒系同士の直接確認）

## 共通条件

- 時計: 1分＋10秒秒読み（前回と同じ）
- 先後交換ペア: 同じseedの組で先後を入れ替えた2局を行う
- 共通8手ランダム序盤（組ごとに同じseed）
- 各組20局（10組）。合計140局
- 並列数4（Mac）、結果は `data/strength-order/` 配下へ
  JSON Linesで逐次保存し、中断再開可能にする
- seedは前回と重ならない範囲を使う
- 無効局（未裁定・抑制・中断・欠落・エラー）は勝敗集計へ
  入れず、件数と理由を報告する

## 延長条件

20局時点で候補側の得点率が40%以上60%以下の組は、曖昧な組として
40局（20組）まで延長する。延長分も同じ条件・seed続きとする。

## 判定方法

- 前回13組と今回7組の全対局結果からBradley-Terryモデルで
  各方式のレーティングを推定し、その降順を強さ順とする
- 確定した強さ順をUSI Difficultyの宣言順へ反映する。
  方式名と既定値は変えない
- 方式一覧表 `docs/methods.md` を更新する
- main統合は本人の承認後とする

## 記録

各局の勝敗・終局理由・手数・seed・先後をJSON Linesで保存する。
