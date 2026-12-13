"""Lv1検証（段階4）のカード編成と実行入口。

「Lv1」とは、別プロジェクト shogi-ai-muse
(https://github.com/oki2a24/shogi-ai-muse)（Rust製将棋エンジンと
強さ実験の別リポジトリ）の最弱レベル「Lv1」の手作り評価のことである。
カード・局数・seed範囲・選別ゲートは事前宣言
docs/plans/2026-12-13-lv1-verification-predeclaration.md のとおりで、
本スクリプトに定数として固定する。結果を見てから条件を変えない。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kaname_shogi.lv1_verification import run_card, score_rate
from kaname_shogi.movegen import MoveSelectionPolicy as Policy

OUTPUT_DIR = Path("data/lv1-verification")
SCREENING_GATE_RATE = 0.35


def main() -> int:
    """選別→単調性確認→本判定の順に実行し、要約を表示する操作。

    戻り値: 選別ゲート不通過なら2、それ以外は0。
    副作用: 対局を実行し、結果を data/lv1-verification/ へ保存する。
    """
    screening = run_card(
        card_name="screening-depth2-vs-two-ply",
        candidate_policy=Policy.TWO_PLY_ALPHA_BETA_LV1,
        opponent_policy=Policy.TWO_PLY_MATERIAL,
        pairs=10,
        seed_base=2026121400,
        output_path=OUTPUT_DIR / "screening.jsonl",
    )
    print(json.dumps(screening, ensure_ascii=False), flush=True)
    if float(str(screening["score_rate"])) <= SCREENING_GATE_RATE:
        print("選別で大きく負け越したため本判定へ進まない", flush=True)
        return 2

    for card_name, candidate, opponent, seed_base in (
        (
            "monotonicity-depth2-vs-depth1",
            Policy.TWO_PLY_ALPHA_BETA_LV1,
            Policy.ONE_PLY_ALPHA_BETA_LV1,
            2026121500,
        ),
        (
            "monotonicity-depth3-vs-depth2",
            Policy.THREE_PLY_ALPHA_BETA_LV1,
            Policy.TWO_PLY_ALPHA_BETA_LV1,
            2026121600,
        ),
    ):
        summary = run_card(
            card_name=card_name,
            candidate_policy=candidate,
            opponent_policy=opponent,
            pairs=10,
            seed_base=seed_base,
            output_path=OUTPUT_DIR / f"{card_name}.jsonl",
        )
        print(json.dumps(summary, ensure_ascii=False), flush=True)

    main_card = run_card(
        card_name="main-depth2-vs-two-ply",
        candidate_policy=Policy.TWO_PLY_ALPHA_BETA_LV1,
        opponent_policy=Policy.TWO_PLY_MATERIAL,
        pairs=100,
        seed_base=2026122000,
        output_path=OUTPUT_DIR / "main.jsonl",
        early_stop=True,
    )
    print(json.dumps(main_card, ensure_ascii=False), flush=True)
    # 選別と本判定を合わせた参考値（判定には使わない）。
    wins = int(str(screening["wins"])) + int(str(main_card["wins"]))
    draws = int(str(screening["draws"])) + int(str(main_card["draws"]))
    losses = int(str(screening["losses"])) + int(str(main_card["losses"]))
    print(
        f"参考（選別+本判定）: {wins}勝{draws}分{losses}敗 "
        f"得点率{score_rate(wins=wins, draws=draws, losses=losses):.3f}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
