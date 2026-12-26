"""案2e葉チェック候補対Fast本判定の実行入口。

条件は docs/plans/2026-12-26-leaf-check-main-judgment-predeclaration.md
の事前宣言どおりで、本スクリプトに定数として固定する。
20局ごとにSPRT（H0 50%、H1 57.5%、境界±2.944）を確認し、
上限160局で境界未到達は未判定とする。旧規則（上限到達時に
得点率55%以上で通過）は使わないため、run_cardの早期終了判定は
使わず、本スクリプトで判定する。結果を見てから条件を変えない。

開始条件（Mac競合なし・本測定集中モード、AC電源、caffeinate -i、
herdrセッション内）は宣言どおり運用側で満たすこと。
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kaname_shogi.cli_clock import CliClockSettings
from kaname_shogi.lv1_verification import run_card, score_rate, sprt_llr
from kaname_shogi.movegen import MoveSelectionPolicy as Policy

OUTPUT_DIR = Path("data/leaf-check-main-judgment")
CANDIDATE = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_LEAF
OPPONENT = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST
# 並列運用ルール（2026-12-26）: Mac CPU重作業は通常5〜6、最大7。
WORKERS = 6
PAIRS = 80
BATCH_PAIRS = 10
SEED_BASE = 2026123500
BOUNDARY = math.log(19)  # ±2.944
INVALID_LIMIT_RATE = 0.05
CLOCK = CliClockSettings(initial_time_ms=60_000, byoyomi_ms=10_000)


def _records() -> list[dict[str, object]]:
    path = OUTPUT_DIR / "main.jsonl"
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def main() -> int:
    """本判定を宣言どおりに実行し、要約を表示する操作。

    戻り値: 通過なら0、棄却・未判定・無効・配線漏れなら2。
    副作用: 対局を実行し、結果をdata/leaf-check-main-judgment/へ保存する。
    前提: 開始条件（Mac競合なし、AC電源、caffeinate -i、
    herdrセッション内）を満たしてから実行する。再開時は既存JSONLを
    検証して続きから対局し、既に境界へ到達していれば新規対局を始めない。
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    decision = "main-continue"
    summary: dict[str, object] = {}
    for pairs_done in range(BATCH_PAIRS, PAIRS + 1, BATCH_PAIRS):
        summary = run_card(
            card_name="main-leaf-check-vs-fast",
            candidate_policy=CANDIDATE,
            opponent_policy=OPPONENT,
            pairs=pairs_done,
            seed_base=SEED_BASE,
            output_path=OUTPUT_DIR / "main.jsonl",
            workers=WORKERS,
            batch_pairs=BATCH_PAIRS,
            early_stop=False,
            clock_settings=CLOCK,
        )
        games = int(str(summary["games"]))
        invalid = int(str(summary["invalid"]))
        llr = float(str(summary["llr"]))
        if games > 0 and invalid / games > INVALID_LIMIT_RATE:
            decision = "main-invalid"
            break
        if llr >= BOUNDARY:
            decision = "main-passed"
            break
        if llr <= -BOUNDARY:
            decision = "main-rejected"
            break
        if games >= PAIRS * 2:
            decision = "main-undecided"
            break
    records = _records()
    leaf_checks = sum(int(r.get("candidate_leaf_checks") or 0) for r in records)
    leaf_terminals = sum(int(r.get("candidate_leaf_terminals") or 0) for r in records)
    opponent_leaf_checks = sum(int(r.get("opponent_leaf_checks") or 0) for r in records)
    if records and (leaf_checks == 0 or opponent_leaf_checks != 0):
        decision = "main-wiring-leak"
    candidate_moves = sum(int(r.get("candidate_moves") or 0) for r in records)
    opponent_moves = sum(int(r.get("opponent_moves") or 0) for r in records)
    candidate_d4 = sum(
        int(r.get("candidate_depth4_first_candidate_moves") or 0) for r in records
    )
    opponent_d4 = sum(
        int(r.get("opponent_depth4_first_candidate_moves") or 0) for r in records
    )
    wins = int(str(summary.get("wins", 0)))
    draws = int(str(summary.get("draws", 0)))
    losses = int(str(summary.get("losses", 0)))
    result = {
        **summary,
        "decision": decision,
        "score_rate": score_rate(wins=wins, draws=draws, losses=losses),
        "llr": sprt_llr(wins=wins, draws=draws, losses=losses),
        "candidate_leaf_checks": leaf_checks,
        "candidate_leaf_terminals": leaf_terminals,
        "opponent_leaf_checks": opponent_leaf_checks,
        "candidate_moves": candidate_moves,
        "opponent_moves": opponent_moves,
        "candidate_depth4_first_candidate_moves": candidate_d4,
        "candidate_depth4_first_candidate_rate": (
            candidate_d4 / candidate_moves if candidate_moves else None
        ),
        "opponent_depth4_first_candidate_moves": opponent_d4,
        "opponent_depth4_first_candidate_rate": (
            opponent_d4 / opponent_moves if opponent_moves else None
        ),
        "wall_elapsed_seconds": round(time.monotonic() - started, 1),
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    (OUTPUT_DIR / "state.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if decision == "main-passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
