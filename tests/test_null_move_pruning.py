"""ヌルムーブ剪定（パス剪定）のテスト。"""

import random
import unittest
from fractions import Fraction
from unittest.mock import patch

from kaname_shogi import game_search, usi_engine
from kaname_shogi.model import Side, create_initial_position
from kaname_shogi.movegen import MoveSelectionPolicy, legal_moves
from kaname_shogi.search import alpha_beta, shogi
from kaname_shogi.search.contracts import NodeInspection, SearchOperations
from kaname_shogi.sfen import parse_sfen
from kaname_shogi.time_management import TimeManagementConfig


def _synthetic_operations(null_move=True, static_b=-400):
    """根A（最大）→B（最小、静的評価が境界以下）→葉、の人工木。

    Bの静的評価は既定-400で、根の先行候補が作る下限0を300以上下回る。
    パス後の局面B'（最大）の手は評価-50の葉だけなので、
    パスしても境界を破れず、Bは剪定されるはずである。
    """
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

    def advance(node, move):
        return advance_map[(node, move)]

    def evaluate(node):
        return evaluations[node]

    def null(node):
        return "B'" if node == "B" else None

    return SearchOperations(
        inspect, advance, evaluate, null_move=null if null_move else None
    )


class NullMovePruningCoreTests(unittest.TestCase):
    def test_null_move_prunes_node_beyond_bound(self):
        """パスしても境界を破れない枝は、実手を全部読まずに切られる。

        why: ヌルムーブ剪定の本体が働かず、通常探索と同じ訪問数に
        なる誤りを検出するため。
        """
        with_null = alpha_beta.search("A", 4, _synthetic_operations(True))
        without = alpha_beta.search("A", 4, _synthetic_operations(False))
        self.assertEqual(with_null.move, "to_c")
        self.assertLess(with_null.visited_nodes, without.visited_nodes)

    def test_null_move_prunes_at_remaining_depth_two(self):
        """残り深さ2でも剪定が発動する（深さ3の反復で効く）。

        why: 残り深さ3以上では、完了する深さ3の反復で剪定が
        一度も効かず、利益が出ない誤りを検出するため。
        """
        with_null = alpha_beta.search("A", 3, _synthetic_operations(True))
        without = alpha_beta.search("A", 3, _synthetic_operations(False))
        self.assertEqual(with_null.move, "to_c")
        self.assertLess(with_null.visited_nodes, without.visited_nodes)

    def test_no_pruning_within_margin_at_remaining_depth_two(self):
        """残り深さ2では境界との差が300未満なら切断しない。

        why: パス後の確認が静的評価だけになる残り深さ2で、
        境界付近の誤切断が根の手を歪める誤りを検出するため。
        """
        result = alpha_beta.search("A", 3, _synthetic_operations(True, static_b=-100))
        self.assertEqual(result.move, "to_b")

    def test_pruning_at_exactly_margin_300(self):
        """残り深さ2でも境界との差がちょうど300なら切断する。

        why: マージンの境界条件がずれ、宣言した300ちょうどを
        含まない誤りを検出するため。
        """
        with_null = alpha_beta.search(
            "A", 3, _synthetic_operations(True, static_b=-300)
        )
        without = alpha_beta.search("A", 3, _synthetic_operations(False, static_b=-300))
        self.assertEqual(with_null.move, "to_c")
        self.assertLess(with_null.visited_nodes, without.visited_nodes)

    def test_no_margin_at_remaining_depth_three(self):
        """残り深さ3以上ではマージンなしで従来どおり切断する。

        why: マージンを全深さに付けると、パス後の応手確認が
        成立する深さまで節約を失う誤りを検出するため。
        """
        with_null = alpha_beta.search(
            "A", 4, _synthetic_operations(True, static_b=-100)
        )
        without = alpha_beta.search("A", 4, _synthetic_operations(False, static_b=-100))
        self.assertEqual(with_null.move, "to_c")
        self.assertLess(with_null.visited_nodes, without.visited_nodes)

    def test_no_pruning_when_pass_recovers(self):
        """パス後に境界を破れるなら剪定せず実手を読む。

        why: パス後の応手で形勢が戻る局面まで切ってしまうと、
        良い手を見落とす誤りを検出するため。
        """
        operations = _synthetic_operations(True)
        # パス後の葉を+500に変えると、Bは下限0を超え得る。
        base_inspect = operations.inspect

        def inspect(node):
            if node == "leaf_p":
                return NodeInspection((), False, (0, 500))
            return base_inspect(node)

        operations = SearchOperations(
            inspect,
            operations.advance,
            operations.evaluate,
            null_move=operations.null_move,
        )
        result = alpha_beta.search("A", 4, operations)
        self.assertEqual(result.move, "to_b")


class NullMoveShogiTests(unittest.TestCase):
    def test_null_move_position_flips_side_and_keeps_board(self):
        """パス局面は手番だけが入れ替わり、元局面は変わらない。

        why: 盤面や持ち駒まで変えてしまうと、パスしたはずの局面が
        別局面になり剪定判断が壊れるため。
        """
        position = create_initial_position()
        passed = shogi._null_move_position(position)
        self.assertIsNotNone(passed)
        self.assertEqual(passed.side_to_move, Side.GOTE)
        self.assertEqual(position.side_to_move, Side.SENTE)

    def test_null_move_position_none_when_in_check(self):
        """王手されている局面ではパス局面を作らない。

        why: 王手回避が必須の局面でパスを許すと、詰みや大損を
        見逃して剪定する誤りを検出するため。
        """
        # 後手飛が先手玉に王手をかけている局面（先手番）。
        position = parse_sfen("8k/9/9/9/9/9/9/4r4/4K4 b - 1").position
        self.assertIsNone(shogi._null_move_position(position))

    def test_nmp_reduces_nodes_on_fixed_position(self):
        """固定局面でNMP方式は並び替え方式より訪問数が少ない。

        why: 配線だけして剪定が一度も起きない状態を検出するため。
        """
        position = parse_sfen("8k/9/4g4/4p4/4RS3/9/9/9/K8 b - 1").position
        ordered = alpha_beta.search(
            position,
            4,
            shogi.make_operations(Side.SENTE, evaluation="lv1", move_ordering=True),
        )
        nmp = alpha_beta.search(
            position,
            4,
            shogi.make_operations(
                Side.SENTE,
                evaluation="lv1",
                move_ordering=True,
                null_move_pruning=True,
            ),
        )
        self.assertLess(nmp.visited_nodes, ordered.visited_nodes)
        self.assertIn(nmp.move, legal_moves(position))


class NmpPolicyTests(unittest.TestCase):
    def test_nmp_policy_wiring(self):
        """新方式は深さ4・Lv1評価・並び替え・NMPありで探索する。

        why: 方式名だけ追加して配線が欠けると、並び替え方式との
        差が測れなくなるため。
        """
        position = parse_sfen("8k/9/4g4/4p4/4RS3/9/9/9/K8 b - 1").position
        with patch.object(
            game_search.shogi,
            "make_operations",
            wraps=game_search.shogi.make_operations,
        ) as make_operations:
            move = game_search.choose_move(
                position,
                legal_moves(position),
                MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_NMP,
                random.Random(1),
            )
        make_operations.assert_called_once_with(
            Side.SENTE,
            evaluation="lv1",
            move_ordering=True,
            null_move_pruning=True,
            fast_movegen=True,
        )
        self.assertIn(move, legal_moves(position))

    def test_usi_difficulty_lists_nmp_after_lv1(self):
        """USI Difficultyで候補方式はAlphaBeta4Lv1の直後に並ぶ。

        why: Fast最上位への並び替えに候補のOrderedNmpが巻き込まれ、
        強さ順に組み込まれたように見える誤りを検出するため。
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
        self.assertIn(
            "var AlphaBeta4Lv1OrderedFast var AlphaBeta4Lv1Ordered "
            "var AlphaBeta4Lv1 var AlphaBeta4Lv1OrderedNmp "
            "var AlphaBeta4Lv1OrderedFastA2F var AlphaBeta2Lv1",
            option_line,
        )


if __name__ == "__main__":
    unittest.main()
