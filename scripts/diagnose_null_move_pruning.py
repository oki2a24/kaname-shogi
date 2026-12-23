"""ヌルムーブ剪定の事前診断（宣言は declaration.md）。

通常探索中に「現行条件なら切断したはずのノード」を記録し、誤切断率と
節約ノード数を測る。候補B（確認付き切断）とマージン案の実探索も行う。
探索条件は現行方式（Lv1評価、手の並び替え、深さ3）に合わせる。
"""

from __future__ import annotations

import json
import random
import sys
import time
from pathlib import Path

from kaname_shogi.lv1_evaluation import evaluate_lv1
from kaname_shogi.model import BasicPieceType, Side, create_initial_position
from kaname_shogi.movegen import is_in_check, legal_moves, position_after_move
from kaname_shogi.search.shogi import order_moves
from kaname_shogi.sfen import SfenPosition, format_sfen, parse_sfen

MATE = 1_000_000
INF = 10**9
MARGINS = [100, 200, 300, 500, 800]


def margin_stats(events, margin):
    """マージン以上で残る切断だけの集計を返す。"""
    kept = [e for e in events if e["diff"] >= margin]
    cuts = len(kept)
    mis = sum(1 for e in kept if e["mis_cut"])
    return {
        "cuts": cuts,
        "mis_cuts": mis,
        "mis_rate": mis / cuts if cuts else 0.0,
        "saved_nodes": sum(e["saved_nodes"] for e in kept),
    }


def select_margin(events, margins):
    """誤切断率5%以下かつ節約保持率50%以上を満たす最小マージンを返す。"""
    total_saved = sum(e["saved_nodes"] for e in events)
    for margin in margins:
        stats = margin_stats(events, margin)
        if stats["cuts"] and stats["mis_rate"] <= 0.05:
            if total_saved and stats["saved_nodes"] / total_saved >= 0.5:
                return margin
    return None


class Search:
    """現行探索条件を再現する診断用探索。

    mode: "reference"（切断記録のみ）、"confirm"（候補B）、
    "margin:<値>"（残り深さ2にマージン）、"current"（現行緩和版）。
    """

    def __init__(self, perspective, mode, verify=False):
        self.verify = verify
        self.perspective = perspective
        self.mode = mode
        self.nodes = 0
        self.events = []
        self.cuts = 0
        self.mis_cuts = 0
        self.saved_nodes = 0

    def run(self, position, depth):
        value, move = self.visit(
            position, depth, -INF, INF, root=True, allow_null=True, inside_cut=False
        )
        return value, move

    def _features(self, position):
        opponent = Side.GOTE if position.side_to_move is Side.SENTE else Side.SENTE
        hand = position.sente_hand if opponent is Side.SENTE else position.gote_hand
        counts = {
            t.name: hand.count(t)
            for t in BasicPieceType
            if t is not BasicPieceType.KING
        }
        # 相手がパス後に王手できるか
        passed = position.copy()
        passed.side_to_move = opponent
        can_check = False
        for move in legal_moves(passed):
            nxt = position_after_move(passed, move)
            if is_in_check(nxt.board, position.side_to_move):
                can_check = True
                break
        return {
            "opp_hand": counts,
            "opp_major": counts["ROOK"] + counts["BISHOP"],
            "opp_gold_silver": counts["GOLD"] + counts["SILVER"],
            "opp_can_check": can_check,
        }

    def visit(
        self,
        position,
        remaining,
        alpha,
        beta,
        root=False,
        allow_null=True,
        inside_cut=False,
    ):
        self.nodes += 1
        start_nodes = self.nodes
        maximizing = position.side_to_move == self.perspective
        if remaining == 0:
            # 診断近似：末端は合法手生成をせず静的評価のみ（宣言追記参照）
            return evaluate_lv1(position, self.perspective), None
        moves = legal_moves(position)
        if not moves:
            if is_in_check(position.board, position.side_to_move):
                return (-MATE if maximizing else MATE), None
            return evaluate_lv1(position, self.perspective), None
        moves = order_moves(position, moves)

        # ヌルムーブ剪定条件（現行 core.py と同じ）
        bound = beta if maximizing else alpha
        if (
            allow_null
            and not root
            and remaining >= 2
            and abs(bound) < MATE // 2
            and not is_in_check(position.board, position.side_to_move)
        ):
            static = evaluate_lv1(position, self.perspective)
            beyond = static >= bound if maximizing else static <= bound
            if beyond:
                diff = static - bound if maximizing else bound - static
                if self.mode == "reference":
                    if not inside_cut:
                        event = {
                            "remaining": remaining,
                            "diff": diff,
                            "legal_moves": len(moves),
                            **self._features(position),
                        }
                        value, move = self._expand(
                            position,
                            moves,
                            remaining,
                            alpha,
                            beta,
                            maximizing,
                            root,
                            inside_cut=True,
                        )
                        event["mis_cut"] = (
                            value < bound if maximizing else value > bound
                        )
                        event["saved_nodes"] = self.nodes - start_nodes
                        self.events.append(event)
                        return value, move
                else:
                    margin = 0
                    if self.mode.startswith("margin:"):
                        margin = int(self.mode.split(":")[1]) if remaining == 2 else 0
                    if diff >= margin:
                        passed = position.copy()
                        passed.side_to_move = (
                            Side.GOTE
                            if position.side_to_move is Side.SENTE
                            else Side.SENTE
                        )
                        if self.mode == "confirm" and remaining == 2:
                            null_depth = 1
                        else:
                            null_depth = remaining - 2
                        if maximizing:
                            null_alpha, null_beta = bound - 1, bound
                        else:
                            null_alpha, null_beta = bound, bound + 1
                        null_value, _ = self.visit(
                            passed, null_depth, null_alpha, null_beta, allow_null=False
                        )
                        cut = null_value >= bound if maximizing else null_value <= bound
                        if cut:
                            self.cuts += 1
                            if self.verify:
                                # 検証：通常探索で誤切断か確認する（ノード数には含めない）
                                verify = Search(self.perspective, "reference")
                                true_value, _ = verify.visit(
                                    position, remaining, alpha, beta, allow_null=False
                                )
                                self.saved_nodes += verify.nodes - 1
                                if (
                                    (true_value < bound)
                                    if maximizing
                                    else (true_value > bound)
                                ):
                                    self.mis_cuts += 1
                            return bound, None
        return self._expand(
            position, moves, remaining, alpha, beta, maximizing, root, inside_cut
        )

    def _expand(
        self, position, moves, remaining, alpha, beta, maximizing, root, inside_cut
    ):
        best = -INF if maximizing else INF
        selected = None
        for move in moves:
            child = position_after_move(position, move)
            value, _ = self.visit(
                child, remaining - 1, alpha, beta, inside_cut=inside_cut
            )
            if (value > best) if maximizing else (value < best):
                best, selected = value, move
            if maximizing:
                alpha = max(alpha, best)
            else:
                beta = min(beta, best)
            if alpha >= beta:
                break
        return best, selected


def generate_positions():
    """自己対局（深さ1貪欲+εランダム）で診断局面24個を生成する。"""
    positions = []
    seed = 20261220
    while len(positions) < 24:
        rng = random.Random(seed)
        seed += 1
        position = create_initial_position()
        sampled = []
        for ply in range(1, 73):
            moves = legal_moves(position)
            if not moves:
                break
            if rng.random() < 0.25:
                move = rng.choice(moves)
            else:
                scored = []
                for candidate in moves:
                    child = position_after_move(position, candidate)
                    scored.append(
                        (evaluate_lv1(child, position.side_to_move), candidate)
                    )
                best = max(score for score, _ in scored)
                move = rng.choice([c for s, c in scored if s == best])
            position = position_after_move(position, move)
            if ply in (36, 54, 72):
                sampled.append(format_sfen(SfenPosition(position.copy(), ply + 1)))
        if len(sampled) == 3:
            positions.extend(sampled)
    return positions[:24]


def diagnose_one(index, sfen):
    position = parse_sfen(sfen).position
    perspective = position.side_to_move
    result = {"index": index, "sfen": sfen}
    for mode in ("reference", "current", "confirm") + tuple(
        f"margin:{m}" for m in MARGINS
    ):
        search = Search(perspective, mode, verify=(mode == "confirm"))
        started = time.time()
        value, move = search.run(position, 3)
        result[mode] = {
            "value": value,
            "move": repr(move),
            "nodes": search.nodes,
            "seconds": round(time.time() - started, 1),
            "cuts": search.cuts,
            "mis_cuts": search.mis_cuts,
            "saved_nodes": search.saved_nodes,
        }
        if mode == "reference":
            result["events"] = search.events
    return result


def main():
    data_dir = Path(__file__).parent.parent / "data" / "null-move-pruning-diagnosis"
    data_dir.mkdir(parents=True, exist_ok=True)
    out_path = data_dir / "results.jsonl"
    positions_path = data_dir / "positions.json"
    if positions_path.exists():
        positions = json.loads(positions_path.read_text())
    else:
        positions = generate_positions()
        positions_path.write_text(json.dumps(positions, ensure_ascii=False, indent=1))
    done = set()
    if out_path.exists():
        for line in out_path.read_text().splitlines():
            if line.strip():
                done.add(json.loads(line)["index"])
    shard = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    shards = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    for index, sfen in enumerate(positions):
        if index % shards != shard or index in done:
            continue
        result = diagnose_one(index, sfen)
        with out_path.open("a") as handle:
            handle.write(json.dumps(result, ensure_ascii=False) + "\n")
        print(index, result["reference"]["nodes"], len(result["events"]), flush=True)


if __name__ == "__main__":
    main()
