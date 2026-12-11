"""研究Cの候補選定と独立した最終比較の入出力を検証する。"""

import json
import tempfile
import unittest
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kaname_shogi import training_position_weight_research as research
from kaname_shogi.comparison import GameEndReason
from kaname_shogi.comparison_analysis import PairScore, game_score_bounds
from kaname_shogi.comparison_io import _apply_record_move
from kaname_shogi.evaluation_weight_research import InputGame, Leaf, TrainingSample
from kaname_shogi.game_record import GameRecord
from kaname_shogi.model import Side, create_initial_position
from kaname_shogi.movegen import MoveSelectionPolicy
from kaname_shogi.usi_move import parse_usi_move


class TrainingPositionWeightResearchTest(unittest.TestCase):
    """配分の境界と実験の進行条件を小さいデータで確かめる。"""

    def test_progress_boundaries_use_moves_already_played(self):
        """1/3と2/3は後ろの区分に属する。"""
        # why: 着手後の手数や境界を含む側の取り違えを検出する。
        self.assertEqual(
            [research.progress_band(p, 30) for p in (9, 10, 19, 20)], [0, 1, 1, 2]
        )

    def test_selection_uses_lower_bound_and_fixed_tiebreak(self):
        """未裁定を勝ちに数えず、同点は事前の候補順で選ぶ。"""
        # why: 50%ちょうどや上限だけ50%を超える候補を選ばない。
        half = PairScore(Fraction(1, 2), Fraction(1))
        high = PairScore(Fraction(3, 4), Fraction(3, 4))
        self.assertIsNone(research.choose_profile({"late": half}))
        self.assertEqual(research.choose_profile({"early": high, "late": high}), "late")
        self.assertEqual(
            research.choose_profile({"late": half, "early": high}), "early"
        )

    def test_equal_coefficients_share_one_comparison(self):
        """均等と同じ係数を省略し、候補同士の同値はlateにまとめる。"""
        # why: 同じ指し手選択方式同士の実行や成績の二重計上を防ぐ。
        self.assertEqual(
            research.comparison_representatives({"uniform": 0, "late": 2, "early": 2}),
            {"late": "late", "early": "late"},
        )
        self.assertEqual(
            research.comparison_representatives({"uniform": 0, "late": 0, "early": 2}),
            {"late": None, "early": "early"},
        )

    def test_reference_is_checked_before_learning_or_output_creation(self):
        """未承認の照合資料では入力準備を停止する。"""
        # why: 代替棋譜での学習や不完全な成果物が本比較へ流れるのを防ぐ。
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            reference = root / "modified.json"
            reference.write_text("{}")
            with patch.object(research, "load_games") as load:
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    research.prepare(root, reference, root / "result")
            load.assert_not_called()
            self.assertFalse((root / "result").exists())

    def test_score_input_rejects_failures_and_keeps_uncertainty(self):
        """故障・中断を得点化せず、未裁定だけに幅を持たせる。"""
        # why: 未完了のバッチから候補を確定したり、上限局を引分に固定したりしない。
        policy = MoveSelectionPolicy.RESEARCH_C_SAFETY_0
        self.assertEqual(
            game_score_bounds(GameEndReason.PLY_LIMIT, None, policy),
            (Fraction(0), Fraction(1)),
        )
        self.assertEqual(
            game_score_bounds(GameEndReason.REPETITION, None, policy),
            (Fraction(1, 2), Fraction(1, 2)),
        )
        for reason in (GameEndReason.ERROR, GameEndReason.INTERRUPTED):
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                game_score_bounds(reason, None, policy)

    def _opening(self, suffix: str) -> GameRecord:
        prefix = "7g7f 3c3d 8h2b+ 3a2b 5i6h 5a6b 6h7h 6b7b 2g2f 8c8d 2f2e 8d8e 7i6h 7a6b 4i5h 4a5b"
        record = GameRecord(create_initial_position())
        for token in (prefix + " " + suffix).split():
            _apply_record_move(record, parse_usi_move(token))
        return record

    def test_preparation_reuses_legal_opening_and_checks_input_manifest(self):
        """区分間の重複は18手に移し、変更済み入力を止める。"""
        # why: 16手の同一盤面が最終に漏れる誤りと入力ハッシュ無視を検出する。
        one = InputGame("one.csa", "one", "selection", self._opening("3g3f 7c7d 6g6f"))
        two = InputGame("two.csa", "two", "final", self._opening("3g3f 7c7d 6g6f"))
        training = InputGame("train.csa", "train", "training", one.record)
        games = (training, one, two)
        branches = ((Leaf(safety=1),), (Leaf(),))
        sample = TrainingSample((branches, 0), 20, 30)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            reference = root / "reference.json"
            reference.write_text(json.dumps({"inputs": research._source_inputs(games)}))
            output = root / "run"
            with (
                patch.object(
                    research,
                    "_REFERENCE_SHA256",
                    sha256(reference.read_bytes()).hexdigest(),
                ),
                patch.object(research, "load_games", return_value=games) as load,
                patch.object(
                    research, "collect_samples", return_value=iter((sample,))
                ) as collect,
            ):
                load.return_value = (
                    training,
                    one,
                    InputGame(two.name, "altered", two.group, two.record),
                )
                with self.assertRaisesRegex(ValueError, "棋譜名・SHA-256"):
                    research.prepare(root, reference, output)
                collect.assert_not_called()
                self.assertFalse(output.exists())
                load.return_value = games
                research.prepare(root, reference, output)
            manifest = json.loads((output / "manifest.json").read_text())
            self.assertEqual(manifest["phases"]["selection"]["origins"][0]["ply"], 16)
            self.assertEqual(manifest["phases"]["final"]["origins"][0]["ply"], 18)
            self.assertEqual(manifest["by_band"][2], {"positions": 1, "pairs": 1})
            self.assertEqual(
                manifest["phases"]["selection"]["schedule"][0]["baseline_side"], "sente"
            )
            self.assertEqual(
                manifest["phases"]["selection"]["schedule"][1]["baseline_side"], "gote"
            )
            manifest_path = output / "manifest.json"
            original = manifest_path.read_bytes()
            manifest_path.write_text(json.dumps({**manifest, "profiles": []}))
            with self.assertRaisesRegex(ValueError, "学習候補の集合"):
                research.select(output)
            manifest["profiles"]["late"]["coefficient"] = 8
            manifest["profiles"]["late"]["policy"] = "research-c-depth2-safety-8"
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "代表候補"):
                research.select(output)
            self.assertFalse((output / "selection.json").exists())
            manifest_path.write_bytes(original)
            self.assertEqual(research.select(output)["status"], "same_coefficient")
            self.assertIsNone(research.summarize_final(output)["final"])
            with (output / "final-seeds.json").open("a") as file:
                file.write("\n")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                research.summarize_final(output)

    def test_short_opening_cannot_fill_a_phase(self):
        """次の着手がない開始局面を採用しない。"""
        # why: 短い棋譜を黙って捨てると候補選定と最終で局数が変わる。
        games = (InputGame("short.csa", "digest", "selection", self._opening("")),)
        with self.assertRaisesRegex(ValueError, "short.csa"):
            research._starting_positions(games)

    def _game_batch(self, lower: Fraction, upper: Fraction) -> SimpleNamespace:
        candidate = MoveSelectionPolicy.RESEARCH_C_SAFETY_1
        winning = lower == 1
        reason = GameEndReason.CHECKMATE if winning else GameEndReason.PLY_LIMIT
        game = SimpleNamespace(
            winner_policy=candidate if winning else None,
            reason=reason,
            schedule=SimpleNamespace(candidate_side=Side.SENTE),
        )
        return SimpleNamespace(
            candidate=candidate,
            results=(game,),
            pair_scores=(PairScore(lower, upper),),
            artifact_hashes=(("conditions.json", "digest"),),
        )

    def test_final_rejects_conditions_from_selection_run(self):
        """保存済み比較が正常でも、最終用と違う初期局面や種なら拒否する。"""
        # why: 初期局面を分けても、選定の出力を最終へコピーすると独立性が失われる。
        positions, seeds = b"selection-positions", b"selection-seeds"
        settings = {"pairs_per_position": 1, "max_plies": 256, "workers": 4}
        phase = {
            "positions_sha256": sha256(positions).hexdigest(),
            "seeds_sha256": sha256(seeds).hexdigest(),
            "schedule": [],
        }
        manifest = {
            "uniform_policy": "research-c-depth2-safety-0",
            "profiles": {"late": {"policy": "research-c-depth2-safety-1"}},
            "settings": settings,
            "source_sha256": "source",
            "phases": {
                "selection": phase,
                "final": {
                    **phase,
                    "positions_sha256": sha256(b"final-positions").hexdigest(),
                },
            },
        }
        run = SimpleNamespace(
            baseline=MoveSelectionPolicy.RESEARCH_C_SAFETY_0,
            candidate=MoveSelectionPolicy.RESEARCH_C_SAFETY_1,
            schedule=(),
            config=SimpleNamespace(
                **settings,
                positions_json=positions,
                seed_list_json=seeds,
                move_time_ms=None,
            ),
            conditions={"source_sha256": "source"},
        )
        with patch.object(research, "load_completed_comparison", return_value=run):
            self.assertIs(
                research._load_phase(Path("run"), manifest, "selection", "late"), run
            )
            with self.assertRaisesRegex(ValueError, "比較条件"):
                research._load_phase(Path("run"), manifest, "final", "late")

    def test_final_rechecks_selection_and_uses_final_results_only(self):
        """選定結果を再照合し、最終得点へ選定局を加えない。"""
        # why: 強かった選定成績が独立比較の未裁定を隠す誤りを検出する。
        manifest = {
            "uniform_policy": "research-c-depth2-safety-0",
            "profiles": {"late": {"policy": "research-c-depth2-safety-1"}},
            "representatives": {"late": "late", "early": "late"},
        }
        selection_run = self._game_batch(Fraction(1), Fraction(1))
        final_run = self._game_batch(Fraction(0), Fraction(1))
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch.object(research, "_read_manifest", return_value=(manifest, "digest")),
            patch.object(
                research,
                "_load_phase",
                side_effect=(selection_run, selection_run, final_run),
            ) as load,
        ):
            root = Path(temporary)
            selected = research.select(root)
            self.assertEqual(selected["selected"], "late")
            self.assertEqual(
                selected["candidates"]["early"]["comparison"],
                selected["candidates"]["late"]["comparison"],
            )
            final = research.summarize_final(root)["final"]
            self.assertEqual(final["score"], {"lower": "0", "upper": "1"})
            self.assertEqual(final["decision"], "inconclusive")
            self.assertEqual(load.call_args.args[2:], ("final", "late"))
            self.assertEqual(load.call_count, 3)
            result_path = root / "research-summary.json"
            original = result_path.read_bytes()
            (root / "selection.json").write_text("{}")
            load.side_effect = (selection_run,)
            with self.assertRaisesRegex(ValueError, "選定結果"):
                research.summarize_final(root)
            self.assertEqual(result_path.read_bytes(), original)
