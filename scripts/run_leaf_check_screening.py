"""案2e葉チェック候補対Fast選別20局の実行入口。

条件は docs/plans/2026-12-26-leaf-check-screening-predeclaration.md
の事前宣言どおりで、本スクリプトに定数として固定する。選別のみで、
通過しても本判定へ自動で進まない。結果を見てから条件を変えない。

開始条件（Mac競合なし、AC電源、caffeinate -i、herdrセッション内）は
宣言どおり運用側で満たすこと。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kaname_shogi.cli_clock import CliClockSettings
from kaname_shogi.lv1_verification import run_card, score_rate
from kaname_shogi.movegen import MoveSelectionPolicy as Policy

OUTPUT_DIR = Path("data/leaf-check-screening")
CANDIDATE = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_LEAF
OPPONENT = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST
# Fast選別は並列1で約82分かかり選別上限30分を超えたため8並列とする。
# 競合は両者に共通に効くが、選別を強さ・速度の証拠にはしない。
WORKERS = 8
PAIRS = 10
SEED_BASE = 2026123400
SCREENING_GATE = 0.30
CLOCK = CliClockSettings(initial_time_ms=0, byoyomi_ms=5_000)


def main() -> int:
    """選別20局を宣言どおりに実行し、要約を表示する操作。

    戻り値: ゲート通過なら0、停止・無効・配線漏れなら2。
    副作用: 対局を実行し、結果をdata/leaf-check-screening/へ保存する。
    前提: 開始条件（Mac競合なし、AC電源、caffeinate -i、
    herdrセッション内）を満たしてから実行する。再開時は既存JSONLを
    検証して続きから対局する。
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    summary = run_card(
        card_name="screening-leaf-check-vs-fast",
        candidate_policy=CANDIDATE,
        opponent_policy=OPPONENT,
        pairs=PAIRS,
        seed_base=SEED_BASE,
        output_path=OUTPUT_DIR / "screening.jsonl",
        workers=WORKERS,
        batch_pairs=PAIRS,
        early_stop=False,
        clock_settings=CLOCK,
    )
    records = [
        json.loads(line)
        for line in (OUTPUT_DIR / "screening.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    leaf_checks = sum(int(r.get("candidate_leaf_checks") or 0) for r in records)
    leaf_terminals = sum(int(r.get("candidate_leaf_terminals") or 0) for r in records)
    opponent_leaf_checks = sum(int(r.get("opponent_leaf_checks") or 0) for r in records)
    rate = score_rate(
        wins=int(str(summary["wins"])),
        draws=int(str(summary["draws"])),
        losses=int(str(summary["losses"])),
    )
    if int(str(summary["invalid"])) >= 1:
        decision = "screening-invalid"
    elif leaf_checks == 0 or opponent_leaf_checks != 0:
        decision = "screening-wiring-leak"
    elif int(str(summary["games"])) < PAIRS * 2:
        decision = "screening-incomplete"
    elif rate <= SCREENING_GATE:
        decision = "screening-stopped"
    else:
        decision = "screening-passed"
    result = {
        **summary,
        "decision": decision,
        "candidate_leaf_checks": leaf_checks,
        "candidate_leaf_terminals": leaf_terminals,
        "opponent_leaf_checks": opponent_leaf_checks,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    (OUTPUT_DIR / "state.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if decision == "screening-passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
