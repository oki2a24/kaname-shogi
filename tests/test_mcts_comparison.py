"""MCTS比較方式の時間制御と成果物互換を確認する。"""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from kaname_shogi import (
    compare_games,
    comparison_io,
    comparison_result_io,
    comparison_resume,
)
from kaname_shogi import comparison as comparison_module
from kaname_shogi.comparison import ComparisonConfig, ComparisonPosition, make_schedule
from kaname_shogi.model import Side, create_initial_position
from kaname_shogi.movegen import MoveSelectionPolicy, legal_moves
from kaname_shogi.search.mcts import (
    MctsPlayoutEndReason,
    MctsResult,
    MctsRootMoveStat,
)
from kaname_shogi.search.mcts_quiescence import MctsQuiescenceResult
from kaname_shogi.search_control import SearchControl
from kaname_shogi.sfen import parse_sfen
from kaname_shogi.time_management import SearchBudget

MCTS_POLICY = getattr(MoveSelectionPolicy, "MCTS", None)
MCTS_QUIESCENCE_POLICY = getattr(MoveSelectionPolicy, "MCTS_QUIESCENCE", None)
MctsMoveStats = getattr(comparison_module, "MctsMoveStats", None)


class MctsComparisonTests(unittest.TestCase):
    """MCTS比較の入力、時間予算、保存・再読込契約を検証する。"""

    @staticmethod
    def _write_positions(directory):
        """平手開始局面だけを持つ小さな局面セットを保存する。"""
        path = Path(directory) / "positions.json"
        path.write_text(
            json.dumps(
                {
                    "format": "kaname-shogi-comparison-positions-v1",
                    "id": "mcts-test",
                    "positions": [
                        {
                            "id": "initial",
                            "setup_moves": [],
                            "rationale": "MCTS比較の往復確認",
                        }
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return path

    @staticmethod
    def _write_seed_list(directory, positions_path):
        """一組だけのseed-listを局面セットの内容へ結び付けて保存する。"""
        path = Path(directory) / "seeds.json"
        payload = {
            "format": "kaname-shogi-comparison-seeds-v1",
            "purpose": "pilot",
            "positions_sha256": hashlib.sha256(positions_path.read_bytes()).hexdigest(),
            "position_ids": ["initial"],
            "pairs_per_position": 1,
            "source": "os",
            "bits": 128,
            "pairs": [
                {
                    "position_id": "initial",
                    "repetition_index": 0,
                    "baseline_seed": 11,
                    "candidate_seed": 12,
                }
            ],
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    @staticmethod
    def _arguments(
        positions_path, output_dir, *, baseline="mcts", candidate="mcts-quiescence"
    ):
        """MCTS比較CLI引数を作る。予算・seed入力は呼出側が明示する。"""
        return [
            "--baseline",
            baseline,
            "--candidate",
            candidate,
            "--positions",
            str(positions_path),
            "--pairs-per-position",
            "1",
            "--seed",
            "17",
            "--max-plies",
            "1",
            "--output-dir",
            str(output_dir),
        ]

    def _require_implementation(self):
        """未実装policy・計測値をimport例外ではなく契約失敗として示す。"""
        self.assertIsNotNone(MCTS_POLICY, "比較専用MCTS policyが未実装です")
        self.assertIsNotNone(
            MCTS_QUIESCENCE_POLICY,
            "比較専用MCTS静止探索policyが未実装です",
        )
        self.assertIsNotNone(MctsMoveStats, "MCTS一手計測データが未実装です")

    @staticmethod
    def _config(baseline, candidate, *, move_time_ms=100, output_dir=Path("results")):
        """一手上限1のMCTS比較条件を組み立てる。"""
        position = create_initial_position()
        return ComparisonConfig(
            baseline=baseline,
            candidate=candidate,
            positions=(
                ComparisonPosition(
                    "initial",
                    (),
                    "テスト用平手局面",
                    position,
                    "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1",
                    1,
                ),
            ),
            pairs_per_position=1,
            seed=17,
            max_plies=1,
            output_dir=Path(output_dir),
            positions_path=Path("positions.json"),
            positions_json=b"{}",
            move_time_ms=move_time_ms,
        )

    @staticmethod
    def _mcts_result(position):
        """一局テスト用に合法候補順先頭を選ぶMCTS結果を返す。"""
        moves = legal_moves(position)
        return MctsResult(
            moves[0],
            None,
            tuple(MctsRootMoveStat(move, 20, 20) for move in moves[:2]),
            ((MctsPlayoutEndReason.PLY_LIMIT, 2),),
        )

    def test_mcts_modes_require_positive_budget(self):
        """MCTS二方式だけ正の一手時間を要求し、方式混在を拒否する。"""
        # why: MCTS同士の同時間比較を保証し、既存の無時計方式へ誤った制御を混ぜないため。
        self._require_implementation()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            positions_path = self._write_positions(root)
            output_dir = root / "run"
            base = self._arguments(positions_path, output_dir)

            with self.assertRaises(ValueError):
                comparison_io.load_config(base)
            with self.assertRaises(ValueError):
                comparison_io.load_config([*base, "--move-time-ms", "0"])
            with self.assertRaises(ValueError):
                comparison_io.load_config(
                    [
                        *self._arguments(
                            positions_path,
                            output_dir,
                            candidate="material",
                        ),
                        "--move-time-ms",
                        "100",
                    ]
                )

            config = comparison_io.load_config([*base, "--move-time-ms", "100"])

        self.assertEqual(config.move_time_ms, 100)
        self.assertIs(config.baseline, MCTS_POLICY)
        self.assertIs(config.candidate, MCTS_QUIESCENCE_POLICY)

    def test_modes_share_same_start_time_and_total_budget(self):
        """MCTSと併用方式を同じ時計原点で動かし総上限を共有する。"""
        # why: 併用方式が追加計算のぶんだけ長く考える比較条件を防ぐため。
        self._require_implementation()
        position = parse_sfen(
            "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1"
        ).position
        timestamp = 1_000_000_000

        for baseline, candidate, expected_budgets in (
            (MCTS_POLICY, MCTS_QUIESCENCE_POLICY, (SearchBudget(100, 100),)),
            (
                MCTS_QUIESCENCE_POLICY,
                MCTS_POLICY,
                (SearchBudget(90, 90), SearchBudget(100, 100)),
            ),
        ):
            with self.subTest(baseline=baseline):
                config = self._config(baseline, candidate)
                schedule = make_schedule(config)[0]
                result = self._mcts_result(position)
                created_controls = []
                used_controls = []

                def make_control(budget, started_ns, *, now_ns, sink=created_controls):
                    control = SearchControl(budget, started_ns, now_ns=now_ns)
                    sink.append((budget, started_ns, control))
                    return control

                def search_mcts(
                    record,
                    candidates,
                    rng,
                    control,
                    *,
                    sink=used_controls,
                    value=result,
                ):
                    del record, candidates, rng
                    sink.append(control)
                    return value

                def choose_with_quiescence(
                    current, mcts_result, control, *, sink=used_controls
                ):
                    del current
                    sink.append(control)
                    return MctsQuiescenceResult(
                        mcts_result.move, True, True, False, None
                    )

                with (
                    patch.object(
                        comparison_module, "SearchControl", side_effect=make_control
                    ),
                    patch.object(
                        comparison_module, "search_mcts", side_effect=search_mcts
                    ),
                    patch.object(
                        comparison_module,
                        "choose_with_quiescence",
                        side_effect=choose_with_quiescence,
                    ),
                ):
                    game = comparison_module.run_game(
                        schedule,
                        config.positions[0],
                        config,
                        clock_ns=lambda: timestamp,
                    )

                self.assertEqual(game.plies, 1)
                self.assertEqual(
                    tuple(item[0] for item in created_controls), expected_budgets
                )
                self.assertTrue(all(item[1] == timestamp for item in created_controls))
                self.assertEqual(
                    tuple(item[2] for item in created_controls), tuple(used_controls)
                )
                self.assertEqual(game.move_times_ns[0].elapsed_ns, 0)
                self.assertIsNotNone(game.move_times_ns[0].mcts_stats)

    def test_schedule_swaps_mcts_modes_and_keeps_policy_seeds(self):
        """一組二局で先後だけを替え、方式ごとの乱数種を保つ。"""
        # why: 先後入替えで方式とseedを再割当てする誤りを検出するため。
        self._require_implementation()
        config = self._config(MCTS_POLICY, MCTS_QUIESCENCE_POLICY)

        schedule = make_schedule(config)

        self.assertEqual(
            tuple((game.baseline_side, game.candidate_side) for game in schedule),
            ((Side.SENTE, Side.GOTE), (Side.GOTE, Side.SENTE)),
        )
        self.assertEqual(
            tuple((game.baseline_seed, game.candidate_seed) for game in schedule),
            ((17, 18), (17, 18)),
        )

    def test_resume_rejects_a_different_mcts_time_budget(self):
        """保存条件と一手時間が違う比較の再開を拒否する。"""
        # why: 同じ局面とseedでも時間条件が違う結果を同一runへ混ぜないため。
        self._require_implementation()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            positions_path = self._write_positions(root)
            seed_path = self._write_seed_list(root, positions_path)
            output_dir = root / "run"
            args = self._arguments(positions_path, output_dir)
            args.remove("--seed")
            args.remove("17")
            args.extend(("--seed-list", str(seed_path), "--move-time-ms", "100"))
            config = comparison_io.load_config(args)
            output_dir.mkdir()
            conditions = comparison_io.conditions_payload(
                config,
                make_schedule(config),
                source_root=Path(__file__).parents[1],
            )
            comparison_io.atomic_write_json(output_dir / "conditions.json", conditions)

            resumed_args = [*args, "--move-time-ms", "101", "--resume"]
            resumed_config = comparison_io.load_config(resumed_args)

            with self.assertRaisesRegex(ValueError, "条件が保存済み比較条件と一致"):
                comparison_resume.load_resume_state(
                    resumed_config, source_root=Path(__file__).parents[1]
                )

    def test_mcts_conditions_round_trip_scalar_and_seed_list_formats(self):
        """逐次・並列と主乱数種・一覧の条件版をreaderへ往復する。"""
        # why: 時間予算と実行方式が保存条件から失われる不整合を検出するため。
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            positions_path = self._write_positions(root)
            seed_path = self._write_seed_list(root, positions_path)
            for workers in (1, 2):
                for use_seed_list in (False, True):
                    with self.subTest(workers=workers, seed_list=use_seed_list):
                        args = self._arguments(positions_path, root / "run")
                        if use_seed_list:
                            args.remove("--seed")
                            args.remove("17")
                            args.extend(("--seed-list", str(seed_path)))
                        args.extend(
                            ("--move-time-ms", "100", "--workers", str(workers))
                        )
                        config = comparison_io.load_config(args)
                        conditions = comparison_io.conditions_payload(
                            config,
                            make_schedule(config),
                            source_root=Path(__file__).parents[1],
                        )

                        restored, _ = comparison_result_io._load_conditions(
                            conditions, root
                        )

                        self.assertEqual(
                            conditions["format"],
                            "kaname-shogi-comparison-conditions-v4"
                            if workers == 1
                            else "kaname-shogi-comparison-conditions-v5",
                        )
                        self.assertEqual(restored.move_time_ms, 100)
                        self.assertEqual(restored.workers, workers)
                        self.assertEqual(restored.seed_plan is not None, use_seed_list)

    def test_mcts_metrics_round_trip_through_comparison_artifacts(self):
        """CLI実行のMCTS計測値を局JSONへ保存し既存分析readerで復元する。"""
        # why: 勝敗summaryから失われる探索情報も成果物の再検証後に残すため。
        self._require_implementation()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            positions_path = self._write_positions(root)
            seed_path = self._write_seed_list(root, positions_path)
            output_dir = root / "run"
            args = self._arguments(positions_path, output_dir)
            args.remove("--seed")
            args.remove("17")
            args.extend(("--seed-list", str(seed_path), "--move-time-ms", "100"))

            def fake_search(record, candidates, rng, control):
                del rng, control
                return MctsResult(
                    candidates[0],
                    None,
                    tuple(MctsRootMoveStat(move, 20, 20) for move in candidates[:2]),
                    (
                        (MctsPlayoutEndReason.PLY_LIMIT, 2),
                        (MctsPlayoutEndReason.REPETITION, 1),
                    ),
                )

            def fake_quiescence(current, result, control):
                del current, control
                return MctsQuiescenceResult(result.move, True, True, True, None)

            with (
                patch.object(comparison_module, "search_mcts", side_effect=fake_search),
                patch.object(
                    comparison_module,
                    "choose_with_quiescence",
                    side_effect=fake_quiescence,
                ),
            ):
                exit_code = compare_games.main(args)

            loaded = comparison_result_io.load_completed_comparison(output_dir)
            game_path = output_dir / "game-000001.json"
            saved_game = json.loads(game_path.read_text(encoding="utf-8"))
            saved_game["move_times"][0]["mcts_stats"]["ply_limit_playouts"] = -1
            game_path.write_text(json.dumps(saved_game), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "MCTS計測の組合せが不正"):
                comparison_result_io.load_completed_comparison(output_dir)

        self.assertEqual(exit_code, 0)
        self.assertEqual(loaded.config.move_time_ms, 100)
        self.assertEqual(len(loaded.results), 2)
        self.assertEqual(
            tuple(result.move_times_ns[0].policy for result in loaded.results),
            (MCTS_POLICY, MCTS_QUIESCENCE_POLICY),
        )
        for game in loaded.results:
            stats = game.move_times_ns[0].mcts_stats
            self.assertEqual(stats.completed_playouts, 3)
            self.assertEqual(stats.ply_limit_playouts, 2)
        self.assertEqual(
            tuple(
                game.move_times_ns[0].mcts_stats.quiescence_switched
                for game in loaded.results
            ),
            (None, True),
        )

    def test_existing_policies_keep_optional_unbounded_budget(self):
        """既存方式では時間予算を要求せず、未指定の条件値を保持する。"""
        # why: MCTS比較の時計を既存比較CLIの動作へ広げないため。
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            positions_path = self._write_positions(root)
            config = comparison_io.load_config(
                self._arguments(
                    positions_path,
                    root / "run",
                    baseline="material",
                    candidate="random",
                )
            )

        self.assertIsNone(config.move_time_ms)
        self.assertIs(config.baseline, MoveSelectionPolicy.MATERIAL)
        self.assertIs(config.candidate, MoveSelectionPolicy.RANDOM)


if __name__ == "__main__":
    unittest.main()
