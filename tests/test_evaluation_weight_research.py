"""棋譜を使う安全度係数の調整を検証する。"""

import unittest

from kaname_shogi.evaluation_weight_research import (
    Leaf,
    choose_reply,
    pair_loss,
    update_weight,
)


class WeightResearchTest(unittest.TestCase):
    """小さな探索末尾と損失の例を手計算で検証する。"""

    def test_reply_minimizes_original_side_score(self):
        """相手は元の手番の評価を最小にする応手を選ぶ。"""
        # why: 重みの変更で応手が替わり、同点では先の応手を維持する。
        first, second = Leaf(safety=6), Leaf(material=1)
        self.assertIs(choose_reply((first, second), 0), first)
        self.assertIs(choose_reply((first, second), 2), second)
        self.assertIs(choose_reply((first, Leaf()), 0), first)

    def test_terminal_loss_precedes_material(self):
        """相手は指し手側を詰ませる応手を通常点に優先する。"""
        # why: 通常評価で大差があっても詰みの区分を優先する。
        mate = Leaf(terminal=(-1, 0))
        self.assertIs(choose_reply((Leaf(material=-100), mate), 1), mate)

    def test_loss_requires_one_point_margin(self):
        """同点、逆転、目標達成で損失が変わる。"""
        # why: 同点を無損失にする誤りや不足分の符号の誤りを検出する。
        recorded = Leaf(safety=3)
        self.assertEqual(pair_loss(recorded, Leaf(safety=3), 1), 1)
        self.assertEqual(pair_loss(recorded, Leaf(safety=5), 1), 3)
        self.assertEqual(pair_loss(recorded, Leaf(safety=2), 1), 0)

    def test_weight_ties_and_aggregation(self):
        """合計損失の同点は現係数か最小係数で決める。"""
        # why: 第一組だけを見ると係数0を候補に残してしまう。
        zero, safe = Leaf(), Leaf(safety=1)
        pairs = ((zero, zero), (safe, zero))
        self.assertEqual(update_weight(pairs, 3), (3, 1))
        self.assertEqual(update_weight(pairs, 0), (1, 1))

    def test_empty_training_is_rejected(self):
        """比較組がない場合に係数を選ばない。"""
        # why: 入力不足を損失0の成功として報告する誤りを検出する。
        with self.assertRaisesRegex(ValueError, "比較組"):
            update_weight((), 1)

    def test_training_pairs_exclude_entire_terminal_position(self):
        """終局となる枝が一つでもあれば、その局面を学習から除く。"""
        # why: 最善応手以外の終局が係数の変更で混入することを防ぐ。
        from kaname_shogi.evaluation_weight_research import training_pairs

        a, b = (Leaf(safety=1),), (Leaf(),)
        self.assertEqual(training_pairs((a, b), 0, 1), ((a[0], b[0]),))
        self.assertEqual(training_pairs((a, (*b, Leaf(terminal=(1, 0)))), 0, 1), ())

    def test_learning_stops_on_unchanged_cycle_or_limit(self):
        """更新を反映した末尾選択と三つの停止条件を確認する。"""
        # why: 係数を更新するたびに応手を選び直し、再訪の先で続行しない。
        from unittest.mock import Mock, patch

        from kaname_shogi.evaluation_weight_research import learn

        scenarios = (
            ((1,), "unchanged", (1,)),
            ((2, 1), "revisited", (1, 2)),
            ((2, 3, 4, 5, 6), "limit", (1, 2, 3, 4, 5)),
        )
        for sequence, reason, evaluated in scenarios:
            with self.subTest(reason=reason):
                pairs = Mock(return_value=((Leaf(), Leaf()),))
                with patch(
                    "kaname_shogi.evaluation_weight_research.update_weight",
                    side_effect=[(weight, 1) for weight in sequence],
                ):
                    history, actual_reason = learn(pairs)
                self.assertEqual(actual_reason, reason)
                self.assertEqual(tuple(step.updated for step in history), sequence)
                self.assertEqual(
                    tuple(call.args[0] for call in pairs.call_args_list), evaluated
                )

    def test_two_ply_matches_existing_search_for_both_sides(self):
        """先後それぞれで候補別の値を既存の全幅探索と照合する。"""
        # why: 元の手番の視点、手順序、探索深さのずれを実局面で検出する。
        from dataclasses import replace

        from kaname_shogi.evaluation_weight_research import collect_candidates
        from kaname_shogi.material_king_safety import (
            KingSafetyWeights,
            evaluate_material_king_safety,
        )
        from kaname_shogi.model import create_initial_position
        from kaname_shogi.search.minimax import search
        from kaname_shogi.search.shogi import make_operations

        position = create_initial_position()
        for _ in range(2):
            perspective = position.side_to_move
            operations = make_operations(perspective)
            operations = replace(
                operations,
                evaluate=lambda leaf, side=perspective: (
                    0,
                    evaluate_material_king_safety(
                        leaf, side, weights=KingSafetyWeights(safety=2)
                    ),
                ),
            )
            reference = search(position, 2, operations)
            moves, candidates = collect_candidates(position)
            scores = tuple(choose_reply(branch, 2).score(2) for branch in candidates)
            self.assertEqual(
                tuple(zip(moves, scores, strict=True)), reference.root_scores
            )
            position = operations.advance(position, reference.move)

    def test_non_mate_terminal_preserves_existing_score(self):
        """詰み以外の終局でも既存の終局値を維持する。"""
        # why: 係数の更新で終局値を通常の静的評価へ変えてしまう誤りを検出する。
        self.assertEqual(Leaf(terminal=(0, -2)).score(8), (0, -2))
