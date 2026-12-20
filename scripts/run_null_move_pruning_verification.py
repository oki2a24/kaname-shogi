"""ヌルムーブ剪定対局測定の実行入口。

条件は docs/learning/null-move-pruning.md の事前宣言どおりで、
本スクリプトに定数として固定する。結果を見てから条件を変えない。
選別・本判定の枠組み（得点率35%以下の選別停止、20局ごとの
SPRT証拠ライン確認、上限到達時の55%基準）は、手の並び替え測定
（docs/plans/2026-12-16-move-ordering-verification-predeclaration.md）
と同じものを測定開始前に固定する。seedは過去の測定と重ならない
新しい値を使う。

選別20局（得点率35%以下で停止）を通れば、本判定を最大200局、
20局ごとのバッチでSPRT証拠ラインを確認しながら実行する。
結果は data/null-move-pruning-margin300/ へ逐次保存し、再実行で再開できる。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kaname_shogi.lv1_verification import run_card, score_rate
from kaname_shogi.movegen import MoveSelectionPolicy as Policy

OUTPUT_DIR = Path("data/null-move-pruning-margin300")
CANDIDATE = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_NMP
OPPONENT = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED
SCREENING_PAIRS = 10
SCREENING_SEED_BASE = 2026122600
SCREENING_GATE = 0.35
MAIN_PAIRS = 100
MAIN_SEED_BASE = 2026122700
# 2026-12-20 マージン300判定。並列8は緩和版判定で承認済みの条件。
WORKERS = 8


def _write_state(summaries: list[dict[str, object]], status: str) -> None:
    """進捗状態をJSONへ保存する操作（中断再開と進捗確認用）。

    引数: summariesは完了した段階の要約一覧、statusは現在の段階名。
    副作用: data/null-move-pruning-margin300/state.json を上書きする。
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    state = {
        "status": status,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "summaries": summaries,
    }
    (OUTPUT_DIR / "state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def main() -> int:
    """選別から本判定までを実行し、要約を表示する操作。

    戻り値: 選別で停止したら2、それ以外は0。
    副作用: 対局を実行し、結果を data/null-move-pruning-margin300/ へ保存する。
    前提: 持ち時間1分＋秒読み10秒、先後交換、共通8手ランダム序盤は
    run_card の既定条件であり、本スクリプトでは変更しない。
    """
    summaries: list[dict[str, object]] = []
    _write_state(summaries, "screening")
    screening = run_card(
        card_name="screening-nmp-vs-ordered",
        candidate_policy=CANDIDATE,
        opponent_policy=OPPONENT,
        pairs=SCREENING_PAIRS,
        seed_base=SCREENING_SEED_BASE,
        output_path=OUTPUT_DIR / "screening.jsonl",
        workers=WORKERS,
    )
    summaries.append({"phase": "screening", **screening})
    _write_state(summaries, "screening-done")
    print(json.dumps(summaries[-1], ensure_ascii=False), flush=True)
    rate = score_rate(
        wins=int(str(screening["wins"])),
        draws=int(str(screening["draws"])),
        losses=int(str(screening["losses"])),
    )
    if rate <= SCREENING_GATE:
        _write_state(summaries, "screening-stopped")
        print(f"選別の得点率{rate:.3f}が35%以下のため本判定へ進まない", flush=True)
        return 2
    _write_state(summaries, "main")
    main_summary = run_card(
        card_name="main-nmp-vs-ordered",
        candidate_policy=CANDIDATE,
        opponent_policy=OPPONENT,
        pairs=MAIN_PAIRS,
        seed_base=MAIN_SEED_BASE,
        output_path=OUTPUT_DIR / "main.jsonl",
        workers=WORKERS,
        batch_pairs=10,
        early_stop=True,
    )
    summaries.append({"phase": "main", **main_summary})
    _write_state(summaries, "completed")
    print(json.dumps(summaries[-1], ensure_ascii=False), flush=True)
    print("ヌルムーブ剪定対局測定が完了した", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
