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
