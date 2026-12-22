"""手の並び替え（駒取り・成り優先）の契約を確認する。"""

import random
import time
import unittest
from collections import Counter
from fractions import Fraction
from unittest.mock import patch

from kaname_shogi import cli, game_search, usi_engine
from kaname_shogi.model import (
    BasicPieceType,
    Board,
    Piece,
    PieceType,
    Position,
    Side,
    Square,
    create_initial_position,
)
from kaname_shogi.move import BoardMove, DropMove
from kaname_shogi.movegen import (
    MoveSelectionPolicy,
    SearchCompletion,
    SearchResult,
    legal_moves,
)
from kaname_shogi.search import shogi
from kaname_shogi.search_control import SearchControl
from kaname_shogi.sfen import SfenPosition, format_sfen, parse_sfen
from kaname_shogi.time_management import SearchBudget, TimeManagementConfig


def _position(placements):
    """指定した配置だけを持つ先手番の局面を作るテスト用操作。"""
    board = Board()
    for square, piece in placements.items():
        board.set_piece(square, piece)
    return Position(board, Side.SENTE)


def _sente(piece_type):
    return Piece(piece_type, Side.SENTE)


def _gote(piece_type):
    return Piece(piece_type, Side.GOTE)


class MoveOrderingTests(unittest.TestCase):
    def test_capture_of_more_valuable_piece_comes_first(self):
        """高価値の駒を取る手が、低価値の駒を取る手より先に来る。

        why: MVV（取る駒の価値降順）が逆向きだと、枝刈りの効く
        良い取り手が後回しになる誤りを検出するため。
        """
        position = _position(
            {
                Square(9, 9): _sente(PieceType.KING),
                Square(1, 1): _gote(PieceType.KING),
                Square(5, 5): _sente(PieceType.PAWN),
                Square(5, 4): _gote(PieceType.PAWN),
                Square(6, 5): _sente(PieceType.PAWN),
                Square(6, 4): _gote(PieceType.GOLD),
            }
        )
        pawn_capture = BoardMove(Square(5, 5), Square(5, 4), False)
        gold_capture = BoardMove(Square(6, 5), Square(6, 4), False)
        ordered = shogi.order_moves(position, (pawn_capture, gold_capture))
        self.assertEqual(ordered, (gold_capture, pawn_capture))

    def test_cheaper_attacker_comes_first_for_same_victim(self):
        """同じ駒を取るなら、安い駒で取る手が先に来る。

        why: LVA（取る側の価値昇順）が欠けると、飛車で取る手が
        歩で取る手より先に読まれる誤りを検出するため。
        """
        position = _position(
            {
                Square(9, 9): _sente(PieceType.KING),
                Square(1, 1): _gote(PieceType.KING),
                Square(5, 9): _sente(PieceType.ROOK),
                Square(5, 5): _gote(PieceType.GOLD),
                Square(6, 6): _sente(PieceType.PAWN),
                Square(6, 5): _gote(PieceType.GOLD),
            }
        )
        rook_capture = BoardMove(Square(5, 9), Square(5, 5), False)
        pawn_capture = BoardMove(Square(6, 6), Square(6, 5), False)
        ordered = shogi.order_moves(position, (rook_capture, pawn_capture))
        self.assertEqual(ordered, (pawn_capture, rook_capture))

    def test_promoting_capture_comes_before_non_promoting(self):
        """同じMVV-LVAなら、成って取る手が不成より先に来る。

        why: 成り優先が駒取りの同点判定に入っていないと、生成順の
        不成が先に読まれる誤りを検出するため。
        """
        position = _position(
            {
                Square(9, 9): _sente(PieceType.KING),
                Square(1, 1): _gote(PieceType.KING),
                Square(5, 4): _sente(PieceType.PAWN),
                Square(5, 3): _gote(PieceType.PAWN),
            }
        )
        plain = BoardMove(Square(5, 4), Square(5, 3), False)
        promoting = BoardMove(Square(5, 4), Square(5, 3), True)
        ordered = shogi.order_moves(position, (plain, promoting))
        self.assertEqual(ordered, (promoting, plain))

    def test_non_capture_promotion_comes_before_quiet_and_drop(self):
        """駒を取らない成りが、静かな手と駒打ちより先に来る。

        why: 成り優先が駒取りだけに効いていると、成る手が生成順の
        後方に埋もれる誤りを検出するため。
        """
        position = _position(
            {
                Square(9, 9): _sente(PieceType.KING),
                Square(1, 1): _gote(PieceType.KING),
                Square(5, 4): _sente(PieceType.PAWN),
                Square(7, 7): _sente(PieceType.PAWN),
            }
        )
        quiet = BoardMove(Square(7, 7), Square(7, 6), False)
        drop = DropMove(BasicPieceType.ROOK, Square(5, 5))
        promoting = BoardMove(Square(5, 4), Square(5, 3), True)
        ordered = shogi.order_moves(position, (quiet, drop, promoting))
        self.assertEqual(ordered, (promoting, quiet, drop))

    def test_capture_comes_before_promotion_quiet_and_drop(self):
        """駒取りは、取らない成り・静かな手・駒打ちより先に来る。

        why: カテゴリ優先（駒取り＞成り＞その他）が入れ替わると、
        並び替えの本体である優先順位が崩れる誤りを検出するため。
        低価値の歩取りでもカテゴリで先に来ることを固定する。
        """
        position = _position(
            {
                Square(9, 9): _sente(PieceType.KING),
                Square(1, 1): _gote(PieceType.KING),
                Square(5, 5): _sente(PieceType.PAWN),
                Square(5, 4): _gote(PieceType.PAWN),
                Square(6, 4): _sente(PieceType.PAWN),
                Square(7, 7): _sente(PieceType.PAWN),
            }
        )
        drop = DropMove(BasicPieceType.ROOK, Square(4, 5))
        quiet = BoardMove(Square(7, 7), Square(7, 6), False)
        promoting = BoardMove(Square(6, 4), Square(6, 3), True)
        capture = BoardMove(Square(5, 5), Square(5, 4), False)
        ordered = shogi.order_moves(position, (drop, quiet, promoting, capture))
        self.assertEqual(ordered, (capture, promoting, drop, quiet))

    def test_ties_keep_generation_order_including_drops(self):
        """同点の手と駒打ち同士は、入力の相対順を保つ。

        why: 安定ソートでないと再現性が崩れ、駒打ちの飛・角の
        相対順まで変わる誤りを検出するため。
        """
        position = _position(
            {
                Square(9, 9): _sente(PieceType.KING),
                Square(1, 1): _gote(PieceType.KING),
                Square(7, 7): _sente(PieceType.PAWN),
                Square(6, 7): _sente(PieceType.PAWN),
            }
        )
        quiet_a = BoardMove(Square(7, 7), Square(7, 6), False)
        quiet_b = BoardMove(Square(6, 7), Square(6, 6), False)
        drop_rook = DropMove(BasicPieceType.ROOK, Square(5, 5))
        drop_bishop = DropMove(BasicPieceType.BISHOP, Square(4, 5))
        moves = (quiet_a, drop_bishop, quiet_b, drop_rook)
        self.assertEqual(shogi.order_moves(position, moves), moves)

    def test_move_set_is_preserved_and_position_unchanged(self):
        """返る手の集合が入力と一致し、元局面が変わらない。

        why: 並び替えが手を落としたり重複させたり、局面へ副作用を
        与えたりする誤りを検出するため。
        """
        position = parse_sfen(
            "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1"
        ).position
        before = format_sfen(SfenPosition(position, 1))
        moves = legal_moves(position)
        ordered = shogi.order_moves(position, moves)
        self.assertEqual(Counter(ordered), Counter(moves))
        self.assertEqual(format_sfen(SfenPosition(position, 1)), before)

    def test_king_capture_is_most_prioritized_without_error(self):
        """玉を取る手は例外なく最優先になる。

        why: piece_reference_valueは玉に例外を出すため、任意の局面で
        玉取りが現れたときに探索が落ちる誤りを検出するため。
        """
        position = _position(
            {
                Square(9, 9): _sente(PieceType.KING),
                Square(5, 5): _gote(PieceType.KING),
                Square(5, 9): _sente(PieceType.ROOK),
                Square(6, 6): _sente(PieceType.PAWN),
                Square(6, 5): _gote(PieceType.GOLD),
            }
        )
        gold_capture = BoardMove(Square(6, 6), Square(6, 5), False)
        king_capture = BoardMove(Square(5, 9), Square(5, 5), False)
        ordered = shogi.order_moves(position, (gold_capture, king_capture))
        self.assertEqual(ordered, (king_capture, gold_capture))

    def test_operations_default_keep_generation_order(self):
        """並び替えなし（既定）では生成順のまま返る。

        why: 既存方式の挙動が並び替え導入で変わる誤りを検出するため。
        """
        position = parse_sfen("8k/9/4g4/4p4/4RS3/9/9/9/K8 b - 1").position
        operations = shogi.make_operations(Side.SENTE, evaluation="lv1")
        self.assertEqual(operations.inspect(position).moves, legal_moves(position))
        controlled = shogi.make_controlled_operations(Side.SENTE, evaluation="lv1")
        inspected = controlled.inspect(position, SearchControl(None, 0))
        self.assertEqual(inspected.moves, legal_moves(position))

    def test_operations_with_ordering_return_ordered_moves(self):
        """並び替えありでは、制御なし・制御付きの両経路で並び替え済み列が返る。

        why: 片方の経路だけに並び替えが入ると、通常CLIとUSIで
        挙動が食い違う誤りを検出するため。
        """
        position = parse_sfen("8k/9/4g4/4p4/4RS3/9/9/9/K8 b - 1").position
        expected = shogi.order_moves(position, legal_moves(position))
        self.assertNotEqual(expected, legal_moves(position))
        operations = shogi.make_operations(
            Side.SENTE, evaluation="lv1", move_ordering=True
        )
        self.assertEqual(operations.inspect(position).moves, expected)
        controlled = shogi.make_controlled_operations(
            Side.SENTE, evaluation="lv1", move_ordering=True
        )
        inspected = controlled.inspect(position, SearchControl(None, 0))
        self.assertEqual(inspected.moves, expected)


class OrderedPolicyTests(unittest.TestCase):
    def test_ordered_policy_uses_depth4_lv1_with_ordering(self):
        """新方式は深さ4・Lv1評価・並び替えありで制御付き探索する。

        why: 方式名だけ追加して深さ・評価・並び替えの配線が
        欠けると、AlphaBeta4Lv1との差が測れなくなるため。
        """
        position = create_initial_position()
        control = SearchControl(SearchBudget(300, 600), time.monotonic_ns())
        with (
            patch.object(
                game_search.shogi,
                "make_controlled_operations",
                wraps=game_search.shogi.make_controlled_operations,
            ) as make_operations,
            patch.object(
                game_search.iterative_deepening,
                "search_controlled",
                wraps=game_search.iterative_deepening.search_controlled,
            ) as search_controlled,
        ):
            result = game_search.search_move_detailed(
                position,
                MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED,
                random.Random(1),
                control,
            )
        make_operations.assert_called_once_with(
            Side.SENTE,
            evaluation="lv1",
            move_ordering=True,
            null_move_pruning=False,
            fast_movegen=False,
        )
        self.assertEqual(search_controlled.call_args.args[1], 4)
        self.assertIn(result.response.move, legal_moves(position))

    def test_ordered_policy_uncontrolled_path_uses_ordering(self):
        """制御なし経路でも新方式は並び替えありで探索する。

        why: 片方の経路だけ配線すると、入口によって強さが
        食い違う誤りを検出するため。
        """
        # 初期局面の深さ4探索は重いため、駒の少ない局面で配線だけ確認する。
        position = parse_sfen("8k/9/4g4/4p4/4RS3/9/9/9/K8 b - 1").position
        with patch.object(
            game_search.shogi,
            "make_operations",
            wraps=game_search.shogi.make_operations,
        ) as make_operations:
            move = game_search.choose_move(
                position,
                legal_moves(position),
                MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED,
                random.Random(1),
            )
        make_operations.assert_called_once_with(
            Side.SENTE,
            evaluation="lv1",
            move_ordering=True,
            null_move_pruning=False,
            fast_movegen=False,
        )
        self.assertIn(move, legal_moves(position))

    def test_usi_difficulty_lists_ordered_second(self):
        """USI DifficultyでOrderedはFastの次に並ぶ。

        why: Fast最上位への並び替えでOrderedやAlphaBeta4Lv1の
        相対順序まで崩れ、戻りたいときに選びにくくなる誤りを検出するため。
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
            "var AlphaBeta4Lv1OrderedFastA2F var AlphaBeta2Lv1 var AlphaBeta3Lv1",
            option_line,
        )

    def test_usi_setoption_ordered_applies_ordered_policy(self):
        """USIでAlphaBeta4Lv1Orderedを選ぶと新方式で探索する。

        why: 宣言に名前があっても対応表のキーが誤っていると、
        選択が無言で既定のFastのままになる誤りを検出するため。
        """
        calls = []
        outputs = []

        def choose(position, policy, rng, control):
            moves = legal_moves(position)
            calls.append(policy)
            return SearchResult(SearchCompletion.COMPLETE, moves[0] if moves else None)

        commands = iter(
            [
                "setoption name Difficulty value AlphaBeta4Lv1Ordered",
                "position startpos moves 7g7f",
                "go",
                "quit",
            ]
        )

        def read():
            try:
                return next(commands)
            except StopIteration as error:
                raise EOFError from error

        with patch.object(usi_engine, "search_move", side_effect=choose):
            usi_engine.run_usi_engine(
                read,
                outputs.append,
                time_config=TimeManagementConfig(20, Fraction(2), Fraction(3, 4), 2000),
            )
        self.assertEqual(calls, [MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED])

    def test_cli_choice_15_selects_ordered_policy(self):
        """通常CLIの15番で並び替えあり方式を選べる。

        why: CLI選択肢への追加漏れで、CVC操作確認や対局で
        新方式を使えない誤りを検出するため。
        """
        outputs = []
        answers = iter(["15", "1"])
        policy = cli.choose_move_selection_policy(
            input_fn=lambda: next(answers), output_fn=outputs.append
        )
        self.assertEqual(policy, MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED)
        self.assertIn("15: 探索手数：αβ最大4手＋Lv1手作り評価＋並び替え", outputs[0])


if __name__ == "__main__":
    unittest.main()
