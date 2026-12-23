"""A2+F本判定の実行入口（宣言条件の固定）のテスト。"""

import importlib.util
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "run_a2f_main_judgment",
    Path(__file__).parent.parent / "scripts" / "run_a2f_main_judgment.py",
)
assert _SPEC is not None and _SPEC.loader is not None
runner = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(runner)


class FinalDecisionTests(unittest.TestCase):
    def test_sprt_upper_boundary_adopts_bundle(self):
        """SPRT上側境界到達かつ勝ち越しなら束ね全体を採用する。

        why: 通過をNMP単独成功と呼ばず束ね成果とする宣言の
        判定名を固定するため。
        """
        self.assertEqual(
            runner.final_decision(wins=80, draws=0, losses=20, cap_reached=False),
            "adopt-a2f-bundle",
        )

    def test_sprt_lower_boundary_rejects_and_closes(self):
        """SPRT下側境界到達なら不通過としてLv2を区切る。

        why: 不通過後の再調整・再判定をしない宣言を固定するため。
        """
        self.assertEqual(
            runner.final_decision(wins=20, draws=0, losses=80, cap_reached=False),
            "reject-close-lv2",
        )

    def test_cap_rate_bands(self):
        """上限到達時は55%以上で通過、50%以下で不通過、間は未判定。

        why: 既存adoption_decisionの55%未満一律不採用と違い、
        50%超55%未満を未判定として区切る宣言基準を固定するため。
        """
        self.assertEqual(
            runner.final_decision(wins=110, draws=0, losses=90, cap_reached=True),
            "adopt-a2f-bundle",
        )
        self.assertEqual(
            runner.final_decision(wins=100, draws=0, losses=100, cap_reached=True),
            "reject-close-lv2",
        )
        self.assertEqual(
            runner.final_decision(wins=104, draws=0, losses=96, cap_reached=True),
            "undecided-close-lv2",
        )

    def test_continue_before_boundary_and_cap(self):
        """境界にも上限にも達していなければ継続する。

        why: 途中の局数で結論を確定しないため。
        """
        self.assertEqual(
            runner.final_decision(wins=11, draws=0, losses=9, cap_reached=False),
            "continue",
        )

    def test_declared_conditions_are_fixed(self):
        """対局条件の定数が宣言どおり固定されている。

        why: 選別・本判定のseed・時計・並列数が結果を見てから
        変わらないようにするため。
        """
        self.assertEqual(runner.WORKERS, 8)
        self.assertEqual(runner.SCREENING_SEED_BASE, 2026123600)
        self.assertEqual(runner.MAIN_SEED_BASE, 2026123700)
        self.assertEqual(runner.SCREENING_CLOCK.initial_time_ms, 0)
        self.assertEqual(runner.SCREENING_CLOCK.byoyomi_ms, 5_000)
        self.assertEqual(runner.MAIN_CLOCK.initial_time_ms, 60_000)
        self.assertEqual(runner.MAIN_CLOCK.byoyomi_ms, 10_000)
        self.assertEqual(runner.MAIN_GAMES, 200)


if __name__ == "__main__":
    unittest.main()


class ScreeningCounterGateTests(unittest.TestCase):
    def test_counter_gate_requires_f_and_nmp_activity(self):
        """選別記録でF適用とNMP試行の両方が0でない場合だけ進める。

        why: 配線漏れで候補が動いていない実行を本判定へ進めない
        機械的な開始条件にするため（2026-12-23の再発防止）。
        """
        import json
        import tempfile

        def write(rows):
            f = tempfile.NamedTemporaryFile(
                "w", suffix=".jsonl", delete=False, encoding="utf-8"
            )
            for row in rows:
                f.write(json.dumps(row) + "\n")
            f.close()
            return Path(f.name)

        zero = write([{"candidate_f_applications": 0, "candidate_nmp_attempts": {}}])
        self.assertFalse(runner.screening_counters_active(zero))
        active = write(
            [
                {
                    "candidate_f_applications": 3,
                    "candidate_nmp_attempts": {"iter4_own_rem2": {"attempts": 2}},
                },
            ]
        )
        self.assertTrue(runner.screening_counters_active(active))
        f_only = write([{"candidate_f_applications": 3, "candidate_nmp_attempts": {}}])
        self.assertFalse(runner.screening_counters_active(f_only))
