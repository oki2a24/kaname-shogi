"""MCTS上位候補を静止探索で再評価する境界を確認する。"""

import importlib
import unittest
from unittest.mock import patch

from kaname_shogi.model import Side
from kaname_shogi.movegen import legal_moves, position_after_move
from kaname_shogi.search.mcts import MctsResult, MctsRootMoveStat
from kaname_shogi.search.result import QuiescenceLimit, SearchInterrupted
from kaname_shogi.search_control import SearchControl, SearchSignal
from kaname_shogi.sfen import SfenPosition, format_sfen, parse_sfen

try:
    mcts_quiescence = importlib.import_module("kaname_shogi.search.mcts_quiescence")
except ModuleNotFoundError as error:
    if error.name != "kaname_shogi.search.mcts_quiescence":
        raise
    mcts_quiescence = None


KINGS = "8k/9/9/9/9/9/9/9/K8 b - 1"


class MctsQuiescenceTests(unittest.TestCase):
    """候補を静止探索へ渡す前後の選択条件を検証する。"""

    @staticmethod
    def _position_and_result(visits, score_totals):
        """上位候補と指定した訪問・得点統計を持つMCTS結果を作る。"""
        position = parse_sfen(KINGS).position
        first, second = legal_moves(position)[:2]
        result = MctsResult(
            first,
            None,
            (
                MctsRootMoveStat(first, visits[0], score_totals[0]),
                MctsRootMoveStat(second, visits[1], score_totals[1]),
            ),
            (),
        )
        return position, result

    def _require_implementation(self):
        """未実装APIを読み込み例外ではなく機能不足として知らせる。"""
        self.assertIsNotNone(mcts_quiescence, "MCTS静止探索連携モジュールが未実装です")
        self.assertTrue(
            callable(getattr(mcts_quiescence, "choose_with_quiescence", None))
        )

    def _choose_with_scores(self, position, result, scores):
        """静止探索の返り値を指定して選択結果と呼出しを返す。"""
        control = SearchControl(None, 0, now_ns=lambda: 0)
        with patch.object(
            mcts_quiescence, "quiescence_search", side_effect=scores
        ) as search:
            chosen = mcts_quiescence.choose_with_quiescence(position, result, control)
        return chosen, search

    def test_requires_twenty_visits_for_both_moves(self):
        """静止探索には二候補それぞれ20回以上の訪問が必要。"""
        # why: 試行が不足した候補の見かけの平均でMCTSの順位を崩さないため。
        self._require_implementation()
        position, result = self._position_and_result((20, 19), (30, 38))

        chosen, search = self._choose_with_scores(position, result, ((0, 0), (0, 100)))

        self.assertEqual(chosen.move, result.move)
        self.assertFalse(chosen.started)
        self.assertFalse(chosen.completed)
        self.assertFalse(chosen.switched)
        search.assert_not_called()

    def test_accepts_win_rate_gap_at_two_points(self):
        """平均得点差がちょうど2ポイントなら二候補を評価する。"""
        # why: 2ポイント境界を浮動小数点の丸めで誤って除外しないため。
        self._require_implementation()
        for visits, totals in (
            ((20, 20), (20, 20)),
            ((50, 50), (52, 50)),
        ):
            with self.subTest(visits=visits, totals=totals):
                position, result = self._position_and_result(visits, totals)

                chosen, search = self._choose_with_scores(
                    position, result, ((0, 10), (0, 10))
                )

                self.assertEqual(chosen.move, result.move)
                self.assertTrue(chosen.started)
                self.assertTrue(chosen.completed)
                self.assertFalse(chosen.switched)
                self.assertEqual(search.call_count, 2)
                self.assertTrue(
                    all(call.args[2] == 2 for call in search.call_args_list)
                )

    def test_runs_existing_quiescence_from_each_candidate_position(self):
        """既存の静止探索を各候補の直後から開始側視点で2手読む。"""
        # why: 候補を指す前の根局面を評価したり別の評価規則を使う誤りを検出するため。
        self._require_implementation()
        position, result = self._position_and_result((20, 20), (20, 20))
        expected_positions = tuple(
            position_after_move(position, stat.move) for stat in result.root_stats
        )
        control = SearchControl(None, 0, now_ns=lambda: 0)

        with patch.object(
            mcts_quiescence,
            "quiescence_search",
            wraps=mcts_quiescence.quiescence_search,
        ) as search:
            chosen = mcts_quiescence.choose_with_quiescence(position, result, control)

        self.assertEqual(chosen.move, result.move)
        self.assertTrue(chosen.started)
        self.assertTrue(chosen.completed)
        self.assertFalse(chosen.switched)
        self.assertEqual(search.call_count, 2)
        self.assertEqual(
            tuple(
                format_sfen(SfenPosition(call.args[0], 1))
                for call in search.call_args_list
            ),
            tuple(format_sfen(SfenPosition(item, 1)) for item in expected_positions),
        )
        self.assertTrue(all(call.args[2] == 2 for call in search.call_args_list))
        self.assertTrue(all(call.args[5] is control for call in search.call_args_list))
        self.assertIs(position.side_to_move, Side.SENTE)

    def test_keeps_first_move_when_quiescence_is_incomplete(self):
        """二候補の片方が未完了ならMCTSの1位へ戻す。"""
        # why: 比較できていない片方の値だけで候補を切り替えないため。
        self._require_implementation()
        position, result = self._position_and_result((30, 28), (30, 28))

        for incomplete in (
            SearchInterrupted(SearchSignal.STOP),
            QuiescenceLimit(),
        ):
            with self.subTest(incomplete=type(incomplete).__name__):
                chosen, search = self._choose_with_scores(
                    position, result, ((0, 0), incomplete)
                )

                self.assertEqual(chosen.move, result.move)
                self.assertTrue(chosen.started)
                self.assertFalse(chosen.completed)
                self.assertFalse(chosen.switched)
                self.assertEqual(search.call_count, 2)

    def test_switches_only_when_second_move_gains_one_pawn(self):
        """2位の評価が1位より歩1枚分以上よいときだけ切り替える。"""
        # why: 静止探索の僅差や同点でMCTSの順位を不用意に覆さないため。
        self._require_implementation()
        position, result = self._position_and_result((30, 28), (30, 28))
        second_move = result.root_stats[1].move

        with self.subTest(gain=1):
            chosen, _ = self._choose_with_scores(position, result, ((0, 10), (0, 11)))
            self.assertEqual(chosen.move, second_move)
            self.assertTrue(chosen.completed)
            self.assertTrue(chosen.switched)

        with self.subTest(gain=0):
            chosen, _ = self._choose_with_scores(position, result, ((0, 10), (0, 10)))
            self.assertEqual(chosen.move, result.move)
            self.assertTrue(chosen.completed)
            self.assertFalse(chosen.switched)


if __name__ == "__main__":
    unittest.main()
