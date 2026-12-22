"""CLIの指し手解析と対局進行を検証する。"""

import inspect
import random
import unittest
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from kaname_shogi import cli, game_search
from kaname_shogi.cli_clock import CliClock, CliClockSettings
from kaname_shogi.cli_session import CliSession
from kaname_shogi.display import render_position
from kaname_shogi.game_record import GameRecord, RecordedDrop, RecordedMove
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
from kaname_shogi.repetition import (
    RepetitionOutcome,
    RepetitionOutcomeKind,
    RepetitionTracker,
)
from kaname_shogi.search import alpha_beta, minimax
from kaname_shogi.sfen import parse_sfen
from kaname_shogi.time_management import TimeManagementConfig

_TEST_TIME_CONFIG = TimeManagementConfig(20, Fraction(2), Fraction(3, 4), 0)
_TEST_CLOCK_SETTINGS = CliClockSettings(600_000, 30_000)


class CommandParsingTests(unittest.TestCase):
    def test_parses_help_command(self):
        """helpを公開コマンド型へ変換し、公開一覧の順序を保つ。

        単独helpの解析、HelpCommandの配置、大文字や余分な引数の形式エラーを確認し、
        公開境界の漏れや既存API順序の意図しない変更を検出する。
        """
        command = cli.parse_command("help")

        self.assertEqual(command, cli.HelpCommand())
        self.assertEqual(
            cli.__all__,
            (
                "GameMode",
                "choose_game_mode",
                "choose_move_selection_policy",
                "choose_clock_settings",
                "MoveCommand",
                "DropCommand",
                "ResignCommand",
                "SaveCommand",
                "LoadCommand",
                "HelpCommand",
                "Command",
                "parse_command",
                "run_game",
            ),
        )
        for invalid in ("help now", "HELP"):
            with self.subTest(command=invalid):
                with self.assertRaisesRegex(ValueError, "入力形式が正しくありません。"):
                    cli.parse_command(invalid)

    def test_parses_move_and_drop_with_halfwidth_or_fullwidth_input(self):
        """半角・全角の座標と空白を、移動・駒打ちの指示へ変換する。"""
        move = cli.parse_command("move　７　７　７　６")
        promoted = cli.parse_command("move 2 2 2 1 +")
        drop = cli.parse_command("drop　歩　５　５")

        self.assertIsInstance(move, cli.MoveCommand)
        self.assertEqual(
            (move.source, move.destination, move.promote),
            (Square(7, 7), Square(7, 6), False),
        )
        self.assertIsInstance(promoted, cli.MoveCommand)
        self.assertEqual(
            (promoted.source, promoted.destination, promoted.promote),
            (Square(2, 2), Square(2, 1), True),
        )
        self.assertIsInstance(drop, cli.DropCommand)
        self.assertEqual(
            (drop.piece_type, drop.destination), (BasicPieceType.PAWN, Square(5, 5))
        )

    def test_parses_resign_command(self):
        """resignを公開投了型へ変換し、CLIの公開APIを明示する。"""
        command = cli.parse_command("resign")

        self.assertEqual(
            cli.__all__,
            (
                "GameMode",
                "choose_game_mode",
                "choose_move_selection_policy",
                "choose_clock_settings",
                "MoveCommand",
                "DropCommand",
                "ResignCommand",
                "SaveCommand",
                "LoadCommand",
                "HelpCommand",
                "Command",
                "parse_command",
                "run_game",
            ),
        )
        self.assertIsInstance(command, cli.ResignCommand)

    def test_parses_save_and_load_commands(self):
        """save/loadの一語パスを、ファイル操作前の指示へ変換する。"""
        try:
            save = cli.parse_command("save records/game.json")
            load = cli.parse_command("load /tmp/game.json")
        except ValueError as error:
            self.fail(f"save/load入力が未実装です: {error}")

        self.assertIsInstance(save, cli.SaveCommand)
        self.assertEqual(save.path, "records/game.json")
        self.assertIsInstance(load, cli.LoadCommand)
        self.assertEqual(load.path, "/tmp/game.json")

    def test_rejects_save_and_load_without_one_path(self):
        """パスなし・空白を含むパスは入力形式エラーとして拒否する。"""
        for command in ("save", "load", "save a b", "load a b"):
            with self.subTest(command=command):
                with self.assertRaisesRegex(ValueError, "入力形式が正しくありません。"):
                    cli.parse_command(command)

    def test_rejects_invalid_command_format(self):
        """未知の操作語・記号・引数・座標を入力形式エラーとして拒否する。"""
        invalid_commands = (
            "",
            "ｍｏｖｅ 7 7 7 6",
            "move 7 7 7 6 ＋",
            "move 7 7 7",
            "move 7 7 7 6 extra",
            "resign now",
            "ｒｅｓｉｇｎ",
            "drop 王 5 5",
            "drop 歩 10 5",
        )

        for command in invalid_commands:
            with self.subTest(command=command):
                with self.assertRaisesRegex(ValueError, "入力形式が正しくありません。"):
                    cli.parse_command(command)


class GameModeMenuTests(unittest.TestCase):
    def test_choose_game_mode_maps_each_number_to_mode(self):
        """メニューの1・2・3を三つの対局形式へ対応付ける。"""
        expected = (
            ("1", "HUMAN_VS_HUMAN"),
            ("2", "HUMAN_VS_COMPUTER"),
            ("3", "COMPUTER_VS_COMPUTER"),
        )

        for value, mode_name in expected:
            with self.subTest(value=value):
                self.assertEqual(
                    cli.choose_game_mode(
                        input_fn=ScriptedInput([value]), output_fn=lambda _: None
                    ),
                    getattr(cli.GameMode, mode_name),
                )

    def test_choose_game_mode_reprompts_after_invalid_choice(self):
        """無効な番号の後に、人間対コンピュータを選び直せる。"""
        outputs = []

        mode = cli.choose_game_mode(
            input_fn=ScriptedInput(["4", "2"]), output_fn=outputs.append
        )

        self.assertEqual(mode, cli.GameMode.HUMAN_VS_COMPUTER)
        self.assertIn("エラー：対局形式を1〜3で選んでください。", outputs)


class MoveSelectionPolicyMenuTests(unittest.TestCase):
    def _choose_policy(self, **kwargs):
        """未実装のメニューを属性エラーでなく振る舞い失敗にする。"""
        choose = getattr(cli, "choose_move_selection_policy", None)
        self.assertIsNotNone(
            choose, "choose_move_selection_policy がまだ実装されていません"
        )
        return choose(**kwargs)

    def test_choose_move_selection_policy_maps_choices(self):
        """番号1〜8の既存選択を分類ごとの方式と価値合計V1へ対応付ける。

        表示値と内部方針を取り違える誤りや、利用者向けの合意済み名称を欠かす
        誤りを検出する。
        """
        cases = (
            ("1", MoveSelectionPolicy.RANDOM),
            ("2", MoveSelectionPolicy.MATERIAL),
            ("3", MoveSelectionPolicy.TWO_PLY_MATERIAL),
            ("4", MoveSelectionPolicy.FOUR_PLY_FULL_WIDTH),
            ("5", MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA),
            ("6", MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE),
            ("7", MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1),
            ("8", MoveSelectionPolicy.MATERIAL_PIECE_THREAT_VALUE_V1),
            ("9", MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2),
            ("10", MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q4),
            ("11", MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1),
            ("12", MoveSelectionPolicy.ONE_PLY_ALPHA_BETA_LV1),
            ("13", MoveSelectionPolicy.TWO_PLY_ALPHA_BETA_LV1),
            ("14", MoveSelectionPolicy.THREE_PLY_ALPHA_BETA_LV1),
            ("15", MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED),
            ("16", MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_NMP),
            ("17", MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST),
            ("18", MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F),
        )
        for value, expected in cases:
            outputs = []
            with self.subTest(value=value):
                self.assertEqual(
                    self._choose_policy(
                        input_fn=ScriptedInput([value, "1"]), output_fn=outputs.append
                    ),
                    expected,
                )
                self.assertEqual(
                    outputs,
                    [
                        "一手選択方針を選んでください（1: ランダム、"
                        "2: 一手評価：駒得のみ（10M）、"
                        "3: 探索手数：二手先読み（駒得）、"
                        "4: 探索手数：全幅読み（最大4手）、"
                        "5: 探索手数：αβ枝刈り（最大4手）、"
                        "6: 一手評価：駒得＋狙われ駒の枚数（10M+U枚数）、"
                        "7: 一手評価：駒得＋U枚数＋支えあり駒への低価値駒の利き（10M+U枚数+V）、"
                        "8: 一手評価：駒得＋狙われ駒の価値合計＋支えあり駒への低価値駒の利き（10M+U価値合計+V）、"
                        "9: 探索手数：αβ四手＋静止探索最大2手（q2）、"
                        "10: 探索手数：αβ四手＋静止探索最大4手（q4）、"
                        "11: 探索手数：αβ最大4手＋Lv1手作り評価、"
                        "12: 探索手数：αβ最大1手＋Lv1手作り評価（強さ調整）、"
                        "13: 探索手数：αβ最大2手＋Lv1手作り評価（強さ調整）、"
                        "14: 探索手数：αβ最大3手＋Lv1手作り評価（強さ調整）、"
                        "15: 探索手数：αβ最大4手＋Lv1手作り評価＋並び替え、"
                        "16: 探索手数：αβ最大4手＋Lv1手作り評価＋並び替え＋ヌルムーブ剪定、"
                        "17: 探索手数：αβ最大4手＋Lv1手作り評価＋並び替え＋高速化、"
                        "18: 探索手数：αβ最大4手＋Lv1手作り評価＋並び替え＋高速化＋A2＋F（候補）、"
                        "空入力: ランダム）:"
                    ],
                )

    def test_choose_move_selection_policy_prompts_for_side(self):
        """先後別の選択メニューは対象側とU枚数・U価値合計の違いを案内する。

        CVCの同じ選択表を先後別に使うとき、無標識の質問や別の側の選択と
        誤認される表示を検出する。
        """
        choose = getattr(cli, "choose_move_selection_policy", None)
        self.assertIsNotNone(choose)
        self.assertIn("side", inspect.signature(choose).parameters)

        cases = (
            (
                "6",
                MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE,
                "6: 一手評価：駒得＋狙われ駒の枚数（10M+U枚数）",
            ),
            (
                "7",
                MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1,
                "7: 一手評価：駒得＋U枚数＋支えあり駒への低価値駒の利き（10M+U枚数+V）",
            ),
            (
                "8",
                MoveSelectionPolicy.MATERIAL_PIECE_THREAT_VALUE_V1,
                "8: 一手評価：駒得＋狙われ駒の価値合計＋支えあり駒への低価値駒の利き（10M+U価値合計+V）",
            ),
        )
        for side, side_name in ((Side.SENTE, "先手"), (Side.GOTE, "後手")):
            for value, expected, label in cases:
                outputs = []
                with self.subTest(side=side, value=value):
                    policy = self._choose_policy(
                        input_fn=ScriptedInput([value, "1"]),
                        output_fn=outputs.append,
                        side=side,
                    )

                    self.assertEqual(policy, expected)
                    self.assertIn(side_name, outputs[0])
                    self.assertIn(label, outputs[0])

    def test_empty_input_defaults_each_side_to_random(self):
        """先手・後手それぞれの空入力は独立してRANDOMになる。

        一方の選択値がもう一方へ流用されたり、新方式が暗黙の既定になる誤りを検出する。
        """
        choose = getattr(cli, "choose_move_selection_policy", None)
        self.assertIsNotNone(choose)
        self.assertIn("side", inspect.signature(choose).parameters)

        for side in (Side.SENTE, Side.GOTE):
            with self.subTest(side=side):
                self.assertEqual(
                    self._choose_policy(
                        input_fn=ScriptedInput([""]),
                        output_fn=lambda _: None,
                        side=side,
                    ),
                    MoveSelectionPolicy.RANDOM,
                )

    def test_choose_move_selection_policy_defaults_to_random_on_empty_input(self):
        """空入力は従来の一様ランダム方針を選ぶ。

        対局前の選択を省略しただけで駒得方針へ変わる誤りを検出する。
        """
        policy = self._choose_policy(
            input_fn=ScriptedInput([""]), output_fn=lambda _: None
        )

        self.assertEqual(policy, MoveSelectionPolicy.RANDOM)

    def test_choose_move_selection_policy_reprompts_after_invalid_choice(self):
        """無効入力の後に方針を表示し直して有効選択を受け付ける。

        未知の番号を誤って方針へ割り当てたり、不正値を既定値扱いする誤りを検出する。
        """
        outputs = []
        policy = self._choose_policy(
            input_fn=ScriptedInput(["19", "2"]), output_fn=outputs.append
        )

        self.assertEqual(policy, MoveSelectionPolicy.MATERIAL)
        self.assertEqual(
            sum("一手選択方針を選んでください" in line for line in outputs), 2
        )
        self.assertIn("エラー：表示された番号のいずれかで選んでください。", outputs)

    def test_v0_stays_outside_normal_cli_choices(self):
        """V0を通常CLIへ公開せず、選択肢外の番号を拒否する。

        比較専用の対照方式をV1の候補番号へ誤配線する変更を検出する。
        """
        outputs = []
        policy = self._choose_policy(
            input_fn=ScriptedInput(["19", "1"]), output_fn=outputs.append
        )
        self.assertIs(policy, MoveSelectionPolicy.RANDOM)
        self.assertIn("エラー：表示された番号のいずれかで選んでください。", outputs)
        self.assertNotIn("10M+U+0V", "".join(outputs))


class ScriptedInput:
    """テスト用に入力列を返し、列が尽きたらEOFを発生させる。"""

    def __init__(self, values):
        self._values = iter(values)
        self.calls = 0

    def __call__(self):
        self.calls += 1
        try:
            return next(self._values)
        except StopIteration as error:
            raise EOFError from error


def _play_cvc_to_ply(seed, policies, completed_plies):
    """指定plyまでCVCを進め、次の探索開始時にEOFで記録を返す。"""
    events = []
    search_calls = 0
    original_search = game_search.search_move_detailed

    def search(position, policy, rng, control):
        nonlocal search_calls
        search_calls += 1
        if search_calls > completed_plies:
            raise EOFError
        if policy is MoveSelectionPolicy.RANDOM:
            return original_search(position, policy, rng, control)
        return SearchResult(SearchCompletion.COMPLETE, legal_moves(position)[0])

    with patch.object(game_search, "search_move_detailed", side_effect=search):
        record = cli.run_game(
            mode=cli.GameMode.COMPUTER_VS_COMPUTER,
            move_selection_policies=policies,
            clock_settings=_TEST_CLOCK_SETTINGS,
            time_config=_TEST_TIME_CONFIG,
            now_ns=lambda: 0,
            rng=random.Random(seed),
            event_sink=events.append,
            opening_random_plies=8,
            output_fn=lambda _: None,
        )
    return record, events


class GameplayTests(unittest.TestCase):
    def test_cli_uses_game_search_adapter(self):
        """CLIの対局手選択入口は制御付き探索アダプターを参照する。

        旧無制御入口へ戻す接続漏れを検出する。
        """
        self.assertIs(cli.game_search, game_search)
        self.assertFalse(hasattr(cli, "choose_move"))

    def test_run_game_defaults_to_random_policy(self):
        """方針省略時の制御付き自動手にRANDOMを渡す。

        CLI経由で方針を指定しない呼び出しが、駒得評価へ暗黙に変わる誤りを検出する。
        """
        selected_move = BoardMove(Square(3, 3), Square(3, 4), False)
        rng = random.Random(20261005)
        with patch.object(
            game_search,
            "search_move_detailed",
            return_value=SearchResult(SearchCompletion.COMPLETE, selected_move),
        ) as search_move:
            cli.run_game(
                input_fn=ScriptedInput(["move 7 7 7 6", "resign"]),
                output_fn=lambda _: None,
                rng=rng,
                clock_settings=_TEST_CLOCK_SETTINGS,
                time_config=_TEST_TIME_CONFIG,
                now_ns=lambda: 0,
            )

        search_move.assert_called_once()
        self.assertIs(search_move.call_args.args[1], MoveSelectionPolicy.RANDOM)
        self.assertIs(search_move.call_args.args[2], rng)

    def test_run_game_passes_selected_policy_to_computer_turn(self):
        """明示された選択方針を局中の自動手へ一度渡す。

        対局前に選んだ方針をrun_gameが保持せず、既定のランダムへ戻す誤りを検出する。
        """
        for policy in (
            MoveSelectionPolicy.RANDOM,
            MoveSelectionPolicy.MATERIAL,
            MoveSelectionPolicy.TWO_PLY_MATERIAL,
            MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE,
            MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1,
        ):
            with self.subTest(policy=policy):
                selected_move = BoardMove(Square(3, 3), Square(3, 4), False)
                with patch.object(
                    game_search,
                    "search_move_detailed",
                    return_value=SearchResult(SearchCompletion.COMPLETE, selected_move),
                ) as search_move:
                    cli.run_game(
                        input_fn=ScriptedInput(["move 7 7 7 6", "resign"]),
                        output_fn=lambda _: None,
                        rng=random.Random(20261005),
                        move_selection_policy=policy,
                        clock_settings=_TEST_CLOCK_SETTINGS,
                        time_config=_TEST_TIME_CONFIG,
                        now_ns=lambda: 0,
                    )

                search_move.assert_called_once()
                self.assertIs(search_move.call_args.args[1], policy)

    def test_run_game_routes_distinct_policies_by_side(self):
        """CVCは先後の選択方針を手番どおり探索へ渡す。

        一方の方針を両側に適用する誤りと、先後を逆に割り当てる誤りを検出する。
        """
        self.assertIn(
            "move_selection_policies", inspect.signature(cli.run_game).parameters
        )
        cases = (
            (
                {
                    Side.SENTE: MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE,
                    Side.GOTE: MoveSelectionPolicy.MATERIAL,
                },
                [
                    (Side.SENTE, MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE),
                    (Side.GOTE, MoveSelectionPolicy.MATERIAL),
                ],
            ),
            (
                {
                    Side.SENTE: MoveSelectionPolicy.MATERIAL,
                    Side.GOTE: MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE,
                },
                [
                    (Side.SENTE, MoveSelectionPolicy.MATERIAL),
                    (Side.GOTE, MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE),
                ],
            ),
            (
                {
                    Side.SENTE: MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1,
                    Side.GOTE: MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE,
                },
                [
                    (Side.SENTE, MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1),
                    (Side.GOTE, MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE),
                ],
            ),
            (
                {
                    Side.SENTE: MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE,
                    Side.GOTE: MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1,
                },
                [
                    (Side.SENTE, MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE),
                    (Side.GOTE, MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1),
                ],
            ),
        )
        selected_moves = (
            BoardMove(Square(7, 7), Square(7, 6), False),
            BoardMove(Square(3, 3), Square(3, 4), False),
        )

        for policies, expected in cases:
            with self.subTest(policies=policies):
                calls = []

                def search_with_policy(
                    search_position,
                    policy,
                    rng,
                    control,
                    calls=calls,
                    selected_moves=selected_moves,
                ):
                    if len(calls) == 2:
                        raise KeyboardInterrupt
                    calls.append((search_position.side_to_move, policy))
                    return SearchResult(
                        SearchCompletion.COMPLETE, selected_moves[len(calls) - 1]
                    )

                with patch.object(
                    game_search, "search_move_detailed", side_effect=search_with_policy
                ) as search_move:
                    record = cli.run_game(
                        mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                        move_selection_policies=policies,
                        output_fn=lambda _: None,
                        clock_settings=_TEST_CLOCK_SETTINGS,
                        time_config=_TEST_TIME_CONFIG,
                        now_ns=lambda: 0,
                    )

                self.assertEqual(calls, expected)
                self.assertEqual(search_move.call_count, 3)
                self.assertEqual(len(record.moves), 2)

    def test_run_game_rejects_incomplete_or_wrong_side_policy_mapping(self):
        """方針マップの不足・人間側指定は対局開始前に拒否する。

        欠落側を既定方針で隠す誤りや、無効な割当の後に設定読込・盤面表示を始める
        誤りを検出する。
        """
        self.assertIn(
            "move_selection_policies", inspect.signature(cli.run_game).parameters
        )
        cases = (
            (
                cli.GameMode.COMPUTER_VS_COMPUTER,
                {Side.SENTE: MoveSelectionPolicy.MATERIAL},
            ),
            (
                cli.GameMode.HUMAN_VS_COMPUTER,
                {Side.SENTE: MoveSelectionPolicy.MATERIAL},
            ),
            (
                cli.GameMode.HUMAN_VS_HUMAN,
                {Side.SENTE: MoveSelectionPolicy.MATERIAL},
            ),
        )

        for mode, policies in cases:
            with self.subTest(mode=mode, policies=policies):
                outputs = []
                with (
                    patch.object(
                        cli,
                        "load_time_management_config",
                        side_effect=AssertionError("不正割当より先に設定を読んだ"),
                    ) as load_config,
                    patch.object(game_search, "search_move_detailed") as search_move,
                ):
                    with self.assertRaises(ValueError):
                        cli.run_game(
                            mode=mode,
                            move_selection_policies=policies,
                            output_fn=outputs.append,
                        )

                load_config.assert_not_called()
                search_move.assert_not_called()
                self.assertEqual(outputs, [])

    def test_new_modes_remain_fixed_for_game(self):
        """新二方式を一局中の複数コンピュータ手へ同じ値で渡す。

        対局の途中で設定を読み直したり、既定のRANDOMへ戻したりする誤りを検出する。
        """
        for policy in (
            MoveSelectionPolicy.FOUR_PLY_FULL_WIDTH,
            MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA,
        ):
            with self.subTest(policy=policy):
                position = parse_sfen("8k/9/9/9/9/9/9/9/K8 b - 1").position
                search_calls = []
                real_search_move = game_search.search_move_detailed

                def controlled_search(
                    search_position,
                    selected_policy,
                    rng,
                    control,
                    search_calls=search_calls,
                    real_search_move=real_search_move,
                ):
                    search_calls.append(
                        (search_position, selected_policy, rng, control)
                    )
                    if len(search_calls) == 3:
                        raise KeyboardInterrupt
                    return real_search_move(
                        search_position, selected_policy, rng, control
                    )

                with (
                    patch.object(cli, "create_initial_position", return_value=position),
                    patch.object(
                        game_search,
                        "search_move_detailed",
                        side_effect=controlled_search,
                    ) as search_move,
                ):
                    record = cli.run_game(
                        mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                        move_selection_policy=policy,
                        output_fn=lambda _: None,
                        clock_settings=_TEST_CLOCK_SETTINGS,
                        time_config=_TEST_TIME_CONFIG,
                        now_ns=lambda: 0,
                    )

                self.assertEqual(len(record.moves), 2)
                self.assertEqual(search_move.call_count, 3)
                self.assertEqual(
                    [call[1] for call in search_calls], [policy, policy, policy]
                )
                self.assertIsNot(search_calls[0][3], search_calls[1][3])

    def test_each_new_mode_restarts_at_depth_one_on_each_computer_turn(self):
        """二回の実対局探索がそれぞれ深さ1から4まで進む。

        4手探索を一度だけ実行したり、次手で前回深さや反復状態を再利用する誤りを検出する。
        """
        modes = (
            (MoveSelectionPolicy.FOUR_PLY_FULL_WIDTH, minimax),
            (MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA, alpha_beta),
        )
        for policy, search_mode in modes:
            with self.subTest(policy=policy):
                position = parse_sfen("8k/9/9/9/9/9/9/9/K8 b - 1").position
                search_calls = []
                real_search_move = game_search.search_move_detailed

                def controlled_search(
                    search_position,
                    selected_policy,
                    rng,
                    control,
                    search_calls=search_calls,
                    real_search_move=real_search_move,
                ):
                    search_calls.append(
                        (search_position, selected_policy, rng, control)
                    )
                    if len(search_calls) == 3:
                        raise KeyboardInterrupt
                    return real_search_move(
                        search_position, selected_policy, rng, control
                    )

                with (
                    patch.object(cli, "create_initial_position", return_value=position),
                    patch.object(
                        search_mode,
                        "search_controlled",
                        wraps=search_mode.search_controlled,
                    ) as depth_search,
                    patch.object(
                        game_search,
                        "search_move_detailed",
                        side_effect=controlled_search,
                    ) as search_move,
                ):
                    record = cli.run_game(
                        mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                        move_selection_policy=policy,
                        output_fn=lambda _: None,
                        clock_settings=_TEST_CLOCK_SETTINGS,
                        time_config=_TEST_TIME_CONFIG,
                        now_ns=lambda: 0,
                    )

                self.assertEqual(len(record.moves), 2)
                self.assertEqual(search_move.call_count, 3)
                self.assertEqual(
                    [call[1] for call in search_calls], [policy, policy, policy]
                )
                self.assertIsNot(search_calls[0][3], search_calls[1][3])
                self.assertEqual(
                    [call.args[1] for call in depth_search.call_args_list],
                    [1, 2, 3, 4, 1, 2, 3, 4],
                )

    def test_help_displays_commands_and_reprompts_same_turn(self):
        """help表示後は案内を再表示して同じ手番から入力を続ける。

        helpが手番・局面・棋譜を消費せず、案内文や5コマンドの説明を欠かしたり、
        次の合法手まで入力を進めない誤りを検出する。
        """
        inputs = ScriptedInput(["help", "move 7 7 7 6", "resign"])
        outputs = []

        record = cli.run_game(
            mode=cli.GameMode.HUMAN_VS_HUMAN, input_fn=inputs, output_fn=outputs.append
        )

        help_text = next(output for output in outputs if "move <出発筋>" in output)
        for expected in (
            "move <出発筋> <出発段> <到着筋> <到着段> [+]",
            "drop <歩|香|桂|銀|金|角|飛> <筋> <段>",
            "resign",
            "save <path>",
            "load <path>",
            "+",
            "全角数字",
            "空白を含まない一語",
            "保存成功後",
            "読込成功後",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, help_text)
        prompt = "指し手を入力してください（例: move 7 7 7 6）:"
        help_index = outputs.index(help_text)
        self.assertEqual(outputs[help_index + 1], prompt)
        self.assertEqual(inputs.calls, 3)
        self.assertEqual(
            record.moves, (RecordedMove(Square(7, 7), Square(7, 6), False),)
        )
        self.assertEqual(record.current_position.side_to_move, Side.GOTE)
        self.assertEqual(
            record.current_position.board.piece_at(Square(7, 6)),
            Piece(PieceType.PAWN, Side.SENTE),
        )

    def test_help_preserves_record_when_input_ends(self):
        """help後のEOFは開始局面と空の棋譜を保って終了する。

        ヘルプ表示を投了や勝敗として記録したり、EOF後に局面を変えたりする誤りを
        検出する。
        """
        inputs = ScriptedInput(["help"])
        outputs = []

        record = cli.run_game(
            mode=cli.GameMode.HUMAN_VS_HUMAN, input_fn=inputs, output_fn=outputs.append
        )

        self.assertEqual(inputs.calls, 2)
        self.assertEqual(record.moves, ())
        self.assertEqual(
            render_position(record.current_position),
            render_position(record.initial_position),
        )
        self.assertEqual(outputs[-1], "入力を終了しました。")
        self.assertFalse(any("投了しました。" in output for output in outputs))
        self.assertFalse(any("勝ちです。" in output for output in outputs))

    def _mated_sente_position(self):
        """先手玉が飛車王手を防げない局面を作る。"""
        board = Board()
        board.set_piece(Square(5, 9), Piece(PieceType.KING, Side.SENTE))
        board.set_piece(Square(5, 8), Piece(PieceType.ROOK, Side.GOTE))
        board.set_piece(Square(6, 7), Piece(PieceType.GOLD, Side.GOTE))
        for square in (Square(4, 8), Square(6, 8), Square(4, 9), Square(6, 9)):
            board.set_piece(square, Piece(PieceType.PAWN, Side.SENTE))
        board.set_piece(Square(9, 1), Piece(PieceType.KING, Side.GOTE))
        return Position(board, Side.SENTE)

    def _mate_after_sente_rook_move(self):
        """先手の５三飛から５二飛で後手を詰ます局面を作る。"""
        board = Board()
        board.set_piece(Square(5, 1), Piece(PieceType.KING, Side.GOTE))
        board.set_piece(Square(9, 9), Piece(PieceType.KING, Side.SENTE))
        board.set_piece(Square(5, 3), Piece(PieceType.ROOK, Side.SENTE))
        board.set_piece(Square(4, 3), Piece(PieceType.GOLD, Side.SENTE))
        for square in (Square(4, 1), Square(6, 1), Square(4, 2), Square(6, 2)):
            board.set_piece(square, Piece(PieceType.PAWN, Side.GOTE))
        return Position(board, Side.SENTE)

    def test_human_vs_human_reads_both_sides_and_records_both_moves(self):
        """人間対人間では、先手・後手の成功手を順に記録する。

        後手をコンピュータ扱いして入力を読まない誤りと、EOFを棋譜へ残す誤りを
        検出する。
        """
        inputs = ScriptedInput(["move 7 7 7 6", "move 3 3 3 4"])

        record = cli.run_game(
            mode=cli.GameMode.HUMAN_VS_HUMAN,
            input_fn=inputs,
            output_fn=lambda _: None,
        )

        self.assertEqual(inputs.calls, 3)
        self.assertEqual(
            record.moves,
            (
                RecordedMove(Square(7, 7), Square(7, 6), False),
                RecordedMove(Square(3, 3), Square(3, 4), False),
            ),
        )

    def test_computer_vs_computer_plays_alternately_until_ctrl_c(self):
        """コンピュータ対コンピュータは、交互に二手指してCtrl-Cで中断する。

        自動手でCtrl-Cを捕捉できない誤りと、入力を読んだり中断を棋譜へ残したり
        する誤りを検出する。
        """

        class InterruptingRandom(random.Random):
            def __init__(self):
                super().__init__(20260927)
                self.choice_calls = 0

            def choice(self, sequence):
                self.choice_calls += 1
                if self.choice_calls == 3:
                    raise KeyboardInterrupt
                return super().choice(sequence)

        inputs = ScriptedInput([])
        outputs = []

        record = cli.run_game(
            mode=cli.GameMode.COMPUTER_VS_COMPUTER,
            input_fn=inputs,
            output_fn=outputs.append,
            rng=InterruptingRandom(),
        )

        self.assertEqual(inputs.calls, 0)
        self.assertEqual(len(record.moves), 2)
        self.assertEqual(record.current_position.side_to_move, Side.SENTE)
        self.assertIn("入力を終了しました。", outputs)

    def test_human_vs_human_does_not_consume_rng(self):
        """人間対人間では注入した乱数生成器を消費しない。"""

        class FailingRandom(random.Random):
            def choice(self, sequence):
                raise AssertionError("人間対人間でchoiceを呼んではいけません")

        cli.run_game(
            mode=cli.GameMode.HUMAN_VS_HUMAN,
            input_fn=ScriptedInput(["move 7 7 7 6", "move 3 3 3 4"]),
            output_fn=lambda _: None,
            rng=FailingRandom(),
        )

    def test_computer_vs_computer_stops_without_winner_when_no_legal_move(self):
        """自動手番の完了手なしは入力せず手番側の投了として終わる。"""
        inputs = ScriptedInput([])
        outputs = []
        with patch.object(
            game_search,
            "search_move_detailed",
            return_value=SearchResult(SearchCompletion.COMPLETE, None),
        ):
            record = cli.run_game(
                mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                input_fn=inputs,
                output_fn=outputs.append,
                clock_settings=_TEST_CLOCK_SETTINGS,
                time_config=_TEST_TIME_CONFIG,
                now_ns=lambda: 0,
            )

        self.assertEqual(inputs.calls, 0)
        self.assertEqual(record.moves, ())
        self.assertIn("先手が投了しました。後手の勝ちです。", outputs)

    def test_human_sente_move_is_followed_by_one_computer_gote_move(self):
        """先手の成功手の後に、後手のコンピュータが一手だけ指す。

        後手入力を要求するまま残る誤りと、同じ側が続けて指す誤りを検出する。
        """
        inputs = ScriptedInput(["move 7 7 7 6"])
        outputs = []

        record = cli.run_game(input_fn=inputs, output_fn=outputs.append)

        self.assertEqual(inputs.calls, 2)
        self.assertEqual(len(record.moves), 2)
        self.assertEqual(
            record.moves[0], RecordedMove(Square(7, 7), Square(7, 6), False)
        )
        self.assertEqual(record.current_position.side_to_move, Side.SENTE)
        self.assertTrue(any(line.startswith("後手の指し手: ") for line in outputs))

    def test_fixed_rng_reproduces_computer_move(self):
        """同じ乱数種の対局は、コンピュータ手と表示を再現する。

        乱数生成器を手ごとに作り直す誤りと、テストから注入できない設計を検出する。
        """
        outputs_a = []
        outputs_b = []
        record_a = cli.run_game(
            input_fn=ScriptedInput(["move 7 7 7 6"]),
            output_fn=outputs_a.append,
            rng=random.Random(20260926),
            now_ns=lambda: 0,
        )
        record_b = cli.run_game(
            input_fn=ScriptedInput(["move 7 7 7 6"]),
            output_fn=outputs_b.append,
            rng=random.Random(20260926),
            now_ns=lambda: 0,
        )

        self.assertEqual(record_a.moves, record_b.moves)
        self.assertEqual(outputs_a, outputs_b)

    def test_opening_policy_switches_after_eight_plies(self):
        """CVCの最初の8 plyは両側RANDOM、その後は先後の選択方式へ戻る。

        8手境界のずれ、片側だけのランダム序盤、実着手とイベント手数の不一致を検出する。
        """
        # why: 共通序盤の途中にq方式が混ざると比較条件と棋譜再現性が崩れるため。
        self.assertIn(
            "opening_random_plies", inspect.signature(cli.run_game).parameters
        )
        q2 = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2
        baseline = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA

        record, events = _play_cvc_to_ply(
            2026110801, {Side.SENTE: q2, Side.GOTE: baseline}, 10
        )

        turn_starts = [event for event in events if event["event"] == "turn_start"]
        turn_results = [event for event in events if event["event"] == "turn_result"]
        self.assertEqual([event["ply"] for event in turn_starts[:10]], list(range(10)))
        self.assertEqual(
            [event["policy"] for event in turn_starts[:10]],
            [MoveSelectionPolicy.RANDOM.name] * 8 + [q2.name, baseline.name],
        )
        self.assertEqual([event["ply"] for event in turn_results], list(range(10)))
        self.assertTrue(all(event["applied"] for event in turn_results))
        self.assertEqual(len(record.moves), 10)

    def test_seeded_opening_is_same_across_swapped_policies(self):
        """同seedの8手は方式の先後を入れ替えても一致し、別seedでは変わる。

        seedが乱数列へ届かない、先後交換で乱数列を変える、seedを固定してしまう誤りを検出する。
        """
        # why: 方式間で同じ開幕を共有しつつ、10組が同一棋譜に偏るのを避けるため。
        self.assertIn(
            "opening_random_plies", inspect.signature(cli.run_game).parameters
        )
        q2 = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2
        baseline = MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA
        first_policies = {Side.SENTE: q2, Side.GOTE: baseline}
        swapped_policies = {Side.SENTE: baseline, Side.GOTE: q2}

        first, first_events = _play_cvc_to_ply(2026110801, first_policies, 8)
        swapped, swapped_events = _play_cvc_to_ply(2026110801, swapped_policies, 8)
        other_seed, other_events = _play_cvc_to_ply(2026110802, first_policies, 8)

        def opening_events(events):
            return [
                event
                for event in events
                if event["event"] == "turn_result" and event["ply"] < 8
            ]

        first_opening = opening_events(first_events)
        swapped_opening = opening_events(swapped_events)
        other_opening = opening_events(other_events)
        self.assertEqual(len(first.moves), 8)
        self.assertEqual(first.moves, swapped.moves)
        self.assertEqual(
            [event["candidate_move"] for event in first_opening],
            [event["candidate_move"] for event in swapped_opening],
        )
        self.assertEqual(
            next(
                event["sfen_before"]
                for event in first_events
                if event["event"] == "turn_start" and event["ply"] == 8
            ),
            next(
                event["sfen_before"]
                for event in swapped_events
                if event["event"] == "turn_start" and event["ply"] == 8
            ),
        )
        self.assertNotEqual(
            [event["candidate_move"] for event in first_opening],
            [event["candidate_move"] for event in other_opening],
        )

    def test_rejects_invalid_opening_random_plies(self):
        """共通序盤長はCVC用の非負整数に限る。

        人間対局への序盤方針注入、負数・実数・真偽値を手数として受け入れる誤りを検出する。
        """
        # why: 呼び出し元の誤設定で意図しない人間対局や比較手数が始まるのを防ぐため。
        self.assertIn(
            "opening_random_plies", inspect.signature(cli.run_game).parameters
        )
        cases = (
            (cli.GameMode.HUMAN_VS_COMPUTER, 1),
            (cli.GameMode.COMPUTER_VS_COMPUTER, -1),
            (cli.GameMode.COMPUTER_VS_COMPUTER, 1.5),
            (cli.GameMode.COMPUTER_VS_COMPUTER, True),
        )
        for mode, opening_random_plies in cases:
            with self.subTest(mode=mode, opening_random_plies=opening_random_plies):
                with self.assertRaises(ValueError):
                    cli.run_game(
                        mode=mode,
                        opening_random_plies=opening_random_plies,
                        clock_settings=_TEST_CLOCK_SETTINGS,
                        time_config=_TEST_TIME_CONFIG,
                        output_fn=lambda _: None,
                    )

    def test_explicit_human_vs_computer_matches_default_mode(self):
        """明示した人間対コンピュータは既定値と棋譜・表示が同じになる。"""
        default_outputs = []
        explicit_outputs = []
        default_record = cli.run_game(
            input_fn=ScriptedInput(["move 7 7 7 6"]),
            output_fn=default_outputs.append,
            rng=random.Random(20260927),
            now_ns=lambda: 0,
        )
        explicit_record = cli.run_game(
            mode=cli.GameMode.HUMAN_VS_COMPUTER,
            input_fn=ScriptedInput(["move 7 7 7 6"]),
            output_fn=explicit_outputs.append,
            rng=random.Random(20260927),
            now_ns=lambda: 0,
        )

        self.assertEqual(explicit_record.moves, default_record.moves)
        self.assertEqual(explicit_outputs, default_outputs)

    def test_one_rng_is_reused_for_multiple_computer_moves(self):
        """一局の複数の自動手で同じ乱数生成器を使い続ける。

        自動手ごとに乱数生成器を作り直して同じ初期状態へ戻す誤りを検出する。
        """

        class CountingRandom(random.Random):
            def __init__(self):
                super().__init__(20260926)
                self.choice_calls = 0

            def choice(self, sequence):
                self.choice_calls += 1
                return super().choice(sequence)

        rng = CountingRandom()
        inputs = ScriptedInput(["move 7 7 7 6", "move 2 7 2 6"])
        outputs = []

        record = cli.run_game(input_fn=inputs, output_fn=outputs.append, rng=rng)

        self.assertEqual(rng.choice_calls, 2)
        self.assertEqual(len(record.moves), 4)

    def test_displays_human_board_then_computer_move_then_computer_board(self):
        """人間手後の盤面、自動手、自動手後の盤面を順番に表示する。

        自動手を盤面更新後に表示する誤りと、次の入力案内を先に出す誤りを検出する。
        """
        outputs = []
        cli.run_game(
            input_fn=ScriptedInput(["move 7 7 7 6"]),
            output_fn=outputs.append,
            rng=random.Random(20260926),
        )

        gote_boards = [
            i for i, line in enumerate(outputs) if line.startswith("手番：後手")
        ]
        computer_moves = [
            i for i, line in enumerate(outputs) if line.startswith("後手の指し手: ")
        ]
        sente_boards = [
            i for i, line in enumerate(outputs) if line.startswith("手番：先手")
        ]
        prompts = [
            i
            for i, line in enumerate(outputs)
            if line.startswith("指し手を入力してください")
        ]

        self.assertEqual(len(gote_boards), 1)
        self.assertEqual(len(computer_moves), 1)
        self.assertGreater(computer_moves[0], gote_boards[0])
        self.assertGreater(sente_boards[-1], computer_moves[0])
        self.assertGreater(prompts[-1], sente_boards[-1])

    def test_stops_without_winner_when_computer_has_no_legal_move(self):
        """完了手なしは時間内の投了として記録し、成功済み人間手を保つ。

        旧CLIの勝者なし終了やコンピュータ手を仮の履歴へ足す誤りを検出する。
        """
        inputs = ScriptedInput(["move 7 7 7 6"])
        outputs = []

        with patch.object(
            game_search,
            "search_move_detailed",
            return_value=SearchResult(SearchCompletion.COMPLETE, None),
        ):
            record = cli.run_game(
                input_fn=inputs,
                output_fn=outputs.append,
                rng=random.Random(20260926),
                clock_settings=_TEST_CLOCK_SETTINGS,
                time_config=_TEST_TIME_CONFIG,
                now_ns=lambda: 0,
            )

        self.assertEqual(inputs.calls, 1)
        self.assertEqual(len(record.moves), 1)
        self.assertIn("後手が投了しました。先手の勝ちです。", outputs)

    def test_records_computer_drop_move(self):
        """コンピュータの駒打ちを表示し、GameRecordへ記録する。

        盤上移動だけを自動手の適用対象にし、駒打ちを落とす誤りを検出する。
        """
        board = Board()
        board.set_piece(Square(5, 9), Piece(PieceType.KING, Side.SENTE))
        board.set_piece(Square(5, 1), Piece(PieceType.KING, Side.GOTE))
        board.set_piece(Square(7, 7), Piece(PieceType.PAWN, Side.SENTE))
        position = Position(board, Side.SENTE)
        position.gote_hand.add(BasicPieceType.PAWN)
        inputs = ScriptedInput(["move 7 7 7 6"])
        outputs = []

        with (
            patch.object(
                cli, "create_initial_position", return_value=position, create=True
            ),
            patch.object(
                game_search,
                "search_move_detailed",
                return_value=SearchResult(
                    SearchCompletion.COMPLETE,
                    DropMove(BasicPieceType.PAWN, Square(5, 5)),
                ),
            ),
        ):
            record = cli.run_game(
                input_fn=inputs,
                output_fn=outputs.append,
                rng=random.Random(20260926),
                clock_settings=_TEST_CLOCK_SETTINGS,
                time_config=_TEST_TIME_CONFIG,
                now_ns=lambda: 0,
            )

        self.assertEqual(
            record.moves[1], RecordedDrop(BasicPieceType.PAWN, Square(5, 5))
        )
        self.assertIn("後手の指し手: drop 歩 5 5", outputs)
        self.assertEqual(
            record.current_position.board.piece_at(Square(5, 5)),
            Piece(PieceType.PAWN, Side.GOTE),
        )

    def test_reprompts_after_format_and_legality_errors(self):
        """形式エラーと合法性エラーの後も、同じ手番で合法手を受け付ける。"""
        outputs = []
        inputs = ScriptedInput(
            ["move 7", "move 7 7 7 8", "move 7 7 7 6", "move 3 3 3 4"]
        )

        cli.run_game(input_fn=inputs, output_fn=outputs.append)

        self.assertIn("エラー：入力形式が正しくありません。", outputs)
        self.assertIn("エラー：到着マスは出発駒の移動先候補に含まれません", outputs)
        self.assertEqual(sum("手番：後手" in output for output in outputs), 1)
        self.assertEqual(sum("手番：先手" in output for output in outputs), 2)

    def test_save_keeps_position_and_reprompts_same_human_turn(self):
        """save成功後は記録を変えず、同じ人間手番で入力を受け直す。"""
        with TemporaryDirectory() as directory:
            path = f"{directory}/record.json"
            inputs = ScriptedInput(
                [
                    f"save {path}",
                    "move 7 7 7 6",
                ]
            )
            outputs = []

            try:
                record = cli.run_game(
                    mode=cli.GameMode.HUMAN_VS_HUMAN,
                    input_fn=inputs,
                    output_fn=outputs.append,
                )
            except AttributeError as error:
                self.fail(f"save/load進行が未実装です: {error}")

            saved = GameRecord.load(path)

        self.assertEqual(saved.moves, ())
        self.assertEqual(
            record.moves, (RecordedMove(Square(7, 7), Square(7, 6), False),)
        )
        self.assertIn("棋譜を保存しました。", outputs)
        self.assertEqual(record.current_position.side_to_move, Side.GOTE)

    def test_load_replaces_record_displays_position_and_reprompts_loaded_turn(self):
        """load成功後は記録を置換して局面を表示し、読込後の手番で進める。"""
        loaded_record = GameRecord(create_initial_position())
        loaded_record.apply_move(Square(2, 7), Square(2, 6))

        with TemporaryDirectory() as directory:
            path = f"{directory}/record.json"
            loaded_record.save(path)
            inputs = ScriptedInput(
                [
                    "move 7 7 7 6",
                    f"load {path}",
                    "resign",
                ]
            )
            outputs = []

            try:
                record = cli.run_game(
                    mode=cli.GameMode.HUMAN_VS_HUMAN,
                    input_fn=inputs,
                    output_fn=outputs.append,
                )
            except AttributeError as error:
                self.fail(f"save/load進行が未実装です: {error}")

        self.assertEqual(
            record.moves, (RecordedMove(Square(2, 7), Square(2, 6), False),)
        )
        self.assertIsNone(record.current_position.board.piece_at(Square(7, 6)))
        self.assertEqual(record.current_position.side_to_move, Side.GOTE)
        self.assertIn("棋譜を読み込みました。", outputs)
        load_index = outputs.index("棋譜を読み込みました。")
        self.assertEqual(
            outputs[load_index + 1], render_position(loaded_record.current_position)
        )

    def test_load_to_computer_turn_plays_and_records_computer_move(self):
        """load後がコンピュータ手番なら自動手を表示して履歴へ追加する。"""
        loaded_record = GameRecord(create_initial_position())
        loaded_record.apply_move(Square(2, 7), Square(2, 6))

        with TemporaryDirectory() as directory:
            path = f"{directory}/record.json"
            loaded_record.save(path)
            inputs = ScriptedInput(
                [
                    f"load {path}",
                    "resign",
                ]
            )
            outputs = []

            record = cli.run_game(
                mode=cli.GameMode.HUMAN_VS_COMPUTER,
                input_fn=inputs,
                output_fn=outputs.append,
                rng=random.Random(20260927),
            )

        self.assertEqual(
            record.moves[0], RecordedMove(Square(2, 7), Square(2, 6), False)
        )
        self.assertEqual(len(record.moves), 2)
        self.assertTrue(any(line.startswith("後手の指し手: ") for line in outputs))

    def test_appends_human_move_after_loaded_record(self):
        """load後の成功手を、読込済み履歴の末尾へ追加する。"""
        loaded_record = GameRecord(create_initial_position())
        loaded_record.apply_move(Square(2, 7), Square(2, 6))

        with TemporaryDirectory() as directory:
            path = f"{directory}/record.json"
            loaded_record.save(path)
            inputs = ScriptedInput(
                [
                    f"load {path}",
                    "move 3 3 3 4",
                ]
            )

            record = cli.run_game(
                mode=cli.GameMode.HUMAN_VS_HUMAN,
                input_fn=inputs,
                output_fn=lambda _: None,
            )

        self.assertEqual(
            record.moves,
            (
                RecordedMove(Square(2, 7), Square(2, 6), False),
                RecordedMove(Square(3, 3), Square(3, 4), False),
            ),
        )

    def test_loading_record_rebuilds_repetition_history(self):
        """4回目通常千日手の読込後も、履歴を引き継いで指し継ぐ。

        読込時に追跡器を開始局面へ戻すと、次の再出現を5回目として終局できない。
        """
        loaded_record = self._ordinary_cycle_record(3)

        with TemporaryDirectory() as directory:
            path = f"{directory}/fourfold.json"
            loaded_record.save(path)
            inputs = ScriptedInput(
                [f"load {path}", *self._ordinary_human_cycle(), "resign"]
            )
            outputs = []

            with patch.object(
                cli, "create_initial_position", return_value=self._repetition_position()
            ):
                record = cli.run_game(
                    mode=cli.GameMode.HUMAN_VS_HUMAN,
                    input_fn=inputs,
                    output_fn=outputs.append,
                )

        self.assertEqual(len(record.moves), 16)
        self.assertEqual(inputs.calls, 5)
        self.assertIn(
            "同一局面が打開後に再出現したため、千日手が成立しました。対局を終了します。",
            outputs,
        )

    def test_loading_record_at_repetition_end_does_not_accept_move(self):
        """千日手成立位置の棋譜を読んだら次の指し手を受け付けない。

        保存時点ですでに終局した棋譜の後から、余分な成功手を記録する誤りを検出する。
        """
        loaded_record = self._ordinary_cycle_record(4)

        with TemporaryDirectory() as directory:
            path = f"{directory}/terminal.json"
            loaded_record.save(path)
            inputs = ScriptedInput([f"load {path}", "resign"])
            outputs = []

            with patch.object(
                cli, "create_initial_position", return_value=self._repetition_position()
            ):
                record = cli.run_game(
                    mode=cli.GameMode.HUMAN_VS_HUMAN,
                    input_fn=inputs,
                    output_fn=outputs.append,
                )

        self.assertEqual(len(record.moves), 16)
        self.assertEqual(inputs.calls, 1)
        self.assertIn(
            "同一局面が打開後に再出現したため、千日手が成立しました。対局を終了します。",
            outputs,
        )

    def test_loading_post_terminal_record_preserves_current_session(self):
        """終局後の続きがある棋譜は拒否し、読込前の棋譜と時計を保つ。

        過去のv1保存を黙って受理したり、候補読込の失敗で現在状態を失ったりする誤りを
        検出する。
        """
        post_terminal_record = self._ordinary_cycle_record(4)
        post_terminal_record.apply_move(Square(4, 9), Square(4, 8))
        initial_remaining_ns = _TEST_CLOCK_SETTINGS.initial_time_ms * 1_000_000
        expected_clock = CliClock(
            _TEST_CLOCK_SETTINGS,
            initial_remaining_ns,
            initial_remaining_ns - 125_000_000,
        )

        with TemporaryDirectory() as directory:
            invalid_path = f"{directory}/post-terminal.json"
            preserved_path = f"{directory}/preserved.json"
            post_terminal_record.save(invalid_path)
            inputs = ScriptedInput(
                [
                    "move 4 9 4 8",
                    f"load {invalid_path}",
                    f"save {preserved_path}",
                    "resign",
                ]
            )
            outputs = []
            clock_call = 0

            def now_ns():
                nonlocal clock_call
                turn_index, within_turn = divmod(clock_call, 2)
                clock_call += 1
                started_ns = (turn_index + 1) * 1_000_000_000
                return started_ns + (
                    (turn_index + 1) * 125_000_000 if within_turn else 0
                )

            with (
                patch.object(
                    cli,
                    "create_initial_position",
                    return_value=self._repetition_position(),
                ),
                patch.object(
                    game_search,
                    "search_move_detailed",
                    return_value=SearchResult(
                        SearchCompletion.COMPLETE,
                        BoardMove(Square(5, 1), Square(6, 1), False),
                    ),
                ),
            ):
                record = cli.run_game(
                    mode=cli.GameMode.HUMAN_VS_COMPUTER,
                    input_fn=inputs,
                    output_fn=outputs.append,
                    clock_settings=_TEST_CLOCK_SETTINGS,
                    time_config=_TEST_TIME_CONFIG,
                    now_ns=now_ns,
                )

            preserved_session = CliSession.load(preserved_path)

        self.assertEqual(
            record.moves,
            (
                RecordedMove(Square(4, 9), Square(4, 8), False),
                RecordedMove(Square(5, 1), Square(6, 1), False),
            ),
        )
        self.assertEqual(preserved_session.record.moves, record.moves)
        self.assertEqual(preserved_session.clock, expected_clock)
        self.assertTrue(any(line.startswith("エラー：") for line in outputs))

    def test_saved_payload_has_no_repetition_result_field(self):
        """棋譜v1保存は開始局面と指し手だけを保ち、千日手結果を追加しない。

        判定結果を履歴と二重保存して読込時の状態が食い違う形式変更を検出する。
        """
        payload = self._ordinary_cycle_record(3).to_payload()

        self.assertEqual(set(payload), {"format", "initial_position", "moves"})
        self.assertEqual(payload["format"], "kaname-shogi-game-record-v1")

    def _ordinary_cycle_record(self, cycle_count):
        """通常循環を指定回数再生した独立したGameRecordを作る。"""
        record = GameRecord(self._repetition_position())
        for _ in range(cycle_count):
            for move in self._ordinary_moves():
                record.apply_move(move.source, move.destination, promote=move.promote)
        return record

    def test_reprompts_without_replacing_record_after_load_error(self):
        """load失敗は元の記録を保ち、同じ人間手番で再入力する。"""
        with TemporaryDirectory() as directory:
            path = f"{directory}/missing/record.json"
            inputs = ScriptedInput(
                [
                    "move 7 7 7 6",
                    f"load {path}",
                    "move 3 3 3 4",
                ]
            )
            outputs = []

            try:
                record = cli.run_game(
                    mode=cli.GameMode.HUMAN_VS_HUMAN,
                    input_fn=inputs,
                    output_fn=outputs.append,
                )
            except AttributeError as error:
                self.fail(f"save/load進行が未実装です: {error}")

        self.assertEqual(
            record.moves,
            (
                RecordedMove(Square(7, 7), Square(7, 6), False),
                RecordedMove(Square(3, 3), Square(3, 4), False),
            ),
        )
        self.assertTrue(any(line.startswith("エラー：") for line in outputs))

    def test_reprompts_without_replacing_record_after_invalid_json(self):
        """不正JSONのload失敗も元の記録を保ち、同じ手番で再入力する。"""
        with TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"
            path.write_text("{", encoding="utf-8")
            inputs = ScriptedInput(
                [
                    "move 7 7 7 6",
                    f"load {path}",
                    "move 3 3 3 4",
                ]
            )
            outputs = []

            record = cli.run_game(
                mode=cli.GameMode.HUMAN_VS_HUMAN,
                input_fn=inputs,
                output_fn=outputs.append,
            )

        self.assertEqual(
            record.moves,
            (
                RecordedMove(Square(7, 7), Square(7, 6), False),
                RecordedMove(Square(3, 3), Square(3, 4), False),
            ),
        )
        self.assertTrue(any(line.startswith("エラー：") for line in outputs))

    def test_reprompts_after_save_file_error_without_changing_record(self):
        """save失敗は記録を保ち、同じ人間手番で再入力する。"""
        with TemporaryDirectory() as directory:
            path = f"{directory}/missing/record.json"
            inputs = ScriptedInput(
                [
                    "move 7 7 7 6",
                    f"save {path}",
                    "move 3 3 3 4",
                ]
            )
            outputs = []

            try:
                record = cli.run_game(
                    mode=cli.GameMode.HUMAN_VS_HUMAN,
                    input_fn=inputs,
                    output_fn=outputs.append,
                )
            except AttributeError as error:
                self.fail(f"save/load進行が未実装です: {error}")

        self.assertEqual(
            record.moves,
            (
                RecordedMove(Square(7, 7), Square(7, 6), False),
                RecordedMove(Square(3, 3), Square(3, 4), False),
            ),
        )
        self.assertTrue(any(line.startswith("エラー：") for line in outputs))

    def test_does_not_read_save_or_load_after_checkmate(self):
        """詰み後はsave/loadを含む入力を読まず、終局表示で停止する。"""
        inputs = ScriptedInput(["save ignored.json"])
        outputs = []

        with patch.object(
            cli,
            "create_initial_position",
            side_effect=self._mated_sente_position,
            create=True,
        ):
            cli.run_game(input_fn=inputs, output_fn=outputs.append)

        self.assertEqual(inputs.calls, 0)
        self.assertIn("詰みです。後手の勝ちです。", outputs)

    def test_applies_drop_command_to_position(self):
        """drop入力を既存の駒打ちへ渡し、持ち駒と盤面を更新する。"""
        board = Board()
        board.set_piece(Square(5, 9), Piece(PieceType.KING, Side.SENTE))
        board.set_piece(Square(5, 1), Piece(PieceType.KING, Side.GOTE))
        position = Position(board, Side.SENTE)
        position.sente_hand.add(BasicPieceType.PAWN)
        inputs = ScriptedInput(["drop 歩 5 5"])
        outputs = []

        with patch.object(
            cli, "create_initial_position", return_value=position, create=True
        ):
            record = cli.run_game(input_fn=inputs, output_fn=outputs.append)

        self.assertIsNotNone(record, "run_gameが対局記録を返していません")
        if record is None:
            return
        self.assertEqual(
            record.moves[0], RecordedDrop(BasicPieceType.PAWN, Square(5, 5))
        )
        self.assertEqual(len(record.moves), 2)
        self.assertEqual(
            record.current_position.board.piece_at(Square(5, 5)),
            Piece(PieceType.PAWN, Side.SENTE),
        )
        self.assertEqual(
            record.current_position.sente_hand.count(BasicPieceType.PAWN), 0
        )

    def test_returns_record_with_successful_moves_on_eof(self):
        """EOF時に成功手を含む対局記録を返す。

        CLI表示だけで履歴を失わず、終了時点の局面と順序どおりの記録を呼び出し側へ
        渡せることを検出する。
        """
        inputs = ScriptedInput(["move 7 7 7 6"])
        outputs = []

        record = cli.run_game(input_fn=inputs, output_fn=outputs.append)

        self.assertIsNotNone(record, "run_gameが対局記録を返していません")
        if record is None:
            return
        self.assertEqual(
            record.moves[0], RecordedMove(Square(7, 7), Square(7, 6), False)
        )
        self.assertEqual(len(record.moves), 2)
        self.assertEqual(record.current_position.side_to_move, Side.SENTE)

    def test_returns_empty_record_when_sente_resigns(self):
        """投了時に空の対局記録を返す。

        投了は指し手履歴へ含めず、開始局面から変化していない記録を呼び出し側へ
        渡すことを検出する。
        """
        inputs = ScriptedInput(["resign"])
        outputs = []

        record = cli.run_game(input_fn=inputs, output_fn=outputs.append)

        self.assertIsNotNone(record, "run_gameが対局記録を返していません")
        if record is None:
            return
        self.assertEqual(record.moves, ())
        initial = record.position_at(0)
        current = record.current_position
        self.assertEqual(current.side_to_move, Side.SENTE)
        for square in (Square(7, 7), Square(2, 8), Square(5, 9), Square(5, 1)):
            self.assertEqual(
                current.board.piece_at(square), initial.board.piece_at(square)
            )

    def test_stops_when_sente_resigns_without_changing_position(self):
        """先手が投了すると、局面を変えず後手の勝ちを表示して終了する。"""
        position = create_initial_position()
        position.sente_hand.add(BasicPieceType.PAWN)
        inputs = ScriptedInput(["resign"])
        outputs = []

        with patch.object(
            cli, "create_initial_position", return_value=position, create=True
        ):
            record = cli.run_game(input_fn=inputs, output_fn=outputs.append)

        self.assertIsNotNone(record, "run_gameが対局記録を返していません")
        if record is None:
            return
        self.assertEqual(inputs.calls, 1)
        self.assertEqual(record.current_position.side_to_move, Side.SENTE)
        self.assertEqual(
            record.current_position.board.piece_at(Square(7, 7)),
            Piece(PieceType.PAWN, Side.SENTE),
        )
        self.assertEqual(
            record.current_position.sente_hand.count(BasicPieceType.PAWN), 1
        )
        self.assertIn("先手が投了しました。後手の勝ちです。", outputs)
        self.assertNotIn("入力を終了しました。", outputs)

    def test_stops_when_sente_resigns_after_computer_move(self):
        """コンピュータ手の後に先手が投了すると、後手の勝ちを表示して終了する。

        コンピュータへ投了入力を要求せず、人間の投了だけを受け付けることを検出する。
        """
        position = create_initial_position()
        inputs = ScriptedInput(["move 7 7 7 6", "resign"])
        outputs = []

        with patch.object(
            cli, "create_initial_position", return_value=position, create=True
        ):
            record = cli.run_game(input_fn=inputs, output_fn=outputs.append)

        self.assertIsNotNone(record, "run_gameが対局記録を返していません")
        if record is None:
            return
        self.assertEqual(inputs.calls, 2)
        self.assertEqual(record.current_position.side_to_move, Side.SENTE)
        self.assertEqual(
            record.current_position.board.piece_at(Square(7, 6)),
            Piece(PieceType.PAWN, Side.SENTE),
        )
        self.assertEqual(len(record.moves), 2)
        self.assertIn("先手が投了しました。後手の勝ちです。", outputs)
        self.assertNotIn("入力を終了しました。", outputs)

    def test_stops_without_input_when_position_is_already_checkmate(self):
        """開始時点で詰みなら入力を読まず、勝者を表示して終了する。"""
        inputs = ScriptedInput([])
        outputs = []

        with patch.object(
            cli,
            "create_initial_position",
            side_effect=self._mated_sente_position,
            create=True,
        ):
            cli.run_game(input_fn=inputs, output_fn=outputs.append)

        self.assertEqual(inputs.calls, 0)
        self.assertIn("詰みです。後手の勝ちです。", outputs)

    def test_stops_after_a_move_gives_checkmate(self):
        """人間の手でコンピュータ側が詰んだ場合は探索の手なしを投了とする。

        コンピュータ手番へ旧事前詰み判定を残し、勝敗を探索結果より先に決める誤りを
        検出する。人間手番の詰み判定は別テストで維持を確認する。
        """
        position = self._mate_after_sente_rook_move()
        inputs = ScriptedInput(["move 5 3 5 2"])
        outputs = []

        with (
            patch.object(
                cli, "create_initial_position", return_value=position, create=True
            ),
            patch.object(
                game_search,
                "search_move_detailed",
                return_value=SearchResult(SearchCompletion.COMPLETE, None),
            ),
        ):
            cli.run_game(
                input_fn=inputs,
                output_fn=outputs.append,
                clock_settings=_TEST_CLOCK_SETTINGS,
                time_config=_TEST_TIME_CONFIG,
                now_ns=lambda: 0,
            )

        self.assertEqual(inputs.calls, 1)
        self.assertIn("後手が投了しました。先手の勝ちです。", outputs)

    def test_finishes_normally_on_eof(self):
        """EOFは勝敗にせず、終了メッセージを表示して正常終了する。"""
        inputs = ScriptedInput([])
        outputs = []

        cli.run_game(input_fn=inputs, output_fn=outputs.append)

        self.assertEqual(inputs.calls, 1)
        self.assertEqual(outputs[-1], "入力を終了しました。")
        self.assertFalse(any("投了しました。" in output for output in outputs))
        self.assertFalse(any("勝ちです。" in output for output in outputs))

    def test_finishes_normally_on_keyboard_interrupt(self):
        """Ctrl-Cは勝敗にせず、終了メッセージを表示して正常終了する。"""
        outputs = []

        def interrupt():
            raise KeyboardInterrupt

        record = cli.run_game(input_fn=interrupt, output_fn=outputs.append)

        self.assertEqual(record.moves, ())
        self.assertEqual(record.current_position.side_to_move, Side.SENTE)
        self.assertEqual(outputs[-1], "入力を終了しました。")
        self.assertFalse(any("投了しました。" in output for output in outputs))
        self.assertFalse(any("勝ちです。" in output for output in outputs))

    def test_returns_record_when_position_is_already_checkmate(self):
        """開始時点の詰みでも空の対局記録を返す。

        入力を読まずに終局する分岐でも、呼び出し側が局面を再現できる記録を
        受け取れることを検出する。
        """
        inputs = ScriptedInput([])
        outputs = []

        with patch.object(
            cli,
            "create_initial_position",
            side_effect=self._mated_sente_position,
            create=True,
        ):
            record = cli.run_game(input_fn=inputs, output_fn=outputs.append)

        self.assertEqual(inputs.calls, 0)
        self.assertEqual(record.moves, ())
        self.assertEqual(record.current_position.side_to_move, Side.SENTE)
        self.assertIn("詰みです。後手の勝ちです。", outputs)

    @staticmethod
    def _repetition_position():
        """通常循環と連続王手循環を試せる最小局面を作る。"""
        board = Board()
        board.set_piece(Square(9, 9), Piece(PieceType.KING, Side.SENTE))
        board.set_piece(Square(5, 1), Piece(PieceType.KING, Side.GOTE))
        board.set_piece(Square(4, 9), Piece(PieceType.ROOK, Side.SENTE))
        return Position(board, Side.SENTE)

    @staticmethod
    def _ordinary_human_cycle():
        """人間対人間で使う通常循環の入力を返す。"""
        return (
            "move 4 9 4 8",
            "move 5 1 6 1",
            "move 4 8 4 9",
            "move 6 1 5 1",
        )

    @staticmethod
    def _ordinary_moves():
        """自動対局で使う通常循環の合法手を返す。"""
        return (
            BoardMove(Square(4, 9), Square(4, 8), False),
            BoardMove(Square(5, 1), Square(6, 1), False),
            BoardMove(Square(4, 8), Square(4, 9), False),
            BoardMove(Square(6, 1), Square(5, 1), False),
        )

    def test_fourfold_ordinary_position_displays_continuation_and_accepts_move(self):
        """通常出現4回目は案内後も指し継ぎ、5回目で入力を止める。

        4回目で終了して次の入力を捨てる誤り、または5回目で終局せず投了入力まで
        読んでしまう誤りを検出する。
        """
        inputs = ScriptedInput(self._ordinary_human_cycle() * 4 + ("resign",))
        outputs = []

        with patch.object(
            cli,
            "create_initial_position",
            return_value=self._repetition_position(),
            create=True,
        ):
            record = cli.run_game(
                mode=cli.GameMode.HUMAN_VS_HUMAN,
                input_fn=inputs,
                output_fn=outputs.append,
            )

        self.assertEqual(len(record.moves), 16)
        self.assertEqual(inputs.calls, 16)
        self.assertIn("同一局面が4回現れました。対局を続けます。", outputs)
        self.assertIn(
            "同一局面が打開後に再出現したため、千日手が成立しました。対局を終了します。",
            outputs,
        )

    def test_perpetual_check_repetition_displays_checker_loss(self):
        """連続王手で4回目に至ると王手側を敗者として一局を終える。

        王手を受けた側を敗者にしたり、通常千日手として続行したりする誤りを検出する。
        """
        cycle = (
            "move 4 9 5 9",
            "move 5 1 4 1",
            "move 5 9 4 9",
            "move 4 1 5 1",
        )
        inputs = ScriptedInput(cycle * 3 + ("resign",))
        outputs = []

        with patch.object(
            cli,
            "create_initial_position",
            return_value=self._repetition_position(),
            create=True,
        ):
            record = cli.run_game(
                mode=cli.GameMode.HUMAN_VS_HUMAN,
                input_fn=inputs,
                output_fn=outputs.append,
            )

        self.assertEqual(len(record.moves), 12)
        self.assertEqual(inputs.calls, 12)
        self.assertIn("連続王手の千日手です。先手の負けです。後手の勝ちです。", outputs)
        self.assertNotIn("同一局面が4回現れました。対局を続けます。", outputs)

    def test_unresolved_double_perpetual_check_stops_without_winner(self):
        """双方連続王手の未裁定結果は勝者を作らず一局を停止する。

        CLIが未裁定結果を投了や通常千日手へ変換し、勝敗を表示する誤りを検出する。
        """
        inputs = ScriptedInput(["move 7 7 7 6", "move 3 3 3 4"])
        outputs = []
        outcome = RepetitionOutcome(
            RepetitionOutcomeKind.UNRESOLVED_DOUBLE_PERPETUAL_CHECK
        )

        with patch.object(
            RepetitionTracker, "add_position", return_value=outcome
        ) as add_position:
            record = cli.run_game(
                mode=cli.GameMode.HUMAN_VS_HUMAN,
                input_fn=inputs,
                output_fn=outputs.append,
            )

        self.assertEqual(len(record.moves), 1)
        self.assertEqual(inputs.calls, 1)
        self.assertEqual(add_position.call_count, 1)
        self.assertIn(
            "双方が連続王手に該当する局面です。勝者を判定せず対局を停止します。",
            outputs,
        )
        self.assertFalse(any("勝ちです。" in output for output in outputs))

    def test_invalid_move_does_not_advance_repetition_history(self):
        """不正入力は履歴へ加えず、成功手だけを一度追跡する。

        合法手適用前に履歴を増やしてしまい、再入力時に反復判定をずらす誤りを検出する。
        """
        inputs = ScriptedInput(["move 7 7 7 8", "move 7 7 7 6", "resign"])
        outputs = []
        positions = []
        add_position = RepetitionTracker.add_position

        def record_addition(tracker, position):
            positions.append(position.copy())
            return add_position(tracker, position)

        with patch.object(RepetitionTracker, "add_position", new=record_addition):
            record = cli.run_game(
                mode=cli.GameMode.HUMAN_VS_HUMAN,
                input_fn=inputs,
                output_fn=outputs.append,
            )

        self.assertEqual(len(record.moves), 1)
        self.assertEqual(inputs.calls, 3)
        self.assertEqual(len(positions), 1)
        self.assertIn("エラー：到着マスは出発駒の移動先候補に含まれません", outputs)

    def test_human_vs_computer_repetition_tracks_each_successful_side_once(self):
        """人間対コンピュータでも実着手のみを先後一回ずつ追跡する。

        人間手だけを記録したり、自動手を二重計上したり、4回目で終了する誤りを検出する。
        """
        inputs = ScriptedInput(("move 4 9 4 8", "move 4 8 4 9") * 4)
        outputs = []
        computer_moves = (
            BoardMove(Square(5, 1), Square(6, 1), False),
            BoardMove(Square(6, 1), Square(5, 1), False),
        ) * 4
        search_results = [
            SearchResult(SearchCompletion.COMPLETE, move) for move in computer_moves
        ]
        tracked_positions = []
        add_position = RepetitionTracker.add_position

        def record_addition(tracker, position):
            tracked_positions.append(position.copy())
            return add_position(tracker, position)

        with (
            patch.object(
                cli,
                "create_initial_position",
                return_value=self._repetition_position(),
                create=True,
            ),
            patch.object(
                game_search, "search_move_detailed", side_effect=search_results
            ) as search_move,
            patch.object(RepetitionTracker, "add_position", new=record_addition),
        ):
            record = cli.run_game(
                mode=cli.GameMode.HUMAN_VS_COMPUTER,
                input_fn=inputs,
                output_fn=outputs.append,
                clock_settings=_TEST_CLOCK_SETTINGS,
                time_config=_TEST_TIME_CONFIG,
                now_ns=lambda: 0,
            )

        self.assertEqual(len(record.moves), 16)
        self.assertEqual(search_move.call_count, 8)
        self.assertEqual(inputs.calls, 8)
        self.assertEqual(len(tracked_positions), 16)
        self.assertIn("同一局面が4回現れました。対局を続けます。", outputs)
        self.assertIn(
            "同一局面が打開後に再出現したため、千日手が成立しました。対局を終了します。",
            outputs,
        )

    def test_computer_vs_computer_repetition_stops_after_fifth_occurrence(self):
        """コンピュータ同士でも5回目の通常出現で探索を止める。

        自動手経路が判定部品を通さず対局を続け、追加の探索を実行する誤りを検出する。
        """
        inputs = ScriptedInput([])
        outputs = []
        moves = self._ordinary_moves() * 4
        search_results = [
            SearchResult(SearchCompletion.COMPLETE, move) for move in moves
        ] + [KeyboardInterrupt()]

        with (
            patch.object(
                cli,
                "create_initial_position",
                return_value=self._repetition_position(),
                create=True,
            ),
            patch.object(
                game_search, "search_move_detailed", side_effect=search_results
            ) as search_move,
        ):
            record = cli.run_game(
                mode=cli.GameMode.COMPUTER_VS_COMPUTER,
                input_fn=inputs,
                output_fn=outputs.append,
                clock_settings=_TEST_CLOCK_SETTINGS,
                time_config=_TEST_TIME_CONFIG,
                now_ns=lambda: 0,
            )

        self.assertEqual(len(record.moves), 16)
        self.assertEqual(search_move.call_count, 16)
        self.assertEqual(inputs.calls, 0)
        self.assertIn("同一局面が4回現れました。対局を続けます。", outputs)
        self.assertIn(
            "同一局面が打開後に再出現したため、千日手が成立しました。対局を終了します。",
            outputs,
        )
