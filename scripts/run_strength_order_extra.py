"""強さ順の追加直接対局の実行入口。

条件は
docs/plans/2026-12-15-strength-order-extra-predeclaration.md の
事前宣言どおりで、本スクリプトに定数として固定する。
結果を見てから条件を変えない。

推定の弱い7組を対局させ、各組20局、得点率40〜60%の組は
40局まで延長する。結果は data/strength-order/ へ逐次保存し、
再実行で再開できる。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kaname_shogi.lv1_verification import run_card, score_rate
from kaname_shogi.movegen import MoveSelectionPolicy as Policy

OUTPUT_DIR = Path("data/strength-order")

# 対戦カード（候補側, 相手側）。USI Difficulty名と方式の対応。
PAIRS = (
    (
        "MaterialUndefendedPieceValuePlusV",
        Policy.MATERIAL_PIECE_THREAT_VALUE_V1,
        "AlphaBeta2Lv1",
        Policy.TWO_PLY_ALPHA_BETA_LV1,
    ),
    (
        "MaterialUndefendedPieceValuePlusV",
        Policy.MATERIAL_PIECE_THREAT_VALUE_V1,
        "AlphaBeta4Lv1",
        Policy.FOUR_PLY_ALPHA_BETA_LV1,
    ),
    (
        "TwoPlyMaterial",
        Policy.TWO_PLY_MATERIAL,
        "MaterialUndefendedPieceValuePlusV",
        Policy.MATERIAL_PIECE_THREAT_VALUE_V1,
    ),
    (
        "Material",
        Policy.MATERIAL,
        "AlphaBeta4Q2",
        Policy.FOUR_PLY_ALPHA_BETA_Q2,
    ),
    (
        "AlphaBeta3Lv1",
        Policy.THREE_PLY_ALPHA_BETA_LV1,
        "TwoPlyMaterial",
        Policy.TWO_PLY_MATERIAL,
    ),
    (
        "AlphaBeta4Lv1",
        Policy.FOUR_PLY_ALPHA_BETA_LV1,
        "AlphaBeta2Lv1",
        Policy.TWO_PLY_ALPHA_BETA_LV1,
    ),
    (
        "MaterialUndefendedPieceValuePlusV",
        Policy.MATERIAL_PIECE_THREAT_VALUE_V1,
        "MaterialUndefendedPieceCount",
        Policy.MATERIAL_UNDEFENDED_PIECE,
    ),
)

BASE_PAIRS = 10
EXTENDED_PAIRS = 20
SEED_BASE = 2026122300


def _write_state(summaries: list[dict[str, object]], status: str) -> None:
    """進捗状態をJSONへ保存する操作（中断再開と進捗確認用）。"""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    state = {
        "status": status,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "cards_done": len(summaries),
        "cards_total": len(PAIRS),
        "summaries": summaries,
    }
    (OUTPUT_DIR / "extra-state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def main() -> int:
    """追加7組を順に実行し、要約を表示する操作。

    戻り値: 常に0（判定は要約の得点率で読む）。
    副作用: 対局を実行し、結果を data/strength-order/ へ保存する。
    """
    summaries: list[dict[str, object]] = []
    _write_state(summaries, "running")
    for index, (upper_name, upper, lower_name, lower) in enumerate(PAIRS):
        card_name = f"extra{index + 1:02d}-{upper_name}-vs-{lower_name}"
        seed_base = SEED_BASE + index * 100
        summary = run_card(
            card_name=card_name,
            candidate_policy=upper,
            opponent_policy=lower,
            pairs=BASE_PAIRS,
            seed_base=seed_base,
            output_path=OUTPUT_DIR / f"{card_name}.jsonl",
        )
        rate = score_rate(
            wins=int(str(summary["wins"])),
            draws=int(str(summary["draws"])),
            losses=int(str(summary["losses"])),
        )
        extended = False
        if 0.4 <= rate <= 0.6:
            summary = run_card(
                card_name=card_name,
                candidate_policy=upper,
                opponent_policy=lower,
                pairs=EXTENDED_PAIRS,
                seed_base=seed_base,
                output_path=OUTPUT_DIR / f"{card_name}.jsonl",
            )
            extended = True
        record = {
            "card": card_name,
            "upper": upper_name,
            "lower": lower_name,
            "extended": extended,
            **summary,
        }
        summaries.append(record)
        _write_state(summaries, "running")
        print(json.dumps(record, ensure_ascii=False), flush=True)
    _write_state(summaries, "completed")
    print("強さ順の追加直接対局が完了した", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
