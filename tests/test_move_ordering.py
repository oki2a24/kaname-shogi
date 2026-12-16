"""手の並び替え（駒取り・成り優先）の契約を確認する。"""

import unittest
from collections import Counter

from kaname_shogi.model import (
    BasicPieceType,
    Board,
    Piece,
    PieceType,
    Position,
    Side,
    Square,
)
from kaname_shogi.move import BoardMove, DropMove
from kaname_shogi.movegen import legal_moves
from kaname_shogi.search import shogi
from kaname_shogi.search_control import SearchControl
from kaname_shogi.sfen import SfenPosition, format_sfen, parse_sfen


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
        moves = (quiet_a, drop_rook, quiet_b, drop_bishop)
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


if __name__ == "__main__":
    unittest.main()
