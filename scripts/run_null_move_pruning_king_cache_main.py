"""ヌルムーブ剪定・玉位置キャッシュ後の実戦条件本判定の実行入口。

条件は docs/learning/null-move-pruning.md の事前宣言どおりで、
本スクリプトに定数として固定する。短時間選別の通過と本人の
実施判断を受けて、本判定だけを実行する。結果を見てから条件を変えない。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kaname_shogi.cli_clock import CliClockSettings
from kaname_shogi.lv1_verification import run_card
from kaname_shogi.movegen import MoveSelectionPolicy as Policy

OUTPUT_DIR = Path("data/null-move-pruning-king-cache-main")
CANDIDATE = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_NMP
OPPONENT = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED
MAIN_PAIRS = 100
MAIN_SEED_BASE = 2026123100
MAIN_CLOCK = CliClockSettings(initial_time_ms=60_000, byoyomi_ms=10_000)
WORKERS = 8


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
    """実戦条件の本判定を最大200局まで実行し、要約を表示する操作。

    戻り値: 完了したら0。
    副作用: 対局を実行し、結果を
    data/null-move-pruning-king-cache-main/ へ逐次保存する。
    前提: 候補・相手とも高速化試作と玉位置キャッシュを含む同じコードで対局し、
    差はヌルムーブ剪定（マージン300）だけである。20局バッチで
    SPRT証拠ラインを確認し、境界到達で早期終了する。
    """
    _write_state(None, "main")
    summary = run_card(
        card_name="main-nmp-king-cache-vs-ordered",
        candidate_policy=CANDIDATE,
        opponent_policy=OPPONENT,
        pairs=MAIN_PAIRS,
        seed_base=MAIN_SEED_BASE,
        output_path=OUTPUT_DIR / "main.jsonl",
        workers=WORKERS,
        batch_pairs=10,
        early_stop=True,
        clock_settings=MAIN_CLOCK,
    )
    _write_state(summary, "completed")
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    print("玉位置キャッシュ後の実戦条件本判定が完了した", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
