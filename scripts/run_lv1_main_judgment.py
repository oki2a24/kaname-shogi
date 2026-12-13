"""Lv1取り込み単調性確認・本判定の実行入口。

「Lv1」とは、別プロジェクト shogi-ai-muse
(https://github.com/oki2a24/shogi-ai-muse)（Rust製将棋エンジンと
強さ実験の別リポジトリ）の最弱レベル「Lv1」の手作り評価である。
条件は docs/plans/2026-12-13-lv1-main-judgment-predeclaration.md の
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

OUTPUT_DIR = Path("data/lv1-verification")

CARDS = (
    (
        "monotonicity2-depth2-vs-depth1",
        Policy.TWO_PLY_ALPHA_BETA_LV1,
        Policy.ONE_PLY_ALPHA_BETA_LV1,
        10,
        2026121800,
        False,
    ),
    (
        "monotonicity2-depth3-vs-depth2",
        Policy.THREE_PLY_ALPHA_BETA_LV1,
        Policy.TWO_PLY_ALPHA_BETA_LV1,
        10,
        2026121900,
        False,
    ),
    (
        "main2-depth2-vs-two-ply",
        Policy.TWO_PLY_ALPHA_BETA_LV1,
        Policy.TWO_PLY_MATERIAL,
        100,
        2026122100,
        True,
    ),
)


def main() -> int:
    """単調性確認2カードと本判定を順に実行し、要約を表示する操作。

    戻り値: 常に0（判定は要約のdecisionと得点率で読む）。
    副作用: 対局を実行し、結果を data/lv1-verification/ へ保存する。
    """
    for card_name, candidate, opponent, pairs, seed_base, early_stop in CARDS:
        summary = run_card(
            card_name=card_name,
            candidate_policy=candidate,
            opponent_policy=opponent,
            pairs=pairs,
            seed_base=seed_base,
            output_path=OUTPUT_DIR / f"{card_name}.jsonl",
            early_stop=early_stop,
        )
        print(json.dumps(summary, ensure_ascii=False), flush=True)
    print("単調性確認と本判定が完了した", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
