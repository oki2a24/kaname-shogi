"""Lv1検証ランナーの判定計算を確認するテスト。"""

import math
import unittest

from kaname_shogi.lv1_verification import (
    SPRT_BOUNDARY,
    adoption_decision,
    score_rate,
    sprt_llr,
)


class Lv1VerificationTest(unittest.TestCase):
    def test_score_rate_counts_draw_as_half(self) -> None:
        """得点率は引き分けを0.5勝として数えることを確認する。

        検出したい誤り: 引き分けを0勝または1勝として数える集計ミス。
        """
        self.assertEqual(score_rate(wins=3, draws=2, losses=5), 0.4)
        self.assertEqual(score_rate(wins=0, draws=0, losses=0), 0.0)

    def test_sprt_llr_sign_and_boundary(self) -> None:
        """SPRTのLLRが勝ち越しで増え、境界がln(19)であることを確認する。

        検出したい誤り: 仮説の向きや境界値の取り違えによる誤判定。
        """
        self.assertAlmostEqual(SPRT_BOUNDARY, math.log(19))
        self.assertGreater(sprt_llr(wins=60, draws=0, losses=40), 0)
        self.assertLess(sprt_llr(wins=40, draws=0, losses=60), 0)
        self.assertGreaterEqual(sprt_llr(wins=90, draws=0, losses=10), SPRT_BOUNDARY)

    def test_adoption_decision(self) -> None:
        """採用基準の三つの経路を確認する。

        検出したい誤り: 事前宣言と異なる条件で採用・不採用を決めること。
        """
        # 証拠ライン到達かつ勝ち越しなら採用。
        self.assertEqual(
            adoption_decision(wins=90, draws=0, losses=10, cap_reached=False),
            "adopt",
        )
        # 下側境界到達なら不採用で早期終了。
        self.assertEqual(
            adoption_decision(wins=10, draws=0, losses=90, cap_reached=False),
            "reject",
        )
        # 上限到達時点で55%以上なら採用、50%超55%未満は不採用。
        self.assertEqual(
            adoption_decision(wins=110, draws=0, losses=90, cap_reached=True),
            "adopt",
        )
        self.assertEqual(
            adoption_decision(wins=104, draws=0, losses=96, cap_reached=True),
            "reject",
        )
        # 途中経過では未決定。
        self.assertEqual(
            adoption_decision(wins=12, draws=0, losses=8, cap_reached=False),
            "continue",
        )


if __name__ == "__main__":
    unittest.main()


class ClassifyOutcomeTest(unittest.TestCase):
    def test_unresolved_is_invalid_not_draw(self) -> None:
        """未裁定・中断を引分けに数えないことを確認する。

        検出したい誤り: 勝者なしを無条件に引分けとして集計へ混入させること。
        """
        from kaname_shogi.lv1_verification import classify_outcome
        from kaname_shogi.model import Side

        unresolved = {
            "status": "interrupted",
            "reason": "unresolved_double_perpetual_check",
            "winner": None,
        }
        self.assertEqual(classify_outcome(unresolved, Side.SENTE), "invalid")
        self.assertEqual(classify_outcome({}, Side.SENTE), "invalid")
        repetition = {
            "status": "completed",
            "reason": "repetition",
            "winner": None,
        }
        self.assertEqual(classify_outcome(repetition, Side.SENTE), "draw")
        timeout = {"status": "completed", "reason": "timeout", "winner": "gote"}
        self.assertEqual(classify_outcome(timeout, Side.SENTE), "loss")
        self.assertEqual(classify_outcome(timeout, Side.GOTE), "win")

    def test_declared_constants(self) -> None:
        """時計・序盤・並列数が事前宣言どおりであることを確認する。

        検出したい誤り: 定数の変更で宣言と異なる条件で対局すること。
        """
        from kaname_shogi import lv1_verification as v

        self.assertEqual(v.CLOCK_SETTINGS.initial_time_ms, 60_000)
        self.assertEqual(v.CLOCK_SETTINGS.byoyomi_ms, 10_000)
        self.assertEqual(v.OPENING_RANDOM_PLIES, 8)
        self.assertEqual(v.WORKERS, 4)


class ClockSettingsTest(unittest.TestCase):
    def test_task_clock_settings_are_passed_to_game(self) -> None:
        """why: 短時間選別では宣言した時計を各対局へ渡し、既定の
        1分＋秒読み10秒へ黙って戻らないようにする。"""
        from unittest.mock import patch

        from kaname_shogi import lv1_verification as v
        from kaname_shogi.cli_clock import CliClockSettings
        from kaname_shogi.movegen import MoveSelectionPolicy

        tasks = v._expected_tasks(
            "screening",
            MoveSelectionPolicy.TWO_PLY_ALPHA_BETA_LV1,
            MoveSelectionPolicy.TWO_PLY_MATERIAL,
            1,
            123,
            clock_settings=CliClockSettings(0, 5_000),
        )
        self.assertEqual(tasks[0]["initial_time_ms"], 0)
        self.assertEqual(tasks[0]["byoyomi_ms"], 5_000)
        captured = {}

        def fake_run_game(*, clock_settings, event_sink, **_kwargs):
            captured["clock_settings"] = clock_settings
            event_sink(
                {
                    "event": "game_end",
                    "status": "completed",
                    "reason": "checkmate",
                    "winner": "sente",
                    "ply": 1,
                }
            )

        with patch.object(v, "run_game", side_effect=fake_run_game):
            record = v._play_one_game(tasks[0])
        self.assertEqual(captured["clock_settings"], CliClockSettings(0, 5_000))
        self.assertEqual(record["initial_time_ms"], 0)
        self.assertEqual(record["byoyomi_ms"], 5_000)


class CandidateAggregationTest(unittest.TestCase):
    def test_candidate_move_sources_and_depths_are_counted(self) -> None:
        """候補側の手の出所と完了深さ内訳を集計することを確認する。

        検出したい誤り: 相手側や共通序盤の手を候補側へ混入させる、
        部分採用を予備手や完了反復へ誤分類する集計ミス。
        """
        from unittest.mock import patch

        from kaname_shogi import lv1_verification as v

        def fake_run_game(*, event_sink, **_kwargs):
            for event in (
                # 共通序盤（RANDOM）は候補側に数えない。
                {
                    "event": "turn_result",
                    "policy": "RANDOM",
                    "applied": True,
                    "completed_depth": None,
                    "move_source": "unknown",
                },
                {
                    "event": "turn_result",
                    "policy": "TWO_PLY_ALPHA_BETA_LV1",
                    "applied": True,
                    "completed_depth": 2,
                    "move_source": "completed_iteration",
                },
                {
                    "event": "turn_result",
                    "policy": "TWO_PLY_ALPHA_BETA_LV1",
                    "applied": True,
                    "completed_depth": 1,
                    "move_source": "evaluated_partial",
                },
                {
                    "event": "turn_result",
                    "policy": "TWO_PLY_ALPHA_BETA_LV1",
                    "applied": True,
                    "completed_depth": None,
                    "move_source": "legal_fallback",
                },
                # 相手側は数えない。
                {
                    "event": "turn_result",
                    "policy": "TWO_PLY_MATERIAL",
                    "applied": True,
                    "completed_depth": None,
                    "move_source": "unknown",
                },
                {
                    "event": "game_end",
                    "status": "completed",
                    "reason": "checkmate",
                    "winner": "sente",
                    "ply": 10,
                },
            ):
                event_sink(event)

        task = {
            "game_id": "x",
            "card": "c",
            "pair_index": 0,
            "seed": 1,
            "candidate_side": "sente",
            "candidate_policy": "TWO_PLY_ALPHA_BETA_LV1",
            "opponent_policy": "TWO_PLY_MATERIAL",
        }
        with patch.object(v, "run_game", side_effect=fake_run_game):
            record = v._play_one_game(task)
        self.assertEqual(record["outcome"], "win")
        self.assertEqual(record["candidate_moves"], 3)
        self.assertEqual(
            record["candidate_move_sources"],
            {"completed_iteration": 1, "evaluated_partial": 1, "legal_fallback": 1},
        )
        self.assertEqual(
            record["candidate_completed_depths"],
            {"2": 1, "1": 1, "none": 1},
        )


class OpponentAggregationTest(unittest.TestCase):
    def test_opponent_moves_depths_and_timeout_are_counted(self) -> None:
        """why: Fast対Orderedでは速度差が深さ4未完了手数に出るため、
        候補側だけでなく相手側の手数・深さ内訳・時間切れも同じ形で
        記録し、方式ごとの比較ができるようにする。"""
        from unittest.mock import patch

        from kaname_shogi import lv1_verification as v

        def fake_run_game(*, event_sink, **_kwargs):
            for event in (
                # 共通序盤（RANDOM）はどちらの方式にも数えない。
                {
                    "event": "turn_result",
                    "side": "sente",
                    "policy": "RANDOM",
                    "applied": True,
                    "completed_depth": None,
                    "move_source": "unknown",
                },
                {
                    "event": "turn_result",
                    "side": "sente",
                    "policy": "TWO_PLY_ALPHA_BETA_LV1",
                    "applied": True,
                    "completed_depth": 4,
                    "move_source": "completed_iteration",
                },
                {
                    "event": "turn_result",
                    "side": "sente",
                    "policy": "TWO_PLY_ALPHA_BETA_LV1",
                    "applied": True,
                    "completed_depth": 3,
                    "move_source": "evaluated_partial",
                },
                {
                    "event": "turn_result",
                    "side": "sente",
                    "policy": "TWO_PLY_ALPHA_BETA_LV1",
                    "applied": True,
                    "completed_depth": None,
                    "move_source": "legal_fallback",
                },
                {
                    "event": "turn_result",
                    "side": "gote",
                    "policy": "TWO_PLY_MATERIAL",
                    "applied": True,
                    "completed_depth": 4,
                    "move_source": "completed_iteration",
                },
                {
                    "event": "turn_result",
                    "side": "gote",
                    "policy": "TWO_PLY_MATERIAL",
                    "applied": True,
                    "completed_depth": 2,
                    "move_source": "evaluated_partial",
                },
                {
                    "event": "turn_result",
                    "side": "gote",
                    "policy": "TWO_PLY_MATERIAL",
                    "applied": True,
                    "completed_depth": None,
                    "move_source": "legal_fallback",
                },
                # 時間切れの手は適用されていないので手数には数えず、
                # 時間切れフラグだけを相手側へ付ける。
                {
                    "event": "turn_result",
                    "side": "gote",
                    "policy": "TWO_PLY_MATERIAL",
                    "applied": False,
                    "completed_depth": 1,
                    "move_source": "evaluated_partial",
                    "expired": True,
                },
                {
                    "event": "game_end",
                    "status": "completed",
                    "reason": "timeout",
                    "winner": "sente",
                    "ply": 14,
                },
            ):
                event_sink(event)

        task = {
            "game_id": "x",
            "card": "c",
            "pair_index": 0,
            "seed": 1,
            "candidate_side": "sente",
            "candidate_policy": "TWO_PLY_ALPHA_BETA_LV1",
            "opponent_policy": "TWO_PLY_MATERIAL",
        }
        with patch.object(v, "run_game", side_effect=fake_run_game):
            record = v._play_one_game(task)
        self.assertEqual(record["outcome"], "win")
        # 既存の候補側フィールドは維持する。
        self.assertEqual(record["candidate_moves"], 3)
        self.assertEqual(record["completed_depth_mean"], 3.5)
        self.assertEqual(record["completed_depth_max"], 4)
        self.assertEqual(record["candidate_completed_depth_mean"], 3.5)
        self.assertEqual(record["candidate_completed_depth_max"], 4)
        self.assertEqual(record["candidate_depth4_incomplete"], 2)
        self.assertEqual(record["candidate_timeout"], False)
        self.assertEqual(record["opponent_moves"], 3)
        self.assertEqual(
            record["opponent_move_sources"],
            {"completed_iteration": 1, "evaluated_partial": 1, "legal_fallback": 1},
        )
        self.assertEqual(
            record["opponent_completed_depths"],
            {"4": 1, "2": 1, "none": 1},
        )
        self.assertEqual(record["opponent_completed_depth_mean"], 3.0)
        self.assertEqual(record["opponent_completed_depth_max"], 4)
        self.assertEqual(record["opponent_depth4_incomplete"], 2)
        self.assertEqual(record["opponent_timeout"], True)

    def test_candidate_timeout_is_attributed_to_candidate(self) -> None:
        """why: 時間切れフラグは勝者側ではなく、時間切れした側の
        方式へ付けなければ、速度差の記録として逆向きになる。"""
        from unittest.mock import patch

        from kaname_shogi import lv1_verification as v

        def fake_run_game(*, event_sink, **_kwargs):
            for event in (
                {
                    "event": "turn_result",
                    "side": "gote",
                    "policy": "TWO_PLY_ALPHA_BETA_LV1",
                    "applied": False,
                    "completed_depth": 2,
                    "move_source": "evaluated_partial",
                    "expired": True,
                },
                {
                    "event": "game_end",
                    "status": "completed",
                    "reason": "timeout",
                    "winner": "sente",
                    "ply": 9,
                },
            ):
                event_sink(event)

        task = {
            "game_id": "y",
            "card": "c",
            "pair_index": 0,
            "seed": 1,
            "candidate_side": "gote",
            "candidate_policy": "TWO_PLY_ALPHA_BETA_LV1",
            "opponent_policy": "TWO_PLY_MATERIAL",
        }
        with patch.object(v, "run_game", side_effect=fake_run_game):
            record = v._play_one_game(task)
        self.assertEqual(record["outcome"], "loss")
        self.assertEqual(record["candidate_timeout"], True)
        self.assertEqual(record["opponent_timeout"], False)
        self.assertEqual(record["candidate_moves"], 0)
        self.assertEqual(record["candidate_depth4_incomplete"], 0)
        self.assertEqual(record["opponent_moves"], 0)
        self.assertIsNone(record["opponent_completed_depth_mean"])
        self.assertIsNone(record["opponent_completed_depth_max"])
