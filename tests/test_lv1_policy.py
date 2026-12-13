"""Lv1手作り評価方式のCLI・USI・探索接続を確認する。"""

import random
import time
import unittest
from fractions import Fraction
from unittest.mock import patch

from kaname_shogi import game_search, usi_engine
from kaname_shogi.evaluation import material_balance
from kaname_shogi.lv1_evaluation import evaluate_lv1
from kaname_shogi.model import Side, create_initial_position
from kaname_shogi.movegen import MoveSelectionPolicy, legal_moves
from kaname_shogi.search import shogi
from kaname_shogi.search_control import SearchControl
from kaname_shogi.time_management import SearchBudget, TimeManagementConfig
from kaname_shogi.usi_move import parse_usi_move
from kaname_shogi.usi_position import parse_usi_position


class Lv1PolicyTests(unittest.TestCase):
    def test_lv1_operations_evaluate_with_lv1_evaluation(self):
        """Lv1用操作セットの静的評価はLv1評価値と一致する。

        探索の末端評価が従来の駒得評価のままになる配線漏れを検出する。
        """
        # why: 方式名だけ追加して評価が差し替わらない誤りを防ぐため。
        # 歩を進めた局面は駒得差0だがLv1評価は正になる判別力のある局面。
        position = parse_usi_position("position startpos moves 7g7f").position
        self.assertEqual(material_balance(position, Side.SENTE), 0)
        self.assertGreater(evaluate_lv1(position, Side.SENTE), 0)
        self.assertEqual(
            evaluate_lv1(position, Side.GOTE), -evaluate_lv1(position, Side.SENTE)
        )
        operations = shogi.make_controlled_operations(Side.SENTE, evaluation="lv1")
        self.assertEqual(
            operations.evaluate(position),
            (0, evaluate_lv1(position, Side.SENTE)),
        )
        plain = shogi.make_operations(Side.SENTE, evaluation="lv1")
        self.assertEqual(
            plain.evaluate(position), (0, evaluate_lv1(position, Side.SENTE))
        )

    def test_game_search_lv1_policy_uses_lv1_operations(self):
        """制御付き探索はLv1方式でLv1評価の操作セットを使う。

        通常CLI・USIから選べても探索入口で未知方針になる誤りを検出する。
        """
        position = create_initial_position()
        control = SearchControl(SearchBudget(300, 600), time.monotonic_ns())
        with patch.object(
            game_search.shogi,
            "make_controlled_operations",
            wraps=game_search.shogi.make_controlled_operations,
        ) as make_operations:
            result = game_search.search_move_detailed(
                position,
                MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1,
                random.Random(1),
                control,
            )
        make_operations.assert_called_once_with(Side.SENTE, evaluation="lv1")
        self.assertIn(result.response.move, legal_moves(position))

    def test_usi_difficulty_alpha_beta4_lv1_returns_legal_bestmove(self):
        """USI DifficultyのAlphaBeta4Lv1で合法なbestmoveを返す。

        選択欄への追加漏れや、設定値から方針への対応漏れを検出する。
        """
        outputs = []
        commands = iter(
            [
                "usi",
                "setoption name Difficulty value AlphaBeta4Lv1",
                "position startpos moves 7g7f",
                "go btime 10000 wtime 10000 byoyomi 1000",
            ]
        )
        config = TimeManagementConfig(20, Fraction(2), Fraction(3, 4), 2000)

        # goの探索は別スレッドのため、応答がそろうまで短く待つ。
        def read():
            try:
                return next(commands)
            except StopIteration as error:
                deadline = time.monotonic() + 30
                while len(outputs) < 5 and time.monotonic() < deadline:
                    time.sleep(0.05)
                raise EOFError from error

        usi_engine.run_usi_engine(read, outputs.append, time_config=config)
        option_line = next(
            line for line in outputs if line.startswith("option name Difficulty")
        )
        self.assertIn("var AlphaBeta4Lv1", option_line)
        self.assertTrue(outputs[-1].startswith("bestmove "))
        position = parse_usi_position("position startpos moves 7g7f").position
        move = parse_usi_move(outputs[-1].split()[1])
        self.assertIn(move, legal_moves(position))


class Lv1EvaluationNameTests(unittest.TestCase):
    def test_unknown_evaluation_name_is_rejected_at_construction(self):
        """未知の評価名は操作セット構築時に拒否する。

        評価名の誤記が駒得評価への無言フォールバックになる誤りを検出する。
        """
        with self.assertRaises(ValueError):
            shogi.make_operations(Side.SENTE, evaluation="unknown")
        with self.assertRaises(ValueError):
            shogi.make_controlled_operations(Side.SENTE, evaluation="unknown")


if __name__ == "__main__":
    unittest.main()
