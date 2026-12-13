"""Lv1取り込み選別再測定の実行入口。

「Lv1」とは、別プロジェクト shogi-ai-muse
(https://github.com/oki2a24/shogi-ai-muse)（Rust製将棋エンジンと
強さ実験の別リポジトリ）の最弱レベル「Lv1」の手作り評価である。
条件は docs/plans/2026-12-13-lv1-rescreening-predeclaration.md の
事前宣言どおりで、本スクリプトに定数として固定する。
結果を見てから条件を変えない。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kaname_shogi.lv1_verification import run_card
from kaname_shogi.movegen import MoveSelectionPolicy as Policy

OUTPUT_PATH = Path("data/lv1-verification/rescreening.jsonl")
SCREENING_GATE_RATE = 0.35


def main() -> int:
    """選別20局だけを実行し、要約を表示する操作。

    戻り値: ゲート不通過なら2、それ以外は0。
    副作用: 対局を実行し、結果をOUTPUT_PATHへ保存する。
    """
    screening = run_card(
        card_name="rescreening-depth2-vs-two-ply",
        candidate_policy=Policy.TWO_PLY_ALPHA_BETA_LV1,
        opponent_policy=Policy.TWO_PLY_MATERIAL,
        pairs=10,
        seed_base=2026121700,
        output_path=OUTPUT_PATH,
    )
    print(json.dumps(screening, ensure_ascii=False), flush=True)
    if int(str(screening["invalid"])) > 0:
        print("無効局があるためゲート通過とは扱わない", flush=True)
        return 3
    if float(str(screening["score_rate"])) <= SCREENING_GATE_RATE:
        print("選別で大きく負け越したため本判定へ進まない", flush=True)
        return 2
    print("選別ゲートを通過した。単調性確認と本判定は改めて事前宣言する", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
