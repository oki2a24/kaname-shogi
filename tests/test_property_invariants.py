"""ランダム自己対局の局面で、実装が保証する不変条件を確認する。"""

import unittest
from collections import Counter

from property_support import (
    MAX_PLY,
    SEEDS,
    all_positions,
    ordering_sample_positions,
    random_game,
    sampled_positions,
)

from kaname_shogi.model import BasicPieceType, Square
from kaname_shogi.movegen import is_in_check, legal_moves, position_after_move
from kaname_shogi.search import alpha_beta, shogi
from kaname_shogi.search.contracts import NodeInspection, SearchOperations
from kaname_shogi.sfen import format_sfen, parse_sfen


class PropertyInvariantTests(unittest.TestCase):
    """具体例では現れない局面の組合せへ、不変条件を一般化して確認する。"""

    def test_random_games_reach_the_declared_scale(self):
        """各seedの対局が宣言した最大手数まで局面を生成する。

        why: 生成が途中で止まると、性質テストの対象範囲が静かに
        狭まっても成功してしまうため、規模そのものを固定する。
        """
        for seed in SEEDS:
            with self.subTest(seed=seed):
                game = random_game(seed)
                self.assertEqual(len(game), MAX_PLY + 1)
                self.assertEqual(game[0].ply, 0)
                self.assertEqual(game[-1].ply, MAX_PLY)

    def test_sfen_round_trip_on_random_game_positions(self):
        """全局面でSFENの書出し・読込み・再書出しが元の文字列と一致する。

        why: 持ち駒の順序・枚数表記、成り駒表記、手番表記など、
        具体例の局面では現れない組合せでの非対称を検出するため。
        """
        for sample in all_positions():
            sfen = sample.sfen
            try:
                parsed = parse_sfen(sfen)
            except Exception as error:
                self.fail(f"{sample.describe()} parse_sfen failed: {error!r}")
            self.assertEqual(format_sfen(parsed), sfen, msg=sample.describe())
            self.assertEqual(parsed.move_number, sample.ply + 1, msg=sample.describe())
            # 文字列の一致だけでは、書出しが情報を落としても読込み後の
            # 再書出しが同じ文字列になり検出できない。元の局面そのものと
            # 盤面・手番・持ち駒枚数を比べる。
            original = sample.position
            restored = parsed.position
            message = sample.describe()
            self.assertIs(restored.side_to_move, original.side_to_move, msg=message)
            for file in range(1, 10):
                for rank in range(1, 10):
                    square = Square(file, rank)
                    self.assertEqual(
                        restored.board.piece_at(square),
                        original.board.piece_at(square),
                        msg=f"{message} square={square}",
                    )
            for piece_type in BasicPieceType:
                if piece_type is BasicPieceType.KING:
                    continue
                self.assertEqual(
                    restored.sente_hand.count(piece_type),
                    original.sente_hand.count(piece_type),
                    msg=f"{message} sente_hand={piece_type}",
                )
                self.assertEqual(
                    restored.gote_hand.count(piece_type),
                    original.gote_hand.count(piece_type),
                    msg=f"{message} gote_hand={piece_type}",
                )

    def test_legal_moves_are_sound_on_sampled_positions(self):
        """標本局面の全合法手が適用でき、手番交代と自玉安全を保つ。

        why: 合法手一覧に含まれるのに適用できない手、自玉が王手に
        残る手の混入、適用操作による元局面の破壊を検出するため。
        """
        for sample in sampled_positions():
            position = sample.position
            original_sfen = sample.sfen
            for move in legal_moves(position):
                message = f"{sample.describe()} move={move}"
                try:
                    after = position_after_move(position, move)
                except Exception as error:
                    self.fail(f"{message} position_after_move failed: {error!r}")
                self.assertIsNot(after.side_to_move, position.side_to_move, msg=message)
                self.assertFalse(
                    is_in_check(after.board, position.side_to_move), msg=message
                )
                self.assertEqual(sample.sfen, original_sfen, msg=message)

    def test_move_order_does_not_change_fixed_depth_score_or_move_set(self):
        """合法手の順序を逆転しても、固定深さのスコアと手の集合は変わらない。

        why: 将来の手の並び替え導入時に、並び替えが手を落としたり
        読み切った探索の値を変えたりする誤りを検出する安全網にする。
        同点の最善手は順序で変わりうるため比較しない。時間制限下の
        部分採用では順序が結果に影響するのが目的であり、対象にしない。
        """
        for sample in ordering_sample_positions():
            with self.subTest(seed=sample.seed, ply=sample.ply):
                position = sample.position
                operations = shogi.make_operations(
                    position.side_to_move, evaluation="lv1"
                )

                def reversed_inspect(target, operations=operations, sample=sample):
                    inspected = operations.inspect(target)
                    reversed_moves = tuple(reversed(inspected.moves))
                    if Counter(reversed_moves) != Counter(inspected.moves):
                        raise AssertionError(
                            f"{sample.describe()} move multiset changed by reordering"
                        )
                    return NodeInspection(
                        reversed_moves,
                        inspected.maximizing,
                        inspected.terminal_score,
                    )

                reversed_operations = SearchOperations(
                    reversed_inspect, operations.advance, operations.evaluate
                )
                self.assertEqual(
                    Counter(operations.inspect(position).moves),
                    Counter(reversed_operations.inspect(position).moves),
                    msg=sample.describe(),
                )
                self.assertEqual(
                    alpha_beta.search(position, 2, operations).score,
                    alpha_beta.search(position, 2, reversed_operations).score,
                    msg=sample.describe(),
                )


if __name__ == "__main__":
    unittest.main()
