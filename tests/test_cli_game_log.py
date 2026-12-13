"""通常CLIの静止探索選択と対局イベント記録を検証する。"""

import inspect
import json
import random
import sys
import unittest
from contextlib import redirect_stdout
from fractions import Fraction
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from kaname_shogi import __main__ as entrypoint
from kaname_shogi import cli, game_search, movegen, usi_engine
from kaname_shogi.cli_clock import CliClockSettings
from kaname_shogi.game_log import GameLog, GameLogError
from kaname_shogi.game_search import GameSearchResult
from kaname_shogi.model import Side, create_initial_position
from kaname_shogi.movegen import MoveSelectionPolicy, SearchCompletion, SearchResult
from kaname_shogi.repetition import RepetitionOutcome, RepetitionOutcomeKind
from kaname_shogi.search.result import ControlledCompletion
from kaname_shogi.sfen import SfenPosition, format_sfen
from kaname_shogi.time_management import TimeManagementConfig


class CliGameLogTests(unittest.TestCase):
    def test_policy_menu_adds_q2_q4_and_keeps_existing_numbering(self):
        """q2/q4を9/10で選び、既存方式番号と空入力を保つ。

        既存番号をずらす、q2/q4を逆に割り当てる、既定ランダムを変える誤りを検出する。
        """
        cases = (
            ("5", MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA),
            ("9", MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2),
            ("10", MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q4),
            ("", MoveSelectionPolicy.RANDOM),
        )
        for value, expected in cases:
            with self.subTest(value=value):
                outputs = []
                inputs = iter((value, ""))
                selected = cli.choose_move_selection_policy(
                    input_fn=lambda inputs=inputs: next(inputs),
                    output_fn=outputs.append,
                )
                self.assertEqual(selected, expected)
                if value in ("9", "10"):
                    self.assertIn("9:", outputs[0])
                    self.assertIn("10:", outputs[0])

    @staticmethod
    def _time_config():
        return TimeManagementConfig(20, Fraction(2), Fraction(3, 4), 0)

    def test_cvc_events_capture_one_search_once_and_terminal_reason(self):
        """一回のCVC探索を時間内計時し、結果・着手・EOFを順に保存する。

        検索をログ用に二度呼ぶ、turn_startを計時内へ入れる、EOFを勝敗へ変える誤りを検出する。
        """
        position = create_initial_position()
        move = movegen.legal_moves(position)[0]
        detailed = GameSearchResult(
            SearchResult(SearchCompletion.COMPLETE, move),
            ControlledCompletion.COMPLETE,
            4,
            False,
        )
        events = []
        trace = []
        times = iter((0, 12_000_000, 15_000_000))
        q2 = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2
        baseline = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA

        def search_once(position, policy, rng, control):
            trace.append("search")
            if trace.count("search") == 2:
                raise EOFError
            return detailed

        def now_ns():
            trace.append("clock")
            return next(times)

        def event_sink(event):
            trace.append(event["event"])
            events.append(event)

        with patch.object(
            game_search, "search_move_detailed", side_effect=search_once
        ) as search_mock:
            record = cli.run_game(
                mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                move_selection_policies={Side.SENTE: q2, Side.GOTE: baseline},
                clock_settings=CliClockSettings(600_000, 30_000),
                time_config=self._time_config(),
                now_ns=now_ns,
                event_sink=event_sink,
                log_metadata={"provenance": {"git_head": "abc"}},
                output_fn=lambda _: None,
            )

        self.assertEqual(search_mock.call_count, 2)
        self.assertEqual(len(record.moves), 1)
        self.assertEqual(
            [item["event"] for item in events],
            ["game_start", "turn_start", "turn_result", "turn_start", "game_end"],
        )
        start, turn_start, turn_result, second_turn, end = events
        self.assertEqual(start["policies"], {"sente": q2.name, "gote": baseline.name})
        self.assertEqual(start["provenance"], {"git_head": "abc"})
        self.assertEqual(turn_start["sfen_before"], start["initial_sfen"])
        self.assertEqual(turn_start["ply"], 0)
        self.assertEqual(turn_start["side"], "sente")
        self.assertEqual(turn_start["turn_id"], turn_result["turn_id"])
        self.assertEqual(turn_result["elapsed_ns"], 12_000_000)
        self.assertEqual(turn_result["remaining_before_ns"]["sente"], 600_000_000_000)
        self.assertEqual(turn_result["remaining_after_ns"]["sente"], 599_988_000_000)
        self.assertEqual(turn_result["completed_depth"], 4)
        self.assertEqual(turn_result["move_source"], "completed_iteration")
        self.assertTrue(turn_result["applied"])
        self.assertEqual(second_turn["ply"], 1)
        self.assertEqual(end["reason"], "eof")
        self.assertEqual(end["status"], "interrupted")
        self.assertIsNone(end["winner"])
        self.assertEqual(end["ply"], 1)
        self.assertLess(trace.index("turn_start"), trace.index("clock"))
        second_clock = trace.index("clock", trace.index("clock") + 1)
        self.assertLess(trace.index("search"), second_clock)
        self.assertLess(second_clock, trace.index("turn_result"))

    def test_opening_seed_metadata_and_policy_sequence_are_logged(self):
        """game_startへseedと8手長を記録し、turn policy境界も残す。

        再現条件の欠落やランダム序盤を比較policyとして記録する誤りを検出する。
        """
        # why: 後から序盤と比較区間を正しく分けて合法再生・分析できるようにするため。
        self.assertIn(
            "opening_random_plies", inspect.signature(cli.run_game).parameters
        )
        seed = 2026110801
        q2 = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2
        baseline = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA
        events = []
        search_calls = 0
        original_search = game_search.search_move_detailed

        def stop_after_opening(position, policy, rng, control):
            nonlocal search_calls
            search_calls += 1
            if search_calls == 9:
                raise EOFError
            if policy is not MoveSelectionPolicy.RANDOM:
                return SearchResult(
                    SearchCompletion.COMPLETE, movegen.legal_moves(position)[0]
                )
            return original_search(position, policy, rng, control)

        with patch.object(
            game_search, "search_move_detailed", side_effect=stop_after_opening
        ):
            record = cli.run_game(
                mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                move_selection_policies={Side.SENTE: q2, Side.GOTE: baseline},
                clock_settings=CliClockSettings(600_000, 30_000),
                time_config=self._time_config(),
                now_ns=lambda: 0,
                rng=random.Random(seed),
                opening_random_plies=8,
                event_sink=events.append,
                log_metadata={"opening_seed": seed, "opening_random_plies": 8},
                output_fn=lambda _: None,
            )

        start = next(event for event in events if event["event"] == "game_start")
        turn_starts = [event for event in events if event["event"] == "turn_start"]
        turn_results = [event for event in events if event["event"] == "turn_result"]
        self.assertEqual(start["opening_seed"], seed)
        self.assertEqual(start["opening_random_plies"], 8)
        self.assertEqual(len(record.moves), 8)
        self.assertEqual([event["ply"] for event in turn_starts[:8]], list(range(8)))
        self.assertEqual(
            [event["policy"] for event in turn_starts[:8]],
            [MoveSelectionPolicy.RANDOM.name] * 8,
        )
        self.assertEqual(turn_starts[8]["ply"], 8)
        self.assertEqual(turn_starts[8]["policy"], q2.name)
        self.assertEqual([event["ply"] for event in turn_results], list(range(8)))
        self.assertTrue(all(event["applied"] for event in turn_results))

    def test_logged_sfen_move_number_matches_each_ply(self):
        """ターン開始・結果・終局のSFEN手数は0始まりplyに1を足した値になる。

        plyの半分でしかSFEN手数を進めず、同一局面の再現位置を誤って示す不具合を検出する。
        """
        # why: USI局面再生で各指し手後に1増えるSFEN手数とCLI分析ログを一致させるため。
        events = []
        search_calls = 0

        def stop_after_three_plies(position, policy, rng, control):
            nonlocal search_calls
            search_calls += 1
            if search_calls > 3:
                raise EOFError
            return SearchResult(
                SearchCompletion.COMPLETE, movegen.legal_moves(position)[0]
            )

        with patch.object(
            game_search, "search_move_detailed", side_effect=stop_after_three_plies
        ):
            record = cli.run_game(
                mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                move_selection_policies={
                    Side.SENTE: MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA,
                    Side.GOTE: MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA,
                },
                clock_settings=CliClockSettings(600_000, 30_000),
                time_config=self._time_config(),
                now_ns=lambda: 0,
                event_sink=events.append,
                output_fn=lambda _: None,
            )

        turn_starts = [event for event in events if event["event"] == "turn_start"]
        turn_results = [event for event in events if event["event"] == "turn_result"]
        end = next(event for event in events if event["event"] == "game_end")
        self.assertEqual(len(record.moves), 3)
        self.assertEqual(len(turn_results), 3)
        for event in (*turn_starts, *turn_results):
            with self.subTest(event=event["event"], ply=event["ply"]):
                self.assertEqual(
                    event["sfen_before"],
                    format_sfen(
                        SfenPosition(record.position_at(event["ply"]), event["ply"] + 1)
                    ),
                )
        self.assertEqual(
            end["final_sfen"],
            format_sfen(SfenPosition(record.current_position, end["ply"] + 1)),
        )

    def test_timeout_boundary_is_logged_and_candidate_is_not_applied(self):
        """秒読み期限の一ns手前は着手し、等号では時間切れとして候補を棄却する。

        期限判定と同じ整数時間式を独立値で確認し、期限超過候補の適用を検出する。
        """
        q2 = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2
        position = create_initial_position()
        move = movegen.legal_moves(position)[0]
        detailed = GameSearchResult(
            SearchResult(SearchCompletion.COMPLETE, move),
            ControlledCompletion.COMPLETE,
            4,
            False,
        )
        settings = CliClockSettings(10, 30)
        deadline_ns = 40_000_000
        starting_position = create_initial_position()
        for side in Side:
            for elapsed, expected_margin in (
                (39_999_999, 1),
                (40_000_000, 0),
                (40_000_001, -1),
            ):
                with self.subTest(side=side, elapsed=elapsed):
                    events = []
                    now = iter((100, 100 + elapsed, 100 + elapsed + 1))
                    initial = starting_position.copy()
                    initial.side_to_move = side
                    move = movegen.legal_moves(initial)[0]
                    side_result = GameSearchResult(
                        SearchResult(SearchCompletion.COMPLETE, move),
                        ControlledCompletion.COMPLETE,
                        4,
                        False,
                    )
                    with (
                        patch.object(
                            cli, "create_initial_position", return_value=initial
                        ),
                        patch.object(
                            game_search,
                            "search_move_detailed",
                            side_effect=(side_result, EOFError),
                        ),
                    ):
                        record = cli.run_game(
                            mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                            move_selection_policies={Side.SENTE: q2, Side.GOTE: q2},
                            clock_settings=settings,
                            time_config=self._time_config(),
                            now_ns=lambda now=now: next(now),
                            event_sink=events.append,
                            output_fn=lambda _: None,
                        )
                    result = next(
                        item for item in events if item["event"] == "turn_result"
                    )
                    expired = expected_margin <= 0
                    other_side = Side.GOTE if side is Side.SENTE else Side.SENTE
                    self.assertEqual(result["side"], side.name.lower())
                    self.assertEqual(result["expired"], expired)
                    self.assertEqual(result["deadline_margin_ns"], expected_margin)
                    self.assertEqual(result["applied"], not expired)
                    self.assertEqual(len(record.moves), 0 if expired else 1)
                    self.assertEqual(
                        result["remaining_after_ns"][other_side.name.lower()],
                        10_000_000,
                    )
                    if expired:
                        end = events[-1]
                        expected_winner = other_side.name.lower()
                        self.assertEqual(
                            (end["reason"], end["winner"]),
                            ("timeout", expected_winner),
                        )

        for elapsed, expected_margin in ((29_999_999, 1), (30_000_000, 0)):
            with self.subTest(remaining_zero=True, elapsed=elapsed):
                events = []
                now = iter((100, 100 + elapsed, 100 + elapsed + 1))
                with patch.object(
                    game_search,
                    "search_move_detailed",
                    side_effect=(detailed, EOFError),
                ):
                    record = cli.run_game(
                        mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                        move_selection_policies={Side.SENTE: q2, Side.GOTE: q2},
                        clock_settings=CliClockSettings(0, 30),
                        time_config=self._time_config(),
                        now_ns=lambda now=now: next(now),
                        event_sink=events.append,
                        output_fn=lambda _: None,
                    )
                result = next(item for item in events if item["event"] == "turn_result")
                self.assertEqual(result["remaining_before_ns"]["sente"], 0)
                self.assertEqual(result["deadline_margin_ns"], expected_margin)
                self.assertEqual(result["expired"], expected_margin == 0)
                self.assertEqual(result["applied"], expected_margin == 1)
                self.assertEqual(len(record.moves), int(expected_margin == 1))

        suppressed = GameSearchResult(
            SearchResult(SearchCompletion.SUPPRESSED, None),
            ControlledCompletion.SUPPRESSED,
            None,
            False,
        )
        events = []
        times = iter((0, deadline_ns))
        with patch.object(game_search, "search_move_detailed", return_value=suppressed):
            record = cli.run_game(
                mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                move_selection_policies={Side.SENTE: q2, Side.GOTE: q2},
                clock_settings=settings,
                time_config=self._time_config(),
                now_ns=lambda: next(times),
                event_sink=events.append,
                output_fn=lambda _: None,
            )
        result = next(item for item in events if item["event"] == "turn_result")
        self.assertTrue(result["expired"])
        self.assertFalse(result["applied"])
        self.assertEqual(
            (events[-1]["reason"], events[-1]["winner"]), ("suppressed", None)
        )
        self.assertEqual(record.moves, ())

    def test_search_completion_and_move_source_are_logged_without_research(self):
        """完了・停止・上限・予備手・手なし・抑制を詳細のまま記録する。

        静止探索上限の理由を消す、浅い完了手と合法予備手を混同する、ログ生成時に
        探索を再実行する誤りを検出する。
        """
        position = create_initial_position()
        move = movegen.legal_moves(position)[0]
        cases = (
            (
                "complete",
                SearchCompletion.COMPLETE,
                move,
                ControlledCompletion.COMPLETE,
                4,
                False,
                "completed_iteration",
                False,
            ),
            (
                "legacy_detail_unknown",
                SearchCompletion.COMPLETE,
                move,
                None,
                None,
                None,
                "unknown",
                False,
            ),
            (
                "stopped_after_iteration",
                SearchCompletion.INTERRUPTED,
                move,
                ControlledCompletion.STOPPED,
                2,
                False,
                "completed_iteration",
                False,
            ),
            (
                "quiescence_limit_after_iteration",
                SearchCompletion.INTERRUPTED,
                move,
                ControlledCompletion.QUIESCENCE_LIMIT,
                2,
                False,
                "completed_iteration",
                False,
            ),
            (
                "quiescence_limit_fallback",
                SearchCompletion.INTERRUPTED,
                move,
                ControlledCompletion.QUIESCENCE_LIMIT,
                None,
                True,
                "legal_fallback",
                False,
            ),
            (
                "stopped_fallback",
                SearchCompletion.INTERRUPTED,
                move,
                ControlledCompletion.STOPPED,
                None,
                True,
                "legal_fallback",
                False,
            ),
            (
                "stopped_evaluated_partial",
                SearchCompletion.INTERRUPTED,
                move,
                ControlledCompletion.STOPPED,
                1,
                False,
                "evaluated_partial",
                True,
            ),
            (
                "no_legal_move",
                SearchCompletion.COMPLETE,
                None,
                ControlledCompletion.NO_LEGAL_MOVE,
                None,
                False,
                "none",
                False,
            ),
            (
                "suppressed",
                SearchCompletion.SUPPRESSED,
                None,
                ControlledCompletion.SUPPRESSED,
                None,
                False,
                "none",
                False,
            ),
        )
        q2 = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2
        for (
            label,
            response_state,
            candidate,
            search_state,
            depth,
            fallback,
            source,
            partial,
        ) in cases:
            with self.subTest(case=label):
                detailed = GameSearchResult(
                    SearchResult(response_state, candidate),
                    search_state,
                    depth,
                    fallback,
                    partial,
                )
                events = []
                answers = (detailed, EOFError) if candidate is not None else (detailed,)
                with patch.object(
                    game_search, "search_move_detailed", side_effect=answers
                ) as search:
                    cli.run_game(
                        mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                        move_selection_policies={Side.SENTE: q2, Side.GOTE: q2},
                        clock_settings=CliClockSettings(600_000, 30_000),
                        time_config=self._time_config(),
                        now_ns=lambda: 0,
                        event_sink=events.append,
                        output_fn=lambda _: None,
                    )
                result = next(item for item in events if item["event"] == "turn_result")
                self.assertEqual(
                    result["search_completion"],
                    None if search_state is None else search_state.name.lower(),
                )
                self.assertEqual(result["completed_depth"], depth)
                self.assertEqual(result["move_source"], source)
                self.assertEqual(
                    result["response_completion"], response_state.name.lower()
                )
                self.assertEqual(result["applied"], candidate is not None)
                self.assertEqual(search.call_count, 2 if candidate is not None else 1)
                if label == "no_legal_move":
                    self.assertEqual(
                        (
                            events[-1]["reason"],
                            events[-1]["status"],
                            events[-1]["winner"],
                        ),
                        ("checkmate", "completed", "gote"),
                    )
                if label == "suppressed":
                    self.assertEqual(
                        (
                            events[-1]["reason"],
                            events[-1]["status"],
                            events[-1]["winner"],
                        ),
                        ("suppressed", "interrupted", None),
                    )

    def test_repetition_end_events_preserve_winner_and_unresolved_status(self):
        """千日手・連続王手負け・未裁定を勝者と状態に分けて記録する。

        通常千日手から勝者を捏造する、連続王手の勝者を逆にする、未裁定を完局扱いする
        誤りを検出する。
        """
        position = create_initial_position()
        move = movegen.legal_moves(position)[0]
        detailed = GameSearchResult(
            SearchResult(SearchCompletion.COMPLETE, move),
            ControlledCompletion.COMPLETE,
            4,
            False,
        )
        cases = (
            (RepetitionOutcomeKind.REPETITION, None, "repetition", "completed", None),
            (
                RepetitionOutcomeKind.PERPETUAL_CHECK_LOSS,
                Side.SENTE,
                "perpetual_check_loss",
                "completed",
                "gote",
            ),
            (
                RepetitionOutcomeKind.UNRESOLVED_DOUBLE_PERPETUAL_CHECK,
                None,
                "unresolved_double_perpetual_check",
                "interrupted",
                None,
            ),
        )
        for kind, loser, reason, status, winner in cases:
            with self.subTest(reason=reason):
                events = []
                with (
                    patch.object(
                        game_search, "search_move_detailed", return_value=detailed
                    ) as search,
                    patch.object(
                        cli.RepetitionTracker,
                        "add_position",
                        return_value=RepetitionOutcome(kind, loser),
                    ),
                ):
                    record = cli.run_game(
                        mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                        move_selection_policies={
                            Side.SENTE: MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2,
                            Side.GOTE: MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q4,
                        },
                        clock_settings=CliClockSettings(600_000, 30_000),
                        time_config=self._time_config(),
                        now_ns=lambda: 0,
                        event_sink=events.append,
                        output_fn=lambda _: None,
                    )
                end = events[-1]
                self.assertEqual(search.call_count, 1)
                self.assertEqual(len(record.moves), 1)
                self.assertEqual(
                    (end["reason"], end["status"], end["winner"]),
                    (reason, status, winner),
                )

    def test_interruption_and_search_fault_end_events_are_distinct(self):
        """EOF・Ctrl-C・探索故障を勝敗のない別状態で記録する。

        入力中断を勝者付き完局へ変える、探索故障を中断や正常完了へ変える誤りを検出する。
        """
        q2 = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2
        cases = (
            (EOFError(), "eof", "interrupted", None, False),
            (KeyboardInterrupt(), "keyboard_interrupt", "interrupted", None, False),
            (RuntimeError("search fault"), "exception", "fault", None, True),
        )
        for error, reason, status, winner, expect_raise in cases:
            with self.subTest(reason=reason):
                events = []
                with patch.object(
                    game_search, "search_move_detailed", side_effect=error
                ):
                    if expect_raise:
                        with self.assertRaises(RuntimeError):
                            cli.run_game(
                                mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                                move_selection_policies={Side.SENTE: q2, Side.GOTE: q2},
                                clock_settings=CliClockSettings(600_000, 30_000),
                                time_config=self._time_config(),
                                now_ns=lambda: 0,
                                event_sink=events.append,
                                output_fn=lambda _: None,
                            )
                    else:
                        cli.run_game(
                            mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                            move_selection_policies={Side.SENTE: q2, Side.GOTE: q2},
                            clock_settings=CliClockSettings(600_000, 30_000),
                            time_config=self._time_config(),
                            now_ns=lambda: 0,
                            event_sink=events.append,
                            output_fn=lambda _: None,
                        )
                end = events[-1]
                self.assertEqual(
                    (end["reason"], end["status"], end["winner"]),
                    (reason, status, winner),
                )
                if reason == "exception":
                    self.assertEqual(end["error_type"], "RuntimeError")

    def test_end_log_failure_is_reported_and_preserves_search_error(self):
        """終局ログ故障は成功扱いせず、探索故障が併発すれば元例外を保つ。

        終局保存失敗の後も完了を返す誤りと、二次ログ故障で探索原因を隠す誤りを検出する。
        """
        q2 = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2
        no_legal = GameSearchResult(
            SearchResult(SearchCompletion.COMPLETE, None),
            ControlledCompletion.NO_LEGAL_MOVE,
            None,
            False,
        )
        events = []

        def fail_at_end(event):
            events.append(event["event"])
            if event["event"] == "game_end":
                raise GameLogError("end", OSError("disk full"))

        with patch.object(game_search, "search_move_detailed", return_value=no_legal):
            with self.assertRaises(GameLogError):
                cli.run_game(
                    mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                    move_selection_policies={Side.SENTE: q2, Side.GOTE: q2},
                    clock_settings=CliClockSettings(600_000, 30_000),
                    time_config=self._time_config(),
                    now_ns=lambda: 0,
                    event_sink=fail_at_end,
                    output_fn=lambda _: None,
                )
        self.assertEqual(
            events, ["game_start", "turn_start", "turn_result", "game_end"]
        )

        events = []

        def fail_end_after_search_error(event):
            events.append(event["event"])
            if event["event"] == "game_end":
                raise GameLogError("end", OSError("disk full"))

        search_error = RuntimeError("original search fault")
        with patch.object(
            game_search, "search_move_detailed", side_effect=search_error
        ):
            with self.assertRaises(RuntimeError) as raised:
                cli.run_game(
                    mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                    move_selection_policies={Side.SENTE: q2, Side.GOTE: q2},
                    clock_settings=CliClockSettings(600_000, 30_000),
                    time_config=self._time_config(),
                    now_ns=lambda: 0,
                    event_sink=fail_end_after_search_error,
                    output_fn=lambda _: None,
                )
        self.assertIs(raised.exception, search_error)
        self.assertTrue(
            any(
                "終局ログも保存できませんでした" in note
                for note in search_error.__notes__
            )
        )

    def test_sink_interrupt_is_wrapped_without_retrying_the_sink(self):
        """ログsink由来のEOF/Ctrl-Cを保存故障として返し、再書込しない。

        書込中断を対局入力の終了と誤認してgame_endを再送し、部分ログを壊す誤りを検出する。
        """
        q2 = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2
        for interruption in (
            KeyboardInterrupt("write interrupted"),
            EOFError("write eof"),
        ):
            with self.subTest(interruption=type(interruption).__name__):
                attempts = []

                def interrupted_sink(
                    event, attempts=attempts, interruption=interruption
                ):
                    attempts.append(event["event"])
                    raise interruption

                caught = None
                try:
                    cli.run_game(
                        mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                        move_selection_policies={Side.SENTE: q2, Side.GOTE: q2},
                        clock_settings=CliClockSettings(600_000, 30_000),
                        time_config=self._time_config(),
                        now_ns=lambda: 0,
                        event_sink=interrupted_sink,
                        output_fn=lambda _: None,
                    )
                except BaseException as error:
                    caught = error
                self.assertEqual(attempts, ["game_start"])
                self.assertIsInstance(caught, GameLogError)
                self.assertIs(caught.__cause__, interruption)

    def test_initial_log_failure_stops_before_search_and_turn_log_failure_stops_game(
        self,
    ):
        """開始ログ故障では探索せず、着手結果ログ故障は黙って続行しない。

        ログ欠落のまま通常完局を返す誤りと、開始前の観測失敗後も探索する誤りを検出する。
        """
        q2 = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2
        position = create_initial_position()
        move = movegen.legal_moves(position)[0]
        detailed = GameSearchResult(
            SearchResult(SearchCompletion.COMPLETE, move),
            ControlledCompletion.COMPLETE,
            4,
            False,
        )
        options = {
            "mode": cli.GameMode.COMPUTER_VS_COMPUTER,
            "move_selection_policies": {Side.SENTE: q2, Side.GOTE: q2},
            "clock_settings": CliClockSettings(600_000, 30_000),
            "time_config": self._time_config(),
            "now_ns": iter((0, 1_000_000)).__next__,
            "output_fn": lambda _: None,
        }
        with patch.object(game_search, "search_move_detailed") as search:

            def fail_at_start(event):
                raise GameLogError("start", OSError("disk full"))

            with self.assertRaises(GameLogError):
                cli.run_game(**options, event_sink=fail_at_start)
            search.assert_not_called()

        def fail_at_result(event):
            if event["event"] == "turn_result":
                raise GameLogError("write", OSError("disk full"))

        with patch.object(game_search, "search_move_detailed", return_value=detailed):
            with self.assertRaises(GameLogError):
                cli.run_game(
                    **{**options, "now_ns": iter((0, 1_000_000)).__next__},
                    event_sink=fail_at_result,
                )

    def test_main_game_log_creates_one_file_and_rejects_non_cvc(self):
        """--game-logはCVCだけで新規ログを作り、既存ファイルを保護する。

        HVH/HVCでログを始める誤り、既存データを上書きする誤りを検出する。
        """
        settings = CliClockSettings(600_000, 30_000)
        config = self._time_config()
        q2 = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2
        q4 = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q4
        position = create_initial_position()
        move = movegen.legal_moves(position)[0]
        detailed = GameSearchResult(
            SearchResult(SearchCompletion.COMPLETE, move),
            ControlledCompletion.COMPLETE,
            4,
            False,
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "game.jsonl"
            with (
                redirect_stdout(StringIO()),
                patch.object(
                    entrypoint,
                    "choose_game_mode",
                    return_value=cli.GameMode.COMPUTER_VS_COMPUTER,
                ),
                patch.object(
                    entrypoint, "choose_move_selection_policy", side_effect=(q2, q4)
                ),
                patch.object(
                    entrypoint, "choose_clock_settings", return_value=settings
                ),
                patch.object(
                    entrypoint, "load_time_management_config", return_value=config
                ),
                patch.object(
                    entrypoint, "collect_provenance", return_value={"git_head": "abc"}
                ),
                patch.object(
                    game_search,
                    "search_move_detailed",
                    side_effect=(detailed, EOFError),
                ),
                patch("builtins.print") as output,
            ):
                result = entrypoint.main(["--game-log", str(path)])
            self.assertEqual(result, 0)
            events = [
                json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(
                [event["event"] for event in events],
                ["game_start", "turn_start", "turn_result", "turn_start", "game_end"],
            )
            self.assertTrue(
                all(event["format"] == "kaname-shogi-game-log-v1" for event in events)
            )
            self.assertEqual(events[0]["policies"], {"sente": q2.name, "gote": q4.name})
            self.assertEqual(events[0]["provenance"], {"git_head": "abc"})
            self.assertEqual(events[-1]["reason"], "eof")
            self.assertTrue(
                any(
                    "先手=探索手数" in call.args[0] and "q2" in call.args[0]
                    for call in output.call_args_list
                )
            )

            existing = Path(directory) / "existing.jsonl"
            existing.write_bytes(b"keep\n")
            with (
                redirect_stdout(StringIO()),
                patch.object(
                    entrypoint,
                    "choose_game_mode",
                    return_value=cli.GameMode.COMPUTER_VS_COMPUTER,
                ),
                patch.object(
                    entrypoint, "choose_move_selection_policy", side_effect=(q2, q4)
                ),
                patch.object(
                    entrypoint, "choose_clock_settings", return_value=settings
                ),
                patch.object(
                    entrypoint, "load_time_management_config", return_value=config
                ),
                patch.object(entrypoint, "run_game") as existing_run,
                patch("sys.stderr"),
            ):
                result = entrypoint.main(["--game-log", str(existing)])
            self.assertEqual(result, 1)
            self.assertEqual(existing.read_bytes(), b"keep\n")
            existing_run.assert_not_called()

            invalid_parent = Path(directory) / "missing" / "game.jsonl"
            with (
                patch.object(
                    entrypoint,
                    "choose_game_mode",
                    return_value=cli.GameMode.COMPUTER_VS_COMPUTER,
                ),
                patch.object(
                    entrypoint, "choose_move_selection_policy", side_effect=(q2, q4)
                ),
                patch.object(
                    entrypoint, "choose_clock_settings", return_value=settings
                ),
                patch.object(
                    entrypoint, "load_time_management_config", return_value=config
                ),
                patch.object(entrypoint, "run_game") as invalid_run,
                patch("sys.stderr"),
            ):
                self.assertEqual(
                    entrypoint.main(["--game-log", str(invalid_parent)]), 1
                )
                invalid_run.assert_not_called()

            close_failure_path = Path(directory) / "close-failure.jsonl"
            no_legal = GameSearchResult(
                SearchResult(SearchCompletion.COMPLETE, None),
                ControlledCompletion.NO_LEGAL_MOVE,
                None,
                False,
            )
            original_close = GameLog.close

            def close_then_fail(game_log):
                original_close(game_log)
                raise GameLogError("close", OSError("close failed"))

            with (
                redirect_stdout(StringIO()),
                patch.object(
                    entrypoint,
                    "choose_game_mode",
                    return_value=cli.GameMode.COMPUTER_VS_COMPUTER,
                ),
                patch.object(
                    entrypoint, "choose_move_selection_policy", side_effect=(q2, q4)
                ),
                patch.object(
                    entrypoint, "choose_clock_settings", return_value=settings
                ),
                patch.object(
                    entrypoint, "load_time_management_config", return_value=config
                ),
                patch.object(
                    game_search, "search_move_detailed", return_value=no_legal
                ),
                patch.object(GameLog, "close", new=close_then_fail),
                patch("sys.stderr"),
            ):
                self.assertEqual(
                    entrypoint.main(["--game-log", str(close_failure_path)]), 1
                )
            close_events = [
                json.loads(line)
                for line in close_failure_path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(close_events[-1]["event"], "game_end")

            with patch("sys.stderr"):
                with self.assertRaises(SystemExit) as invalid_arguments:
                    entrypoint.main(["--unknown-option"])
            self.assertEqual(invalid_arguments.exception.code, 2)

        with TemporaryDirectory() as directory:
            for mode in (
                cli.GameMode.HUMAN_VS_HUMAN,
                cli.GameMode.HUMAN_VS_COMPUTER,
            ):
                path = Path(directory) / f"{mode.value}.jsonl"
                with self.subTest(mode=mode):
                    with (
                        patch.object(entrypoint, "choose_game_mode", return_value=mode),
                        patch.object(
                            entrypoint, "choose_move_selection_policy"
                        ) as choose_policy,
                        patch.object(entrypoint, "run_game") as run_game,
                        patch("sys.stderr"),
                    ):
                        self.assertEqual(entrypoint.main(["--game-log", str(path)]), 1)
                        choose_policy.assert_not_called()
                        run_game.assert_not_called()
                        self.assertFalse(path.exists())

    def test_usi_difficulty_listing_exposes_quiescence_modes(self):
        """USI Difficulty一覧にq2/q4を公開する。

        通常CLIだけに留めて、USIから静止探索方式を選べない誤りを検出する。
        """
        # why: 実際のUSI初期応答でGUIへq2/q4が通知される契約を保つため。
        config = self._time_config()
        source = Mock()
        source.read_line.side_effect = (
            usi_engine._InputLine("usi", 0),
            usi_engine._InputLine("quit", 1),
            EOFError(),
        )
        output = StringIO()
        with (
            patch.object(
                usi_engine, "load_time_management_config", return_value=config
            ),
            patch.object(usi_engine, "_StdinLineSource", return_value=source),
            patch.object(sys, "stdin", StringIO("")),
            patch.object(sys, "stdout", output),
        ):
            self.assertEqual(usi_engine.main(), 0)
        difficulty_line = next(
            line
            for line in output.getvalue().splitlines()
            if line.startswith("option name Difficulty")
        )
        self.assertIn("var AlphaBeta4", difficulty_line)
        self.assertIn("var AlphaBeta4Q2", difficulty_line)
        self.assertIn("var AlphaBeta4Q4", difficulty_line)


if __name__ == "__main__":
    unittest.main()
