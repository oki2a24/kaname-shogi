"""筋段の取り違え、不正座標、盤面の共有を検出する。"""

import unittest
from dataclasses import FrozenInstanceError
from unittest.mock import patch

from kaname_shogi import model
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


class SquareTests(unittest.TestCase):
    def test_known_squares_have_expected_indices(self):
        """四隅と７六が、決めたマス番号に対応する。

        筋段の逆転や開始位置のずれを、手計算した添字で検出する。
        """
        for file, rank, expected in [
            (1, 1, 0),
            (1, 9, 8),
            (9, 1, 72),
            (9, 9, 80),
            (7, 6, 59),
        ]:
            with self.subTest(file=file, rank=rank):
                self.assertEqual(Square(file, rank).to_index(), expected)

    def test_all_squares_cover_81_indices(self):
        """81マスが0〜80の添字を重複なく覆う。

        特定の座標だけが重なる誤りや、保存範囲を外れる変換を検出する。
        """
        indices = [
            Square(file, rank).to_index()
            for file in range(1, 10)
            for rank in range(1, 10)
        ]
        self.assertEqual(sorted(indices), list(range(81)))

    def test_all_squares_use_file_major_index_mapping(self):
        """筋優先・段昇順の全81マスが列挙順の添字へ対応する。

        添字の集合だけ合っていて筋と段の対応が入れ替わる誤りを検出する。
        """
        squares = [Square(file, rank) for file in range(1, 10) for rank in range(1, 10)]
        for expected_index, square in enumerate(squares):
            with self.subTest(square=square):
                self.assertEqual(square.to_index(), expected_index)

    def test_invalid_coordinates_are_rejected(self):
        """範囲外・非整数・真偽値の筋段を拒否する。

        筋と段を個別に検証する。1.0やTrueも整数の座標として通さない。
        """
        for value in [0, 10, -1, 1.0, "1", None, True, False]:
            for file, rank in [(value, 1), (1, value)]:
                with self.subTest(file=file, rank=rank):
                    with self.assertRaisesRegex(
                        ValueError, "筋・段は1〜9の整数で指定してください"
                    ):
                        Square(file, rank)

    def test_square_validation_does_not_call_any(self):
        """筋段の検証はgeneratorをanyへ渡さず完了する。

        Squareを探索内で大量生成するたびtuple・generatorを作る実装へ戻る回帰を
        検出する。
        """
        with patch("builtins.any", side_effect=self.fail):
            square = Square(1, 1)

        self.assertEqual((square.file, square.rank), (1, 1))

    def test_square_cannot_change_after_creation(self):
        """生成した座標の筋と段は後から変更できない。

        参照先が意図せず変わらないというSquareの契約を確認する。
        """
        square = Square(7, 6)
        for name in ["file", "rank"]:
            with self.subTest(name=name):
                with self.assertRaises(FrozenInstanceError):
                    setattr(square, name, 1)


class BoardTests(unittest.TestCase):
    def test_new_board_is_empty(self):
        """新しい盤面は全81マスが空である。

        空盤と初期配置を区別し、端のマスも含めて確認する。
        """
        board = Board()
        for file in range(1, 10):
            for rank in range(1, 10):
                self.assertIsNone(board.piece_at(Square(file, rank)))

    def test_setting_a_piece_changes_only_its_square(self):
        """７六への配置は他の80マスを変更しない。

        添字の衝突や広い範囲への誤代入を、全マスの参照結果で検出する。
        """
        board = Board()
        square = Square(7, 6)
        piece = Piece(PieceType.PAWN, Side.SENTE)
        board.set_piece(square, piece)
        for file in range(1, 10):
            for rank in range(1, 10):
                current = Square(file, rank)
                expected = piece if current == square else None
                self.assertEqual(board.piece_at(current), expected)

    def test_setting_none_clears_a_square(self):
        """Noneを設定すると指定マスが空になる。

        配置済みの駒を消せる契約を確認する。駒取りのルール検証ではない。
        """
        board = Board()
        square = Square(9, 9)
        board.set_piece(square, Piece(PieceType.LANCE, Side.SENTE))
        board.set_piece(square, None)
        self.assertIsNone(board.piece_at(square))

    def test_boards_do_not_share_cells(self):
        """一方の盤に駒を置いても別の盤は変わらない。

        内部リストをクラス変数などで誤って共有した場合を検出する。
        """
        first, second = Board(), Board()
        square = Square(7, 6)
        first.set_piece(square, Piece(PieceType.PAWN, Side.SENTE))
        self.assertIsNone(second.piece_at(square))

    def test_king_square_is_none_without_kings(self):
        """玉がない盤では両側ともking_squareがNoneを返す。

        王手判定が玉なし部分局面をFalseとする既存の契約を保つため、
        キャッシュ導入後も「玉なし」を同じ形で表せることを検出する。
        """
        board = Board()
        board.set_piece(Square(5, 5), Piece(PieceType.PAWN, Side.SENTE))
        self.assertIsNone(board.king_square(Side.SENTE))
        self.assertIsNone(board.king_square(Side.GOTE))

    def test_king_square_tracks_placement_and_movement(self):
        """玉の配置と移動（配置と消去の順序によらず）に追随する。

        王手判定のたびの盤面走査をやめる前提として、指し手適用が
        移動先への配置と移動元への消去のどちらを先に行っても、
        玉位置が現在の配置と一致し続けることを検出する。
        """
        board = Board()
        sente_king = Piece(PieceType.KING, Side.SENTE)
        gote_king = Piece(PieceType.KING, Side.GOTE)
        board.set_piece(Square(5, 9), sente_king)
        board.set_piece(Square(5, 1), gote_king)
        self.assertEqual(board.king_square(Side.SENTE), Square(5, 9))
        self.assertEqual(board.king_square(Side.GOTE), Square(5, 1))

        # 移動先へ置いてから移動元を消す順序。
        board.set_piece(Square(4, 9), sente_king)
        board.set_piece(Square(5, 9), None)
        self.assertEqual(board.king_square(Side.SENTE), Square(4, 9))

        # 移動元を消してから移動先へ置く順序。
        board.set_piece(Square(5, 1), None)
        self.assertIsNone(board.king_square(Side.GOTE))
        board.set_piece(Square(6, 1), gote_king)
        self.assertEqual(board.king_square(Side.GOTE), Square(6, 1))

    def test_king_square_clears_when_king_square_is_overwritten(self):
        """玉のマスが別の駒で上書きされたら玉なしになる。

        玉を取る手は合法手生成で除外されるが、配置操作としての
        上書きで古い玉位置が残ると王手判定が誤るため検出する。
        """
        board = Board()
        board.set_piece(Square(5, 9), Piece(PieceType.KING, Side.SENTE))
        board.set_piece(Square(5, 9), Piece(PieceType.ROOK, Side.GOTE))
        self.assertIsNone(board.king_square(Side.SENTE))

        board.set_piece(Square(5, 1), Piece(PieceType.KING, Side.GOTE))
        board.set_piece(Square(5, 1), Piece(PieceType.KING, Side.SENTE))
        self.assertIsNone(board.king_square(Side.GOTE))
        self.assertEqual(board.king_square(Side.SENTE), Square(5, 1))

    def test_king_square_with_multiple_kings_matches_board_scan_order(self):
        """同側の玉が複数ある部分局面では筋優先の走査で最初の玉を返す。

        従来の盤面走査は筋1から順に探して最初の玉を返していた。
        キャッシュ化でこの振る舞いが変わると、部分局面を使う
        既存テストや診断の結果が変わるため検出する。
        """
        board = Board()
        king = Piece(PieceType.KING, Side.SENTE)
        board.set_piece(Square(5, 9), king)
        board.set_piece(Square(3, 9), king)
        self.assertEqual(board.king_square(Side.SENTE), Square(3, 9))

        board.set_piece(Square(3, 9), None)
        self.assertEqual(board.king_square(Side.SENTE), Square(5, 9))

        board.set_piece(Square(7, 9), king)
        self.assertEqual(board.king_square(Side.SENTE), Square(5, 9))

    def test_board_copy_king_square_is_independent(self):
        """複製先で玉を動かしても元の玉位置は変わらない。

        試し指しは複製した局面で行うため、玉位置の保持が
        複製と元で共有されると本物の局面の王手判定が壊れる。
        """
        board = Board()
        king = Piece(PieceType.KING, Side.SENTE)
        board.set_piece(Square(5, 9), king)
        clone = board.copy()
        self.assertEqual(clone.king_square(Side.SENTE), Square(5, 9))

        clone.set_piece(Square(4, 9), king)
        clone.set_piece(Square(5, 9), None)
        self.assertEqual(clone.king_square(Side.SENTE), Square(4, 9))
        self.assertEqual(board.king_square(Side.SENTE), Square(5, 9))

    def test_piece_cannot_change_after_placement(self):
        """配置した駒の駒種と所有者は後から変更できない。

        盤が保持する駒の値を、呼び出し側の参照から変更できないことを確認する。
        """
        piece = Piece(PieceType.PAWN, Side.SENTE)
        board = Board()
        board.set_piece(Square(7, 6), piece)
        for name, value in [("piece_type", PieceType.ROOK), ("side", Side.GOTE)]:
            with self.subTest(name=name):
                with self.assertRaises(FrozenInstanceError):
                    setattr(piece, name, value)
        self.assertEqual(
            board.piece_at(Square(7, 6)), Piece(PieceType.PAWN, Side.SENTE)
        )


class HandTests(unittest.TestCase):
    def test_piece_type_contains_six_promoted_board_variants(self):
        """盤上駒種は6種類の成駒を含む14種類である。

        成駒を未成駒と別の盤上状態として保持できない誤りを検出する。
        """
        for name in [
            "PRO_PAWN",
            "PRO_LANCE",
            "PRO_KNIGHT",
            "PRO_SILVER",
            "HORSE",
            "DRAGON",
        ]:
            with self.subTest(name=name):
                self.assertIn(name, model.PieceType.__members__)

    def test_basic_piece_type_is_separate_from_board_piece_type(self):
        """持ち駒用の基本駒種型が盤上駒種型と分かれている。

        成駒を持ち駒へそのまま加える混用を、型の責務分離で防ぐための前提を確認する。
        """
        self.assertTrue(hasattr(model, "BasicPieceType"))

    def test_promoted_piece_reports_basic_type_and_promotion(self):
        """6種類の成駒は基本駒種へ復元でき、成駒として判定できる。

        成駒を持ち駒へ加えるときに盤上駒種のまま扱う誤りを検出する。
        """
        cases = {
            model.PieceType.PRO_PAWN: model.BasicPieceType.PAWN,
            model.PieceType.PRO_LANCE: model.BasicPieceType.LANCE,
            model.PieceType.PRO_KNIGHT: model.BasicPieceType.KNIGHT,
            model.PieceType.PRO_SILVER: model.BasicPieceType.SILVER,
            model.PieceType.HORSE: model.BasicPieceType.BISHOP,
            model.PieceType.DRAGON: model.BasicPieceType.ROOK,
        }
        for piece_type, basic_piece_type in cases.items():
            with self.subTest(piece_type=piece_type):
                piece = model.Piece(piece_type, model.Side.SENTE)
                self.assertEqual(piece.base_piece_type, basic_piece_type)
                self.assertTrue(piece.is_promoted)
        for piece_type in model.PieceType:
            if piece_type.name in model.BasicPieceType.__members__:
                with self.subTest(piece_type=piece_type):
                    self.assertFalse(
                        model.Piece(piece_type, model.Side.SENTE).is_promoted
                    )

    def test_hand_rejects_board_piece_type_without_changing_counts(self):
        """持ち駒は盤上駒種を受け取らず、枚数を変更しない。

        成駒を含むPieceTypeを持ち駒へ混入させる誤りを検出する。
        """
        self.assertIn("PRO_PAWN", model.PieceType.__members__)
        hand = model.Hand()
        with self.assertRaises(ValueError):
            hand.add(model.PieceType.PRO_PAWN)
        with self.assertRaises(ValueError):
            hand.add(model.PieceType.PAWN)
        self.assertEqual(hand.count(model.BasicPieceType.PAWN), 0)

    def test_counts_cannot_be_supplied_at_creation(self):
        """持ち駒の内部枚数は生成時に外部から渡せない。

        _countsへ玉を含む辞書などを直接渡して、公開操作の検証を回避する誤りを検出する。
        """
        with self.assertRaises(TypeError):
            model.Hand({PieceType.KING: 1})

    def test_counts_start_at_zero_and_add_changes_only_one_piece_type(self):
        """新しい持ち駒は0枚で、追加した駒種だけを1枚増やす。

        駒種ごとの枚数を共有したり、最初から駒を持っていたりする誤りを検出する。
        """
        self.assertTrue(hasattr(model, "Hand"), "Hand がまだ実装されていません")
        hand = model.Hand()
        for piece_type in BasicPieceType:
            if piece_type != BasicPieceType.KING:
                self.assertEqual(hand.count(piece_type), 0)
        hand.add(BasicPieceType.PAWN)
        self.assertEqual(hand.count(BasicPieceType.PAWN), 1)
        self.assertEqual(hand.count(BasicPieceType.ROOK), 0)

    def test_add_many_adds_requested_count(self):
        """持ち駒へ指定した大きな枚数を一括加算する。

        枚数分の反復追加に依存したり、別の駒種まで同じ枚数を加える誤りを検出する。
        """
        hand = model.Hand()

        hand.add_many(BasicPieceType.PAWN, 1_000_000_000_000)

        self.assertEqual(hand.count(BasicPieceType.PAWN), 1_000_000_000_000)
        self.assertEqual(hand.count(BasicPieceType.ROOK), 0)

    def test_add_many_rejects_invalid_values_without_mutation(self):
        """一括加算の不正枚数・駒種を拒否し、持ち駒を変更しない。

        0枚や真偽値を通したり、玉・盤上駒を加算して失敗後に状態を残す誤りを検出する。
        """
        hand = model.Hand()
        for count in (0, -1, True, 1.5, "2"):
            with self.subTest(count=count):
                with self.assertRaises(ValueError):
                    hand.add_many(BasicPieceType.PAWN, count)
                self.assertEqual(hand.count(BasicPieceType.PAWN), 0)

        for piece_type in (BasicPieceType.KING, PieceType.PAWN):
            with self.subTest(piece_type=piece_type):
                with self.assertRaises(ValueError):
                    hand.add_many(piece_type, 2)
                self.assertEqual(hand.count(BasicPieceType.PAWN), 0)

    def test_king_is_rejected_without_changing_hand(self):
        """玉は持ち駒に加えられず、失敗後も枚数を変えない。

        玉取りを持ち駒化してしまう誤りを、Hand単体の契約で検出する。
        """
        self.assertTrue(hasattr(model, "Hand"), "Hand がまだ実装されていません")
        hand = model.Hand()
        with self.assertRaises(ValueError):
            hand.add(BasicPieceType.KING)
        with self.assertRaises(ValueError):
            hand.count(BasicPieceType.KING)
        self.assertEqual(hand.count(BasicPieceType.PAWN), 0)

    def test_remove_decreases_only_one_owned_piece_type(self):
        """持ち駒を1枚減らし、他の駒種の枚数を変えない。

        指定していない駒種まで減らす誤り、または指定駒種を一度に全て失う誤りを
        検出する。
        """
        hand = model.Hand()
        hand.add(BasicPieceType.PAWN)
        hand.add(BasicPieceType.PAWN)

        hand.remove(BasicPieceType.PAWN)

        self.assertEqual(hand.count(BasicPieceType.PAWN), 1)
        self.assertEqual(hand.count(BasicPieceType.ROOK), 0)

    def test_remove_rejects_unowned_piece_and_king_without_changing_hand(self):
        """0枚の駒と玉を拒否し、持ち駒を変更しない。

        0枚を負の枚数にする誤り、玉を持ち駒として扱う誤り、失敗前に他の駒種を
        変更する誤りを検出する。
        """
        hand = model.Hand()
        hand.add(BasicPieceType.PAWN)

        with self.assertRaises(ValueError):
            hand.remove(BasicPieceType.ROOK)
        with self.assertRaises(ValueError):
            hand.remove(BasicPieceType.KING)

        self.assertEqual(hand.count(BasicPieceType.PAWN), 1)
        self.assertEqual(hand.count(BasicPieceType.ROOK), 0)


class PositionHandTests(unittest.TestCase):
    def test_positions_and_sides_have_independent_hands(self):
        """先後と別局面の持ち駒は互いに独立している。

        dataclassの既定値を共有して、ある局面や側の駒取りが他方へ漏れる誤りを検出する。
        """
        first = model.Position(Board(), Side.SENTE)
        second = model.Position(Board(), Side.SENTE)
        self.assertTrue(
            hasattr(first, "sente_hand"), "Position.sente_hand がまだ実装されていません"
        )
        first.sente_hand.add(BasicPieceType.PAWN)
        first.gote_hand.add(BasicPieceType.ROOK)
        self.assertEqual(first.sente_hand.count(BasicPieceType.PAWN), 1)
        self.assertEqual(first.gote_hand.count(BasicPieceType.ROOK), 1)
        self.assertEqual(first.gote_hand.count(BasicPieceType.PAWN), 0)
        self.assertEqual(second.sente_hand.count(BasicPieceType.PAWN), 0)
        self.assertEqual(second.gote_hand.count(BasicPieceType.ROOK), 0)

    def test_board_copy_has_independent_cells(self):
        """Board.copyは盤のマスを複製し、複製先の配置変更を元へ伝えない。

        盤の内部リストを共有すると、試し指しが本物の局面を変更するため検出する。
        """
        board = Board()
        square = Square(5, 5)
        piece = Piece(PieceType.PAWN, Side.SENTE)
        board.set_piece(square, piece)

        clone = board.copy()
        self.assertEqual(clone.piece_at(square), piece)
        clone.set_piece(square, None)

        self.assertEqual(board.piece_at(square), piece)
        self.assertIsNone(clone.piece_at(square))

    def test_hand_copy_has_independent_counts(self):
        """Hand.copyは枚数を複製し、複製先の増減を元へ伝えない。

        枚数辞書を共有すると、試し指しの駒取りや駒打ちが本物へ漏れるため検出する。
        """
        hand = model.Hand()
        hand.add(BasicPieceType.PAWN)

        clone = hand.copy()
        clone.remove(BasicPieceType.PAWN)

        self.assertEqual(hand.count(BasicPieceType.PAWN), 1)
        self.assertEqual(clone.count(BasicPieceType.PAWN), 0)

    def test_position_copy_has_independent_board_hands_and_turn(self):
        """Position.copyは盤・先後の持ち駒・手番を独立して複製する。

        いずれかの可変状態だけを共有すると、王手判定の試し指しで元局面が壊れるため検出する。
        """
        position = Position(Board(), Side.SENTE)
        square = Square(5, 5)
        piece = Piece(PieceType.PAWN, Side.SENTE)
        position.board.set_piece(square, piece)
        position.sente_hand.add(BasicPieceType.PAWN)
        position.gote_hand.add(BasicPieceType.BISHOP)

        clone = position.copy()
        self.assertEqual(clone.board.piece_at(square), piece)
        self.assertEqual(clone.sente_hand.count(BasicPieceType.PAWN), 1)
        self.assertEqual(clone.gote_hand.count(BasicPieceType.BISHOP), 1)
        self.assertEqual(clone.side_to_move, Side.SENTE)
        clone.board.set_piece(square, None)
        clone.sente_hand.remove(BasicPieceType.PAWN)
        clone.gote_hand.remove(BasicPieceType.BISHOP)
        clone.side_to_move = Side.GOTE

        self.assertEqual(position.board.piece_at(square), piece)
        self.assertEqual(position.sente_hand.count(BasicPieceType.PAWN), 1)
        self.assertEqual(position.gote_hand.count(BasicPieceType.BISHOP), 1)
        self.assertEqual(position.side_to_move, Side.SENTE)


class InitialPositionTests(unittest.TestCase):
    def test_all_81_squares_match_initial_setup(self):
        """初期配置の全81マスが独立した期待表と一致する。

        駒数だけでは分からない飛角の逆配置や、空マスへの誤配置を検出する。
        """
        # 生成処理と独立した期待表。一〜九段、各行は９筋〜１筋。
        # テスト内だけの略号であり、SFENの読み込み処理ではない。
        rows = (
            "lnsgkgsnl",
            ".r.....b.",
            "ppppppppp",
            ".........",
            ".........",
            ".........",
            "PPPPPPPPP",
            ".B.....R.",
            "LNSGKGSNL",
        )
        kinds = dict(
            k=PieceType.KING,
            r=PieceType.ROOK,
            b=PieceType.BISHOP,
            g=PieceType.GOLD,
            s=PieceType.SILVER,
            n=PieceType.KNIGHT,
            l=PieceType.LANCE,
            p=PieceType.PAWN,
        )
        position = create_initial_position()
        for rank, row in enumerate(rows, start=1):
            for file, symbol in zip(range(9, 0, -1), row, strict=True):
                expected = None
                if symbol != ".":
                    side = Side.SENTE if symbol.isupper() else Side.GOTE
                    expected = Piece(kinds[symbol.lower()], side)
                with self.subTest(file=file, rank=rank):
                    self.assertEqual(
                        position.board.piece_at(Square(file, rank)), expected
                    )

    def test_piece_counts_and_first_turn(self):
        """初期局面は各側20枚・歩9枚・玉1枚で先手番である。

        全マス比較に加え、学習した枚数と開始時の手番を明示的に確認する。
        """
        position = create_initial_position()
        pieces = [
            position.board.piece_at(Square(file, rank))
            for file in range(1, 10)
            for rank in range(1, 10)
        ]
        self.assertEqual(sum(piece is not None for piece in pieces), 40)
        for side in Side:
            owned = [
                piece for piece in pieces if piece is not None and piece.side == side
            ]
            self.assertEqual(len(owned), 20)
            self.assertEqual(sum(p.piece_type == PieceType.PAWN for p in owned), 9)
            self.assertEqual(sum(p.piece_type == PieceType.KING for p in owned), 1)
        self.assertEqual(position.side_to_move, Side.SENTE)

    def test_initial_positions_are_independent(self):
        """初期局面を変更しても別の初期局面に影響しない。

        生成関数による盤面や局面の使い回しを、盤と手番の変更で検出する。
        """
        first, second = create_initial_position(), create_initial_position()
        first.board.set_piece(Square(7, 7), None)
        first.side_to_move = Side.GOTE
        self.assertEqual(
            second.board.piece_at(Square(7, 7)), Piece(PieceType.PAWN, Side.SENTE)
        )
        self.assertEqual(second.side_to_move, Side.SENTE)
