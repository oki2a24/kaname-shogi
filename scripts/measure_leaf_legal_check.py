"""案2e（葉の合法手有無確認）の等価性・速度診断の実行入口。

条件は docs/plans/2026-12-26-leaf-legal-check-diagnostic-predeclaration.md
どおりで、本スクリプトに固定する。結果を見てから条件を変えない。

局面は固定シードのランダム自己対局（seed 1〜25、ply 12〜96の8点、
合計200局面）。固定深さ3・時間無制限で基準と候補を各3回実行し、
所要時間は中央値を取る。並列実行はしない。結果は局面ごとに
data/leaf-legal-check/diagnostic.json へ逐次保存し、再実行時は
完了済み局面を読み飛ばして再開できる。
"""

from __future__ import annotations

import json
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kaname_shogi.movegen import is_in_check, legal_moves, position_after_move
from kaname_shogi.search import alpha_beta, shogi
from kaname_shogi.search.diagnostics import SearchCounters
from kaname_shogi.search_control import SearchControl
from kaname_shogi.sfen import SfenPosition, format_sfen, parse_sfen
from kaname_shogi.usi_move import format_usi_move

START_SFEN = "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1"
SEEDS = tuple(range(1, 26))
PLIES = (12, 24, 36, 48, 60, 72, 84, 96)
DEPTH = 3
REPEATS = 3
OUTPUT_PATH = Path("data/leaf-legal-check/diagnostic.json")


def _positions():
    """宣言どおりの200局面をseed昇順・ply昇順で返す操作。"""
    positions = []
    for seed in SEEDS:
        rng = random.Random(seed)
        position = parse_sfen(START_SFEN).position
        by_ply = {0: position}
        for ply in range(1, max(PLIES) + 1):
            moves = legal_moves(position)
            if not moves:
                break
            position = position_after_move(position, rng.choice(moves))
            by_ply[ply] = position
        for ply in PLIES:
            positions.append((seed, ply, by_ply[ply]))
    return positions


def _run(position, leaf_legal_check, counters=None):
    """時間無制限の固定深さ探索を一回実行し、結果と所要時間を返す操作。"""
    operations = shogi.make_controlled_operations(
        position.side_to_move,
        counters=counters,
        evaluation="lv1",
        move_ordering=True,
        leaf_legal_check=leaf_legal_check,
    )
    started = time.perf_counter()
    result = alpha_beta.search_controlled(
        position, DEPTH, operations, SearchControl(None, 0, now_ns=lambda: 0)
    )
    return result, time.perf_counter() - started


def _measure(index, seed, ply, position):
    """一局面の等価性と速度比を測る操作。不一致は記録して返す。"""
    record = {
        "index": index,
        "seed": seed,
        "ply": ply,
        "sfen": format_sfen(SfenPosition(position, ply + 1)),
        "root_in_check": is_in_check(position.board, position.side_to_move),
    }
    times = {False: [], True: []}
    results = {}
    counters = SearchCounters()
    for repeat in range(REPEATS):
        order = (False, True) if (index + repeat) % 2 == 0 else (True, False)
        for leaf_legal_check in order:
            result, elapsed = _run(
                position,
                leaf_legal_check,
                counters=counters if leaf_legal_check else None,
            )
            times[leaf_legal_check].append(elapsed)
            results[leaf_legal_check] = result
    baseline, candidate = results[False], results[True]
    record["baseline"] = {
        "score": list(baseline.score),
        "move": format_usi_move(baseline.move) if baseline.move else None,
        "visited_nodes": baseline.visited_nodes,
        "times": times[False],
        "median_seconds": statistics.median(times[False]),
    }
    record["candidate"] = {
        "score": list(candidate.score),
        "move": format_usi_move(candidate.move) if candidate.move else None,
        "visited_nodes": candidate.visited_nodes,
        "times": times[True],
        "median_seconds": statistics.median(times[True]),
        "leaf_checks": counters.leaf_checks,
        "leaf_terminals": counters.leaf_terminals,
    }
    record["equivalent"] = (
        baseline.score == candidate.score
        and baseline.move == candidate.move
        and baseline.visited_nodes == candidate.visited_nodes
    )
    record["speed_ratio"] = (
        record["baseline"]["median_seconds"] / record["candidate"]["median_seconds"]
    )
    return record


def _summary(records):
    """完了した局面の記録からゲート判定用の集計を作る操作。"""
    ratios = sorted(record["speed_ratio"] for record in records)
    in_check = [r for r in records if r["root_in_check"]]
    return {
        "positions": len(records),
        "equivalent": sum(1 for r in records if r["equivalent"]),
        "speed_ratio_median": statistics.median(ratios),
        "speed_ratio_lower_quartile": statistics.quantiles(ratios, n=4)[0],
        "speed_ratio_min": ratios[0],
        "speed_ratio_max": ratios[-1],
        "root_in_check_positions": len(in_check),
        "root_in_check_speed_ratio_median": (
            statistics.median([r["speed_ratio"] for r in in_check])
            if in_check
            else None
        ),
        "leaf_checks_total": sum(r["candidate"]["leaf_checks"] for r in records),
        "leaf_terminals_total": sum(
            r["candidate"]["leaf_terminals"] for r in records
        ),
    }


def main():
    """診断を実行し、逐次保存しながらゲート判定を表示する操作。"""
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    records = []
    if OUTPUT_PATH.exists():
        records = json.loads(OUTPUT_PATH.read_text())["records"]
    done = {record["index"] for record in records}
    positions = _positions()
    assert len(positions) == 200, len(positions)
    for index, (seed, ply, position) in enumerate(positions):
        if index in done:
            continue
        record = _measure(index, seed, ply, position)
        records.append(record)
        records.sort(key=lambda r: r["index"])
        OUTPUT_PATH.write_text(
            json.dumps(
                {"records": records, "summary": _summary(records)},
                ensure_ascii=False,
                indent=2,
            )
        )
        print(
            f"{len(records)}/200 seed={seed} ply={ply} "
            f"equivalent={record['equivalent']} ratio={record['speed_ratio']:.2f}",
            flush=True,
        )
        if not record["equivalent"]:
            print("等価性不一致のため停止する", flush=True)
            return 1
    summary = _summary(records)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    passed = (
        summary["equivalent"] == 200
        and summary["speed_ratio_median"] >= 2.0
        and summary["speed_ratio_lower_quartile"] >= 1.5
        and summary["leaf_checks_total"] > 0
    )
    print("ゲート通過" if passed else "ゲート不通過")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
