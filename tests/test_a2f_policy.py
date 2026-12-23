"""A2+F候補方式（Fast基盤＋深さ3剪定禁止＋応手再利用）のテスト。"""

import random
import unittest
from fractions import Fraction

from kaname_shogi import game_search, usi_engine
from kaname_shogi.model import Side
from kaname_shogi.movegen import MoveSelectionPolicy, legal_moves
from kaname_shogi.search import alpha_beta, iterative_deepening, shogi
from kaname_shogi.search.contracts import NodeInspection, SearchOperations
from kaname_shogi.search.diagnostics import SearchCounters
from kaname_shogi.sfen import parse_sfen
from kaname_shogi.time_management import TimeManagementConfig

A2F = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F
FAST = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST
NMP = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_NMP
POSITION_SFEN = "8k/9/4g4/4p4/4RS3/9/9/9/K8 b - 1"


def _operations(null_move=True):
    """根A→B（最小、静的評価-400）→葉の人工木。Bで剪定が起きる形。"""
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
    evaluations = {"A": (0, 0), "B": (0, -400), "B'": (0, -400)}

    def inspect(node):
        moves, maximizing, terminal = tree[node]
        return NodeInspection(moves, maximizing, terminal)

    return SearchOperations(
        inspect,
        lambda node, move: advance_map[(node, move)],
        lambda node: evaluations[node],
        null_move=(lambda node: "B'" if node == "B" else None) if null_move else None,
    )


class A2CoreTests(unittest.TestCase):
    def test_a2_forbids_null_at_remaining_two(self):
        """A2有効時は残り深さ2で剪定せず、NMPなしと訪問数が一致する。

        why: 深さ3反復で好手を見逃す剪定を止めるのがA2の仕様であり、
        禁止が効かないと診断と別物になるため。
        """
        counters = SearchCounters()
        a2 = alpha_beta.search(
            "A",
            3,
            _operations(True),
            forbid_null_remaining_two=True,
            counters=counters,
            iteration_depth=3,
        )
        without = alpha_beta.search("A", 3, _operations(False))
        self.assertEqual(a2.move, without.move)
        self.assertEqual(a2.score, without.score)
        self.assertEqual(a2.visited_nodes, without.visited_nodes)
        self.assertEqual(counters.nmp_attempts, {})

    def test_a2_allows_null_at_depth_four(self):
        """深さ4反復では現行NMPどおり剪定し、試行を記録する。

        why: A2は深さ4でのみ現行NMPを使う仕様であり、深さ4まで
        禁止すると速度利益が消えるため。
        """
        counters = SearchCounters()
        result = alpha_beta.search(
            "A",
            4,
            _operations(True),
            forbid_null_remaining_two=False,
            counters=counters,
            iteration_depth=4,
        )
        without = alpha_beta.search("A", 4, _operations(False))
        self.assertLess(result.visited_nodes, without.visited_nodes)
        self.assertTrue(counters.nmp_attempts)
        for (
            iteration,
            _maximizing,
            remaining,
        ), counts in counters.nmp_attempts.items():
            self.assertEqual(iteration, 4)
            self.assertIn(remaining, (2, 3))
            self.assertEqual(counts["attempts"], counts["success"] + counts["fail"])


class ResponseReuseTests(unittest.TestCase):
    def test_response_map_reorders_root_child_only(self):
        """保存応手は根直下で先頭へ移り、評価値と選択手は変わらない。

        why: Fは並び替えのみで固定深さの値を変えないことが
        等価性確認の前提になるため。
        """
        counters = SearchCounters()
        collected = {}
        base = alpha_beta.search(
            "A",
            3,
            _operations(False),
            counters=counters,
            collect_responses=collected,
        )
        self.assertEqual(collected.get("to_b"), "b1")
        counters2 = SearchCounters()
        reused = alpha_beta.search(
            "A",
            3,
            _operations(False),
            response_map={"to_b": "b3", "to_c": "missing"},
            counters=counters2,
        )
        self.assertEqual(reused.score, base.score)
        self.assertEqual(reused.move, base.move)
        self.assertEqual(counters2.f_applications, 1)

    def test_illegal_saved_response_is_ignored(self):
        """保存応手が合法手でなければ並びを変えず、適用回数にも数えない。

        why: 前回反復の応手が今回の局面で非合法な場合に例外や
        手の欠落を起こさない安全側の仕様のため。
        """
        counters = SearchCounters()
        result = alpha_beta.search(
            "A",
            3,
            _operations(False),
            response_map={"to_b": "not_a_move"},
            counters=counters,
        )
        base = alpha_beta.search("A", 3, _operations(False))
        self.assertEqual(result.visited_nodes, base.visited_nodes)
        self.assertEqual(counters.f_applications, 0)


class A2FEquivalenceTests(unittest.TestCase):
    """固定局面でA2+Fの等価性を確認する。"""

    def _position(self):
        return parse_sfen(POSITION_SFEN).position

    def _ops(self, nmp):
        return shogi.make_operations(
            Side.SENTE,
            evaluation="lv1",
            move_ordering=True,
            null_move_pruning=nmp,
            fast_movegen=True,
        )

    def test_depth3_a2_equals_no_nmp(self):
        """深さ3でA2（Fなし）はNMPなしと値・手・訪問数が一致する。

        why: 診断で深さ3の損失がゼロになった同一性が実装でも
        保たれることを固定するため。
        """
        position = self._position()
        a2 = alpha_beta.search(
            position, 3, self._ops(True), forbid_null_remaining_two=True
        )
        fast = alpha_beta.search(position, 3, self._ops(False))
        self.assertEqual(
            (a2.score, a2.move, a2.visited_nodes),
            (fast.score, fast.move, fast.visited_nodes),
        )

    def test_depth4_a2_equals_current_nmp(self):
        """深さ4でA2（Fなし）は現行NMPと値・手・訪問数が一致する。

        why: 深さ4でのみ現行NMPという仕様の裏付けになるため。
        """
        position = self._position()
        a2 = alpha_beta.search(
            position, 4, self._ops(True), forbid_null_remaining_two=False
        )
        nmp = alpha_beta.search(position, 4, self._ops(True))
        self.assertEqual(
            (a2.score, a2.move, a2.visited_nodes),
            (nmp.score, nmp.move, nmp.visited_nodes),
        )

    def test_iterative_a2f_matches_fast_at_depth3(self):
        """反復深化の深さ3記録はFastと値・手が一致する（F有効でも）。

        why: Fの並び替えが深さ3の結果を変えないことを、
        実経路の反復深化で確認するため。
        """
        position = self._position()
        a2f_records = list(
            iterative_deepening.search(
                position,
                3,
                self._ops(True),
                pruning=True,
                a2_null_move=True,
                reuse_root_responses=True,
            )
        )
        fast_records = list(
            iterative_deepening.search(position, 3, self._ops(False), pruning=True)
        )
        self.assertEqual(
            (a2f_records[-1].result.score, a2f_records[-1].result.move),
            (fast_records[-1].result.score, fast_records[-1].result.move),
        )


class A2FPolicyTests(unittest.TestCase):
    def test_a2f_policy_chooses_legal_move(self):
        """A2+F方式は合法手を返す。

        why: 方式追加の配線漏れで探索が落ちる誤りを検出するため。
        """
        position = parse_sfen(POSITION_SFEN).position
        move = game_search.choose_move(
            position, legal_moves(position), A2F, random.Random(1)
        )
        self.assertIn(move, legal_moves(position))

    def test_usi_difficulty_lists_a2f_after_nmp_and_default_fast(self):
        """USI DifficultyでA2+Fは候補としてNmpの直後、既定はFastのまま。

        why: 未測定候補を強さ順へ組み込まず、初期選択も変えない
        宣言どおりの置き方を固定するため。
        """
        outputs = []
        commands = iter(["usi"])

        def read():
            try:
                return next(commands)
            except StopIteration as error:
                raise EOFError from error

        usi_engine.run_usi_engine(
            read,
            outputs.append,
            time_config=TimeManagementConfig(20, Fraction(2), Fraction(3, 4), 2000),
        )
        option_line = next(
            line for line in outputs if line.startswith("option name Difficulty")
        )
        self.assertIn("default AlphaBeta4Lv1OrderedFast", option_line)
        self.assertIn(
            "var AlphaBeta4Lv1OrderedNmp var AlphaBeta4Lv1OrderedFastA2F "
            "var AlphaBeta2Lv1",
            option_line,
        )


if __name__ == "__main__":
    unittest.main()
