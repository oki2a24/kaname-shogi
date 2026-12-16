"""手の並び替えの固定局面測定の実行入口。

条件は docs/plans/2026-12-16-move-ordering-implementation-plan.md の
測定1どおりで、本スクリプトに固定する。結果を見てから条件を変えない。

局面集合は、初期局面、プロパティテストの並び替え標本局面4件、
固定シードのランダム自己対局から取った序盤・終盤寄りの局面2件。
固定深さ2・3・4で並び替えなし／ありのノード数・所要時間・
スコア一致を比べ、時間制限下の完了深さ分布も比べる。
局面ごとに並列4で測定し（所要時間は並列負荷下の値。ノード数と
スコアは負荷によらない）、結果は局面ごとに
 data/move-ordering/fixed-positions.json へ逐次保存して再開できる。
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))

from property_support import ordering_sample_positions, random_game

from kaname_shogi.model import create_initial_position
from kaname_shogi.search import alpha_beta, iterative_deepening, shogi
from kaname_shogi.search_control import SearchControl
from kaname_shogi.sfen import SfenPosition, format_sfen
from kaname_shogi.time_management import (
    calculate_search_budget,
    load_time_management_config,
)

OUTPUT_PATH = Path("data/move-ordering/fixed-positions.json")
DEPTHS = (2, 3, 4)
# 深さ2・3は3回、深さ4は所要時間が大きいため2回の中央値とする。
REPEATS = {2: 3, 3: 3, 4: 2}


def _positions() -> list[tuple[str, object]]:
    """測定前に固定した局面集合を、名前と局面の組で返す操作。"""
    positions: list[tuple[str, object]] = [("initial", create_initial_position())]
    for sample in ordering_sample_positions():
        positions.append(
            (f"ordering-seed{sample.seed}-ply{sample.ply}", sample.position)
        )
    positions.append(("early-seed1-ply10", random_game(1)[10].position))
    positions.append(("late-seed2-ply80", random_game(2)[80].position))
    return positions


def _measure_position(task: tuple[str, object, object]) -> dict[str, object]:
    """一局面の固定深さ・時間制限測定を行う操作（並列実行の単位）。"""
    name, position, budget = task
    record: dict[str, object] = {
        "name": name,
        "sfen": format_sfen(SfenPosition(position, 1)),
        "depths": {},
    }
    for depth in DEPTHS:
        entry: dict[str, object] = {}
        results = {}
        for ordering in (False, True):
            operations = shogi.make_operations(
                position.side_to_move,
                evaluation="lv1",
                move_ordering=ordering,
            )
            times = []
            result = None
            for _ in range(REPEATS[depth]):
                started = time.perf_counter()
                result = alpha_beta.search(position, depth, operations)
                times.append(time.perf_counter() - started)
            results[ordering] = result
            entry["ordered" if ordering else "plain"] = {
                "visited_nodes": result.visited_nodes,
                "seconds_median": round(statistics.median(times), 3),
                "seconds_runs": [round(value, 3) for value in times],
                "score": list(result.score),
            }
        entry["score_match"] = results[False].score == results[True].score
        entry["best_move_changed"] = results[False].move != results[True].move
        record["depths"][str(depth)] = entry
    timed: dict[str, object] = {}
    for ordering in (False, True):
        operations = shogi.make_controlled_operations(
            position.side_to_move,
            evaluation="lv1",
            move_ordering=ordering,
        )
        started = time.perf_counter()
        result = iterative_deepening.search_controlled(
            position,
            4,
            operations,
            SearchControl(budget, time.monotonic_ns()),
        )
        timed["ordered" if ordering else "plain"] = {
            "completed_depth": (
                None if result.last_completed is None else result.last_completed.depth
            ),
            "used_evaluated_partial": result.used_evaluated_partial,
            "completion": result.completion.name,
            "seconds": round(time.perf_counter() - started, 3),
        }
    record["timed"] = timed
    return record


def main() -> int:
    """固定局面測定を実行し、結果をJSONへ保存して要約を表示する操作。

    戻り値: スコア不一致があれば1、なければ0。
    副作用: 探索を実行し、結果をOUTPUT_PATHへ局面ごとに保存する。
    既存の保存分は局面名で再利用し、未完了の局面だけ測定する。
    """
    budget = calculate_search_budget(60_000, 10_000, load_time_management_config())
    positions = _positions()
    done: dict[str, dict[str, object]] = {}
    if OUTPUT_PATH.exists():
        saved = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
        for record in saved.get("positions", []):
            if "timed" in record and len(record.get("depths", {})) == len(DEPTHS):
                done[record["name"]] = record
    pending = [
        (name, position, budget) for name, position in positions if name not in done
    ]
    print(f"測定済み{len(done)}局面、残り{len(pending)}局面", flush=True)

    def save() -> None:
        records = [done[name] for name, _ in positions if name in done]
        OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_PATH.write_text(
            json.dumps(
                {
                    "budget_ms": {
                        "target": budget.target_ms,
                        "maximum": budget.maximum_ms,
                    },
                    "positions": records,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    if pending:
        with ProcessPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(_measure_position, task) for task in pending]
            for future in as_completed(futures):
                record = future.result()
                done[record["name"]] = record
                save()
                for depth in DEPTHS:
                    entry = record["depths"][str(depth)]
                    print(
                        f"{record['name']} depth{depth}: "
                        f"plain nodes={entry['plain']['visited_nodes']} "
                        f"{entry['plain']['seconds_median']}s / "
                        f"ordered nodes={entry['ordered']['visited_nodes']} "
                        f"{entry['ordered']['seconds_median']}s "
                        f"score_match={entry['score_match']}",
                        flush=True,
                    )
                print(f"{record['name']} timed: {record['timed']}", flush=True)

    records = [done[name] for name, _ in positions]
    score_mismatches = sum(
        1
        for record in records
        for depth in DEPTHS
        if not record["depths"][str(depth)]["score_match"]
    )
    best_move_changes = sum(
        1
        for record in records
        for depth in DEPTHS
        if record["depths"][str(depth)]["best_move_changed"]
    )
    totals: dict[str, object] = {}
    for depth in DEPTHS:
        totals[str(depth)] = {
            key: {
                "visited_nodes": sum(
                    record["depths"][str(depth)][key]["visited_nodes"]
                    for record in records
                ),
                "seconds_median_sum": round(
                    sum(
                        record["depths"][str(depth)][key]["seconds_median"]
                        for record in records
                    ),
                    3,
                ),
            }
            for key in ("plain", "ordered")
        }
    summary = {
        "budget_ms": {"target": budget.target_ms, "maximum": budget.maximum_ms},
        "positions": records,
        "totals": totals,
        "score_mismatches": score_mismatches,
        "best_move_changes": best_move_changes,
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "totals": totals,
                "score_mismatches": score_mismatches,
                "best_move_changes": best_move_changes,
            },
            ensure_ascii=False,
        )
    )
    return 1 if score_mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
