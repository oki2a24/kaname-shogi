"""ヌルムーブ剪定事前診断の集計・選定ロジックのテスト。"""

import importlib.util
import unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "diagnose_null_move_pruning",
    Path(__file__).parent.parent / "scripts" / "diagnose_null_move_pruning.py",
)
diagnose = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(diagnose)


def event(diff, mis, saved):
    return {"diff": diff, "mis_cut": mis, "saved_nodes": saved}


class MarginStatsTest(unittest.TestCase):
    def test_counts_only_events_beyond_margin(self):
        """マージン未満の切断は止まるため、残る切断だけを数える。

        why: マージン曲線の誤切断率と節約ノード数を正しく出すため。
        """
        events = [event(50, True, 10), event(150, False, 20), event(250, True, 30)]
        stats = diagnose.margin_stats(events, 100)
        self.assertEqual(stats["cuts"], 2)
        self.assertEqual(stats["mis_cuts"], 1)
        self.assertEqual(stats["saved_nodes"], 50)
        self.assertAlmostEqual(stats["mis_rate"], 0.5)


class SelectMarginTest(unittest.TestCase):
    def test_selects_smallest_passing_margin(self):
        """合格する最小マージンを選ぶ。

        why: 誤切断率5%以下かつ節約保持率50%以上という事前基準を守るため。
        """
        events = [event(50, True, 10)] * 10 + [event(150, False, 10)] * 10
        events += [event(350, False, 10)] * 10
        self.assertEqual(diagnose.select_margin(events, [100, 200, 300]), 100)

    def test_returns_none_when_no_margin_passes(self):
        """合格案がなければNoneを返す。

        why: 合格案がないまま対局判定へ進めないため。
        """
        events = [event(900, True, 10)] * 10
        self.assertIsNone(diagnose.select_margin(events, [100, 200, 300, 500, 800]))


if __name__ == "__main__":
    unittest.main()
