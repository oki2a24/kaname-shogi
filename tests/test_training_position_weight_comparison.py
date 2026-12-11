"""研究Cの評価係数が比較の入口と保存結果に伝わることを確認する。"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kaname_shogi.comparison import run_game
from kaname_shogi.comparison_result_io import load_completed_comparison
from kaname_shogi.evaluation_weight_research import Leaf, choose_research_move
from kaname_shogi.game_record import RecordedMove
from kaname_shogi.model import Side, Square, create_initial_position
from kaname_shogi.move import BoardMove


class TrainingPositionWeightComparisonTest(unittest.TestCase):
    """実プロセスの対局と既存readerの契約を確かめる。"""

    def test_depth_two_applies_weight_and_preserves_order_and_terminal(self):
        """元の手番の係数、着手順、終局値を深さ2の選択へ適用する。"""
        # why: 係数の固定、応手のmax化、同点時の後勝ち、通常点による詰み上書きを検出する。
        position = create_initial_position()
        first = BoardMove(Square(7, 7), Square(7, 6), False)
        second = BoardMove(Square(2, 7), Square(2, 6), False)
        branches = (
            (Leaf(safety=-1), Leaf(safety=2)),
            (Leaf(),),
        )
        with patch(
            "kaname_shogi.evaluation_weight_research.collect_candidates",
            return_value=((first, second), branches),
        ):
            self.assertEqual(choose_research_move(position, 0), first)
            self.assertEqual(choose_research_move(position, 8), second)
        with patch(
            "kaname_shogi.evaluation_weight_research.collect_candidates",
            return_value=(
                (first, second),
                ((Leaf(material=999),), (Leaf(terminal=(1, 0)),)),
            ),
        ):
            self.assertEqual(choose_research_move(position, 8), second)

    def test_coefficients_follow_policies_through_resume(self):
        """係数が先後交換に追従し、同じ条件で完了済み局を保持する。"""
        # why: 方式名の未登録、係数の取り違え、再開での完了局再実行を検出する。
        root = Path(__file__).resolve().parents[1]
        positions = json.loads(
            (root / "data/comparison/c2-king-safety-positions-v1.json").read_text()
        )
        positions["positions"] = [positions["positions"][1]]
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            inputs = tmp / "positions.json"
            inputs.write_text(json.dumps(positions))
            seeds = tmp / "seeds.json"
            output = tmp / "run"
            prepared = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "kaname_shogi.prepare_comparison_seeds",
                    "--positions",
                    str(inputs),
                    "--pairs-per-position",
                    "1",
                    "--purpose",
                    "pilot",
                    "--output",
                    str(seeds),
                ],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            self.assertEqual(prepared.returncode, 0, prepared.stderr)
            command = [
                sys.executable,
                "-m",
                "kaname_shogi.compare_games",
                "--baseline",
                "research-c-depth2-safety-0",
                "--candidate",
                "research-c-depth2-safety-8",
                "--positions",
                str(inputs),
                "--pairs-per-position",
                "1",
                "--seed-list",
                str(seeds),
                "--max-plies",
                "1",
                "--workers",
                "2",
                "--output-dir",
                str(output),
            ]
            compared = subprocess.run(
                command,
                cwd=root,
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
            )
            self.assertEqual(compared.returncode, 0, compared.stderr)
            run = load_completed_comparison(output)
            self.assertEqual(
                run.conditions["policy_parameters"],
                {
                    "baseline": {"depth": 2, "material": 10, "safety": 0},
                    "candidate": {"depth": 2, "material": 10, "safety": 8},
                },
            )
            by_gote = {
                result.schedule.candidate_side is Side.GOTE: result.record.moves[0]
                for result in run.results
            }
            self.assertEqual(len(by_gote), 2)
            # 固定の実局面では、いずれの係数でも後手角の成らない着手が選ばれる。
            self.assertEqual(
                tuple(by_gote.values()),
                (RecordedMove(Square(2, 2), Square(8, 8), False),) * 2,
            )
            for game in run.schedule:
                with patch(
                    "kaname_shogi.comparison.choose_research_move",
                    return_value=BoardMove(Square(2, 2), Square(8, 8), False),
                ) as choose:
                    result = run_game(game, run.config.positions[0], run.config)
                self.assertEqual(len(result.record.moves), 1)
                self.assertEqual(
                    choose.call_args.args[1],
                    8 if game.candidate_side is Side.GOTE else 0,
                )
            first, last = [output / f"{game.game_id}.json" for game in run.schedule]
            preserved = first.read_bytes()
            last.unlink()
            wrong = [
                "research-c-depth2-safety-7"
                if part == "research-c-depth2-safety-8"
                else part
                for part in command
            ]
            refused = subprocess.run(
                [*wrong, "--resume"],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
            self.assertNotEqual(refused.returncode, 0)
            self.assertFalse(last.exists())
            resumed = subprocess.run(
                [*command, "--resume"],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
            )
            self.assertEqual(resumed.returncode, 0, resumed.stderr)
            self.assertEqual(first.read_bytes(), preserved)
            self.assertEqual(
                [
                    result.record.moves
                    for result in load_completed_comparison(output).results
                ],
                [result.record.moves for result in run.results],
            )
