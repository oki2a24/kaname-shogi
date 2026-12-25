"""A2+Fマージン500候補方式のテスト。"""

import importlib.util
import json
import random
import tempfile
import unittest
from pathlib import Path

from kaname_shogi import game_search
from kaname_shogi.movegen import MoveSelectionPolicy, legal_moves
from kaname_shogi.search import alpha_beta, iterative_deepening
from kaname_shogi.search.contracts import NodeInspection, SearchOperations
from kaname_shogi.search.diagnostics import SearchCounters
from kaname_shogi.search_control import SearchControl
from kaname_shogi.sfen import parse_sfen

CANDIDATE = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F_MARGIN500
POSITION_SFEN = "8k/9/4g4/4p4/4RS3/9/9/9/K8 b - 1"

_SPEC = importlib.util.spec_from_file_location(
    "run_a2f_margin500_judgment",
    Path(__file__).parent.parent / "scripts" / "run_a2f_margin500_judgment.py",
)
assert _SPEC is not None and _SPEC.loader is not None
runner = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(runner)


def _operations(static_b, null_move=True):
    """根A→B（最小、静的評価static_b）→葉の人工木。Bで剪定判定が起きる形。"""
    tree = {
        "A": (("to_c", "to_b"), True, None),
        "B": (("b1", "b2", "b3"), False, None),
        "C": ((), True, (0, 0)),
        "B'": (("p1",), True, None),
        "leaf_b": ((), True, (0, 500)),
        "leaf_p": ((), False, (0, -50)),
    }
    advance_map = {
        ("A", "to_c"): "C",
        ("A", "to_b"): "B",
        ("B", "b1"): "leaf_b",
        ("B", "b2"): "leaf_b",
        ("B", "b3"): "leaf_b",
        ("B'", "p1"): "leaf_p",
    }
    evaluations = {"A": (0, 0), "B": (0, static_b), "B'": (0, static_b)}

    def inspect(node):
        moves, maximizing, terminal = tree[node]
        return NodeInspection(moves, maximizing, terminal)

    return SearchOperations(
        inspect,
        lambda node, move: advance_map[(node, move)],
        lambda node: evaluations[node],
        null_move=(lambda node: "B'" if node == "B" else None) if null_move else None,
    )


class Margin500CoreTests(unittest.TestCase):
    def test_excess_below_500_does_not_prune_at_remaining_two(self):
        """境界超過400ではマージン500の残り深さ2剪定は発動しない。

        why: マージン300では切っていた帯を切らないことが
        今回の候補の変更点そのものであるため。
        """
        counters = SearchCounters()
        result = alpha_beta.search(
            "A",
            3,
            _operations(-400),
            null_remaining_two_margin=500,
            counters=counters,
            iteration_depth=4,
        )
        without = alpha_beta.search("A", 3, _operations(-400, null_move=False))
        self.assertEqual(result.visited_nodes, without.visited_nodes)
        self.assertEqual(counters.nmp_attempts, {})
        self.assertEqual(counters.nmp_remaining_two_suppressed_300_499, 1)
        self.assertIsNone(counters.nmp_remaining_two_min_excess)

    def test_excess_at_500_prunes_at_remaining_two(self):
        """境界超過500ではマージン500の残り深さ2剪定が発動する。

        why: 境界値ちょうどで発動する宣言（500以上）を固定し、
        安全側へ寄せすぎて速度利益を消さないため。
        """
        counters = SearchCounters()
        result = alpha_beta.search(
            "A",
            3,
            _operations(-500),
            null_remaining_two_margin=500,
            counters=counters,
            iteration_depth=4,
        )
        without = alpha_beta.search("A", 3, _operations(-500, null_move=False))
        self.assertLess(result.visited_nodes, without.visited_nodes)
        self.assertTrue(counters.nmp_attempts)
        self.assertEqual(counters.nmp_remaining_two_min_excess, 500)
        self.assertEqual(counters.nmp_remaining_two_suppressed_300_499, 0)

    def test_default_margin_keeps_existing_300_behavior(self):
        """既定マージンは300のままで、境界超過400では剪定する。

        why: 既存のOrderedNmpとA2+Fマージン300方式を
        今回の候補追加で変えないため。
        """
        counters = SearchCounters()
        result = alpha_beta.search(
            "A", 3, _operations(-400), counters=counters, iteration_depth=4
        )
        without = alpha_beta.search("A", 3, _operations(-400, null_move=False))
        self.assertLess(result.visited_nodes, without.visited_nodes)
        self.assertEqual(counters.nmp_remaining_two_min_excess, 400)

    def test_a2_blocks_remaining_two_in_depth3_iteration(self):
        """深さ3反復では境界超過500でも残り深さ2剪定は発動しない。

        why: A2の禁止がマージン500でも優先されることが
        候補構成の前提であるため。
        """
        counters = SearchCounters()
        records = list(
            iterative_deepening.search(
                "A",
                3,
                _operations(-500),
                pruning=True,
                a2_null_move=True,
                reuse_root_responses=True,
                null_remaining_two_margin=500,
                counters=counters,
            )
        )
        self.assertEqual(len(records), 3)
        self.assertEqual(counters.nmp_attempts, {})


class Margin500PolicyTests(unittest.TestCase):
    def test_candidate_policy_reaches_search_controlled_with_counters(self):
        """候補方式は実対局経路で合法手を返し、カウンタを記録する。

        why: 2026-12-23の配線漏れのように、候補条件が探索本体へ
        届かないまま対局判定へ進む誤りを検出するため。
        """
        position = parse_sfen(POSITION_SFEN).position
        result = game_search.search_move_detailed(
            position, CANDIDATE, random.Random(1), SearchControl(None, 0)
        )
        self.assertIn(result.response.move, legal_moves(position))
        self.assertIsNotNone(result.search_counters)
        counters = result.search_counters or {}
        self.assertIn("nmp_attempts", counters)
        self.assertIn("f_applications", counters)
        self.assertIn("nmp_remaining_two_min_excess", counters)
        self.assertIn("nmp_remaining_two_suppressed_300_499", counters)
        for key in counters["nmp_attempts"]:
            self.assertFalse(key.startswith("iter3_") and key.endswith("_rem2"))


class Margin500RunnerTests(unittest.TestCase):
    def test_declared_conditions_are_fixed(self):
        """対局条件の定数が宣言どおり固定されている。

        why: 選別・本判定のseed・時計・並列数・上限局数が
        結果を見てから変わらないようにするため。
        """
        self.assertEqual(runner.CANDIDATE, CANDIDATE)
        self.assertEqual(runner.WORKERS, 8)
        self.assertEqual(runner.SCREENING_SEED_BASE, 2026123800)
        self.assertEqual(runner.MAIN_SEED_BASE, 2026123900)
        self.assertEqual(runner.SCREENING_CLOCK.initial_time_ms, 0)
        self.assertEqual(runner.SCREENING_CLOCK.byoyomi_ms, 5_000)
        self.assertEqual(runner.MAIN_CLOCK.initial_time_ms, 60_000)
        self.assertEqual(runner.MAIN_CLOCK.byoyomi_ms, 10_000)
        self.assertEqual(runner.MAIN_GAMES, 160)

    def test_final_decision_bands(self):
        """上限到達時は55%以上で通過、50%以下で棄却、間は未判定。

        why: 宣言の判定基準を、既存の55%未満一律不採用と
        取り違えないため。
        """
        self.assertEqual(
            runner.final_decision(wins=88, draws=0, losses=72, cap_reached=True),
            "adopt-a2f-margin500-bundle",
        )
        self.assertEqual(
            runner.final_decision(wins=80, draws=0, losses=80, cap_reached=True),
            "reject-a2f-margin500",
        )
        self.assertEqual(
            runner.final_decision(wins=84, draws=0, losses=76, cap_reached=True),
            "undecided-a2f-margin500",
        )
        self.assertEqual(
            runner.final_decision(wins=70, draws=0, losses=10, cap_reached=False),
            "adopt-a2f-margin500-bundle",
        )
        self.assertEqual(
            runner.final_decision(wins=10, draws=0, losses=70, cap_reached=False),
            "reject-a2f-margin500",
        )

    def test_screening_gate_checks_score_invalid_and_counters(self):
        """選別ゲートは得点率・無効局・カウンタ異常で止める。

        why: 候補が発火していない、または明らかに弱い実行を
        本判定へ進めない宣言の停止条件を固定するため。
        """
        rows = [
            {
                "candidate_f_applications": 3,
                "candidate_nmp_attempts": {
                    "iter4_own_rem2": {"attempts": 2, "success": 2, "fail": 0}
                },
                "candidate_nmp_remaining_two_min_excess": 500,
                "candidate_nmp_remaining_two_suppressed_300_499": 1,
            }
        ]
        with tempfile.NamedTemporaryFile(
            "w", suffix=".jsonl", delete=False, encoding="utf-8"
        ) as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")
            path = Path(f.name)
        ok = {"games": 20, "wins": 9, "draws": 2, "losses": 9, "invalid": 0}
        self.assertIsNone(runner.screening_stop_reason(ok, path))
        low = {"games": 20, "wins": 5, "draws": 2, "losses": 13, "invalid": 0}
        self.assertEqual(runner.screening_stop_reason(low, path), "screening-low-score")
        invalid = {"games": 20, "wins": 9, "draws": 2, "losses": 7, "invalid": 2}
        self.assertEqual(
            runner.screening_stop_reason(invalid, path), "screening-invalid"
        )


if __name__ == "__main__":
    unittest.main()
