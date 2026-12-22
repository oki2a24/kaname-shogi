"""高速化on/off切り分けとAlphaBeta4Lv1OrderedFast方式の契約を確認する。"""

import random
import time
import unittest
from fractions import Fraction
from unittest.mock import patch

from kaname_shogi import cli, game_search, movegen, usi_engine
from kaname_shogi.model import Board, Position, Side, create_initial_position
from kaname_shogi.movegen import (
    MoveSelectionPolicy,
    SearchCompletion,
    SearchResult,
    is_in_check,
    legal_moves,
)
from kaname_shogi.search import alpha_beta, shogi
from kaname_shogi.search_control import SearchControl
from kaname_shogi.sfen import parse_sfen
from kaname_shogi.time_management import SearchBudget, TimeManagementConfig


def _fast_policy():
    """Fast方式のpolicy値を返し、未実装なら失敗させるテスト用操作。"""
    policy = getattr(MoveSelectionPolicy, "FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST", None)
    if policy is None:
        raise AssertionError("Fast方式のpolicyがまだ実装されていません")
    return policy


def _scope(enabled):
    """高速化on/offの範囲操作を返し、未実装なら失敗させるテスト用操作。"""
    scope = getattr(movegen, "fast_movegen_scope", None)
    if scope is None:
        raise AssertionError("fast_movegen_scopeがまだ実装されていません")
    return scope(enabled)


class FastMovegenEquivalenceTests(unittest.TestCase):
    def test_legal_moves_same_with_speedup_on_and_off(self):
        """高速化on/offで合法手の一覧と順序が一致する。

        why: 事前除外や玉位置キャッシュが合法手の集合・順序を
        変えると、速度だけの差を測る前提が崩れるため。
        """
        sfens = (
            None,
            "8k/9/4g4/4p4/4RS3/9/9/9/K8 b P 1",
            "8k/4p4/9/9/4RS3/9/9/9/K8 w p 1",
            "8k/9/9/9/9/9/9/4r4/4K4 b - 1",
        )
        for sfen in sfens:
            position = (
                create_initial_position() if sfen is None else parse_sfen(sfen).position
            )
            with _scope(True):
                fast_moves = legal_moves(position)
            with _scope(False):
                slow_moves = legal_moves(position)
            self.assertEqual(fast_moves, slow_moves, sfen)

    def test_search_same_move_score_and_nodes_on_and_off(self):
        """高速化on/offで深さ4探索の選ぶ手・評価値・訪問数が一致する。

        why: 合法手が同じでも探索側の配線で順序や評価が変わると、
        Fast対Orderedが速度だけの比較にならないため。
        """
        for sfen in (
            "8k/9/4g4/4p4/4RS3/9/9/9/K8 b - 1",
            "8k/9/4g4/4p4/4RS3/9/9/9/K8 b P 1",
        ):
            position = parse_sfen(sfen).position
            results = []
            for enabled in (True, False):
                results.append(
                    alpha_beta.search(
                        position,
                        4,
                        shogi.make_operations(
                            Side.SENTE,
                            evaluation="lv1",
                            move_ordering=True,
                            fast_movegen=enabled,
                        ),
                    )
                )
            self.assertEqual(results[0].move, results[1].move, sfen)
            self.assertEqual(results[0].score, results[1].score, sfen)
            self.assertEqual(results[0].visited_nodes, results[1].visited_nodes, sfen)

    def test_speedup_off_scans_for_king_and_tries_impossible_drops(self):
        """高速化offでは玉位置走査と不可能な駒打ちの試行に戻る。

        why: on/offの切り替えが配線だけで実際には高速化したまま
        だと、Orderedが高速化なしという前提が崩れるため。
        時間ではなく、キャッシュ参照回数と局面コピー回数で見る。
        """
        position = create_initial_position()
        counts = {}
        for enabled in (True, False):
            with (
                patch.object(
                    Board, "king_square", autospec=True, wraps=Board.king_square
                ) as king_square,
                patch.object(
                    Position, "copy", autospec=True, wraps=Position.copy
                ) as copy_position,
                _scope(enabled),
            ):
                legal_moves(position)
            counts[enabled] = (king_square.call_count, copy_position.call_count)
        self.assertGreater(counts[True][0], 0)
        self.assertEqual(counts[False][0], 0)
        self.assertGreater(counts[False][1], counts[True][1])

    def test_default_scope_is_speedup_on_and_scope_restores(self):
        """既定は高速化ありで、範囲を抜けると元の設定へ戻る。

        why: 既定が変わると既存方式の速度が無言で変わり、
        戻し漏れがあると次の方式の探索まで汚染されるため。
        """
        position = create_initial_position()
        with patch.object(
            Board, "king_square", autospec=True, wraps=Board.king_square
        ) as king_square:
            is_in_check(position.board, Side.SENTE)
            self.assertGreater(king_square.call_count, 0)
            king_square.reset_mock()
            with _scope(False):
                is_in_check(position.board, Side.SENTE)
                self.assertEqual(king_square.call_count, 0)
                with _scope(True):
                    is_in_check(position.board, Side.SENTE)
                    self.assertGreater(king_square.call_count, 0)
                king_square.reset_mock()
                is_in_check(position.board, Side.SENTE)
                self.assertEqual(king_square.call_count, 0)
            king_square.reset_mock()
            is_in_check(position.board, Side.SENTE)
            self.assertGreater(king_square.call_count, 0)


class FastPolicyTests(unittest.TestCase):
    def test_fast_and_ordered_wiring_differ_only_in_speedup(self):
        """FastとOrderedは高速化on/offだけが違う配線で探索する。

        why: 深さ・評価・並び替えまで違うと、直接対局で
        高速化だけの効果を分けて測れないため。
        """
        position = parse_sfen("8k/9/4g4/4p4/4RS3/9/9/9/K8 b - 1").position
        cases = (
            (_fast_policy(), True),
            (MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED, False),
            (MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_NMP, True),
        )
        for policy, fast_movegen in cases:
            with patch.object(
                game_search.shogi,
                "make_operations",
                wraps=game_search.shogi.make_operations,
            ) as make_operations:
                move = game_search.choose_move(
                    position, legal_moves(position), policy, random.Random(1)
                )
            make_operations.assert_called_once_with(
                Side.SENTE,
                evaluation="lv1",
                move_ordering=True,
                null_move_pruning=(
                    policy is MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_NMP
                ),
                fast_movegen=fast_movegen,
            )
            self.assertIn(move, legal_moves(position))

    def test_fast_policy_controlled_wiring(self):
        """制御付き経路でもFast方式は高速化ありで探索する。

        why: 実戦の時計付き探索は制御付き経路を通るため、
        片方だけ配線すると対局測定の前提が崩れるため。
        """
        position = create_initial_position()
        control = SearchControl(SearchBudget(300, 600), time.monotonic_ns())
        with patch.object(
            game_search.shogi,
            "make_controlled_operations",
            wraps=game_search.shogi.make_controlled_operations,
        ) as make_operations:
            result = game_search.search_move_detailed(
                position, _fast_policy(), random.Random(1), control
            )
        make_operations.assert_called_once_with(
            Side.SENTE,
            evaluation="lv1",
            move_ordering=True,
            null_move_pruning=False,
            fast_movegen=True,
        )
        self.assertIn(result.response.move, legal_moves(position))

    def test_usi_difficulty_lists_fast_first_as_default(self):
        """USI DifficultyでFastが最上位に並び既定値もFastである。

        why: 選別でOrderedを上回ったFastが最上位でなく既定値も
        Fastでないと、要の次の対戦相手として開いたときに選ばれないため。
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
            "type combo default AlphaBeta4Lv1OrderedFast "
            "var AlphaBeta4Lv1OrderedFast var AlphaBeta4Lv1Ordered "
            "var AlphaBeta4Lv1 var AlphaBeta4Lv1OrderedNmp "
            "var AlphaBeta4Lv1OrderedFastA2F var AlphaBeta2Lv1",
            option_line,
        )

    def test_usi_setoption_fast_applies_fast_policy(self):
        """USIでAlphaBeta4Lv1OrderedFastを選ぶとFast方式で探索する。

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
                "setoption name Difficulty value AlphaBeta4Lv1OrderedFast",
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
        self.assertEqual(calls, [_fast_policy()])

    def test_cli_choice_17_selects_fast_policy(self):
        """通常CLIの17番で高速化あり方式を選べる。

        why: CLI選択肢への追加漏れで、CVC操作確認や対局で
        新方式を使えない誤りを検出するため。
        """
        outputs = []
        answers = iter(["17", "1"])
        policy = cli.choose_move_selection_policy(
            input_fn=lambda: next(answers), output_fn=outputs.append
        )
        self.assertEqual(policy, _fast_policy())
        self.assertIn(
            "17: 探索手数：αβ最大4手＋Lv1手作り評価＋並び替え＋高速化", outputs[0]
        )


if __name__ == "__main__":
    unittest.main()
