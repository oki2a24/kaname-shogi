"""ヌルムーブ剪定・玉位置キャッシュ後の短時間選別の実行入口。

条件は docs/learning/null-move-pruning.md の事前宣言どおりで、
本スクリプトに定数として固定する。選別だけを実行し、実戦条件の
本判定は自動開始しない。結果を見てから条件を変えない。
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

OUTPUT_DIR = Path("data/null-move-pruning-king-cache-screening")
CANDIDATE = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_NMP
OPPONENT = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED
SCREENING_PAIRS = 10
SCREENING_SEED_BASE = 2026123000
# 速度効果を見落とさないよう、選別の門は従来の35%より緩く30%とする。
SCREENING_GATE = 0.30
SCREENING_CLOCK = CliClockSettings(initial_time_ms=0, byoyomi_ms=5_000)
WORKERS = 8
MAX_INVALID = 1


def _write_state(summary: dict[str, object] | None, status: str) -> None:
    """進捗状態をJSONへ保存する操作（中断再開と進捗確認用）。"""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    state = {
        "status": status,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "summary": summary,
    }
    (OUTPUT_DIR / "state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def main() -> int:
    """短時間選別20局だけを実行し、要約を表示する操作。

    戻り値: 通過したら0、選別停止または無効局超過なら2。
    副作用: 対局を実行し、結果を
    data/null-move-pruning-king-cache-screening/ へ保存する。
    前提: 候補・相手とも高速化試作と玉位置キャッシュを含む同じコードで対局し、
    差はヌルムーブ剪定（マージン300）だけである。
    """
    _write_state(None, "screening")
    summary = run_card(
        card_name="screening-nmp-king-cache-vs-ordered",
        candidate_policy=CANDIDATE,
        opponent_policy=OPPONENT,
        pairs=SCREENING_PAIRS,
        seed_base=SCREENING_SEED_BASE,
        output_path=OUTPUT_DIR / "screening.jsonl",
        workers=WORKERS,
        clock_settings=SCREENING_CLOCK,
    )
    rate = score_rate(
        wins=int(str(summary["wins"])),
        draws=int(str(summary["draws"])),
        losses=int(str(summary["losses"])),
    )
    invalid = int(str(summary["invalid"]))
    if invalid > MAX_INVALID:
        _write_state(summary, "screening-invalid")
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        print(f"無効局{invalid}が上限{MAX_INVALID}を超えたため停止する", flush=True)
        return 2
    if rate <= SCREENING_GATE:
        _write_state(summary, "screening-stopped")
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        print(f"選別の得点率{rate:.3f}が30%以下のため本判定へ進まない", flush=True)
        return 2
    _write_state(summary, "screening-passed")
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    print("短時間選別を通過した。本判定は自動開始しない", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
