"""葉では合法手の有無だけを調べる等価高速化（案2e）の契約を確認する。"""

import unittest
from random import Random

from kaname_shogi import game_search
from kaname_shogi.model import Side
from kaname_shogi.movegen import MoveSelectionPolicy
from kaname_shogi.search import alpha_beta, shogi
from kaname_shogi.search.diagnostics import SearchCounters
from kaname_shogi.search_control import SearchControl
from kaname_shogi.sfen import parse_sfen

KINGS = "8k/9/9/9/9/9/9/9/K8 b - 1"
MATE = "3pkp3/3p1p3/4RG3/9/9/9/9/9/K8 b - 1"
ESCAPE = "8k/9/4gs3/9/4R4/9/9/9/K8 b - 1"
# 後手玉が自軍の歩に囲まれ、王手でないのに合法手がない局面。
NO_LEGAL_MOVE = "K8/9/9/9/9/9/9/3ppp3/3pkp3 b - 1"
# 持ち歩を5二へ打つと詰むが打ち歩詰めで打てない局面。
UCHI_FUZUME = "3pkp3/3p1p3/5G3/9/9/9/9/9/K8 b P 1"
INITIAL = "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1"


def _search(sfen, depth, *, leaf_legal_check, counters=None):
    """時間無制限の制御付きαβ探索を一回実行する。"""
    position = parse_sfen(sfen).position
    operations = shogi.make_controlled_operations(
        position.side_to_move,
        counters=counters,
        evaluation="lv1",
        move_ordering=True,
        leaf_legal_check=leaf_legal_check,
    )
    return alpha_beta.search_controlled(
        position, depth, operations, SearchControl(None, 0, now_ns=lambda: 0)
    )


class LeafLegalCheckTests(unittest.TestCase):
    def test_matches_baseline_on_terminal_and_check_positions(self):
        """詰み・合法手なし・打ち歩詰め・王手中の葉でも基準と一致する。

        葉の有無確認が終端判定を誤り、詰みを通常評価に落とす誤りや、
        打ち歩詰めの歩打ちを合法手として数える誤りを検出する。
        """
        for sfen in (KINGS, MATE, ESCAPE, NO_LEGAL_MOVE, UCHI_FUZUME, INITIAL):
            for depth in (1, 2, 3):
                with self.subTest(sfen=sfen, depth=depth):
                    baseline = _search(sfen, depth, leaf_legal_check=False)
                    candidate = _search(sfen, depth, leaf_legal_check=True)
                    self.assertEqual(
                        (candidate.score, candidate.move, candidate.visited_nodes),
                        (baseline.score, baseline.move, baseline.visited_nodes),
                    )

    def test_leaf_counter_fires_and_counts_terminals(self):
        """葉チェックのカウンタが実際に発火し、終端も数える。

        配線漏れで候補が一度も使われないまま等価に見える誤りを検出する。
        """
        counters = SearchCounters()
        _search(INITIAL, 2, leaf_legal_check=True, counters=counters)
        self.assertGreater(counters.leaf_checks, 0)

        # 合法手なしの側が葉に来る局面では、終端として数える。
        terminal_counters = SearchCounters()
        _search(NO_LEGAL_MOVE, 1, leaf_legal_check=True, counters=terminal_counters)
        self.assertGreater(terminal_counters.leaf_checks, 0)
        self.assertGreater(terminal_counters.leaf_terminals, 0)

    def test_root_and_disabled_candidate_do_not_use_leaf_check(self):
        """根（深さ0）と無効時は葉チェックを使わない。

        根の優先手照合や全候補列挙を壊す誤りを検出する。
        """
        root_counters = SearchCounters()
        _search(INITIAL, 0, leaf_legal_check=True, counters=root_counters)
        self.assertEqual(root_counters.leaf_checks, 0)

        disabled_counters = SearchCounters()
        _search(INITIAL, 2, leaf_legal_check=False, counters=disabled_counters)
        self.assertEqual(disabled_counters.leaf_checks, 0)

    def test_quiescence_operations_do_not_use_leaf_check(self):
        """静止探索方式では葉チェックを使わない。

        静止探索が葉の合法手一覧を必要とするため、置き換えると
        末端探索が壊れる誤りを検出する。
        """
        position = parse_sfen(INITIAL).position
        counters = SearchCounters()
        operations = shogi.make_quiescence_operations(Side.SENTE, 1, counters=counters)
        alpha_beta.search_controlled(
            position, 1, operations, SearchControl(None, 0, now_ns=lambda: 0)
        )
        self.assertEqual(counters.leaf_checks, 0)


class LeafCheckPolicyWiringTests(unittest.TestCase):
    def test_candidate_policy_fires_leaf_check_on_game_path(self):
        """候補方式が実対局経路で葉チェックを発火させる。

        方式名だけ追加して配線を忘れ、Fastと同一のまま選別する
        配線漏れを検出する。Fast側は葉チェックを使わないことも見る。
        """
        position = parse_sfen(KINGS).position
        control = SearchControl(None, 0, now_ns=lambda: 0)
        candidate = game_search.search_move_detailed(
            position,
            MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_LEAF,
            Random(1),
            control,
        )
        self.assertGreater(candidate.leaf_checks, 0)
        fast = game_search.search_move_detailed(
            position,
            MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST,
            Random(1),
            SearchControl(None, 0, now_ns=lambda: 0),
        )
        self.assertEqual(fast.leaf_checks, 0)
        self.assertEqual(candidate.response.move, fast.response.move)


if __name__ == "__main__":
    unittest.main()
