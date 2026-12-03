"""棋譜再生と勝率曲線の集計契約を確認する。"""

import unittest

from kaname_shogi import win_curves
from kaname_shogi.sfen import parse_sfen


class WinCurvesTest(unittest.TestCase):
    """先後と対局単位の扱いを検証する。"""

    def test_resignation_uses_replayed_side_to_move(self):
        """投了時の手番と再生した着手が対応する。

        先手開始なので、着手数の奇偶で投了側が変わる。
        """
        # why: 先手勝ちの固定や、最後の指し手を投了側と取り違える誤りを検出する。
        for moves, result in (("+7776FU\n", "sente"), ("+7776FU\n-3334FU\n", "gote")):
            with self.subTest(result=result):
                game = win_curves.read_game("PI\n+\n" + moves + "%TORYO\n")
                self.assertEqual(game.result, result)
                self.assertEqual(len(game.record.moves), moves.count("\n"))

    def test_non_resignation_outcomes_are_classified(self):
        """千日手などの引き分けと、対象外の終局を区別する。

        いずれも着手した側に勝者を決め打ちせず集計から除く。
        """
        # why: 時間切れなどを投了と同じ方法で勝敗に含める誤りを検出する。
        for terminal, result in (
            ("%SENNICHITE", "draw"),
            ("%JISHOGI", "draw"),
            ("%HIKIWAKE", "draw"),
            ("%TIME_UP", "unknown"),
            ("", "unknown"),
        ):
            with self.subTest(terminal=terminal):
                game = win_curves.read_game(f"PI\n+\n+7776FU\n{terminal}\n")
                self.assertEqual(game.result, result)

    def test_wrong_side_or_piece_is_rejected(self):
        """合法手でも棋譜の先後や駒種が合わなければ拒否する。

        棋譜の誤記を見落としたまま位置だけで再生する誤りを防ぐ。
        """
        # why: 座標だけで再生すると不整合を見落とす。
        for move in ("-7776FU", "+7776KI"):
            with self.subTest(move=move), self.assertRaises(ValueError):
                win_curves.read_game(f"PI\n+\n{move}\n%TORYO\n")

    def test_counts_bands_outcomes_and_distinct_games(self):
        """境界、条件群、対局数、両方式共通の評価値帯を照合する。

        同じ局面の繰り返しを複数対局と誤認したり、中立群を落としたりする誤りを検出する。
        """
        # why: 幅21では-11と-10、10と11がそれぞれ異なる帯に入る。
        report = win_curves.summarize(
            [
                ("sente", [(-11, 1), (-11, 1), (10, 1)]),
                ("gote", [(-10, -1), (11, -1), (0, 0)]),
                ("sente", [(0, -1)]),
                ("draw", [(0, 1)]),
                ("unknown", [(0, -1)]),
            ],
            width=21,
            min_games=1,
        )
        self.assertEqual(
            report["outcomes"], {"sente": 2, "gote": 1, "draw": 1, "unknown": 1}
        )
        bands = report["curves"]["material"]
        self.assertEqual(
            bands[-21]["positive"], {"sente": 2, "gote": 0, "games": 1, "win_rate": 1.0}
        )
        self.assertEqual(
            bands[0]["all"], {"sente": 2, "gote": 2, "games": 3, "win_rate": 0.5}
        )
        self.assertEqual(bands[0]["negative"]["win_rate"], 0.5)
        self.assertEqual(bands[21]["negative"]["gote"], 1)
        self.assertEqual(
            report["comparison"],
            [{"center": 0, "material_gap": 0.5, "safety_gap": 0.5}],
        )

    def test_gap_is_compared_only_with_sufficient_games(self):
        """同じ帯の正負両群に対局がそろうと勝率差を比較する。

        一局に複数の局面があっても最小対局数を満たしたことにはしない。
        """
        # why: 局面数で最小対局数を判定する誤りを検出する。
        games = [("sente", [(0, 1), (0, 1)]), ("gote", [(0, -1)])]
        self.assertEqual(
            win_curves.summarize(games, width=21, min_games=1)["comparison"],
            [{"center": 0, "material_gap": 1.0, "safety_gap": 1.0}],
        )
        self.assertEqual(
            win_curves.summarize(games, width=21, min_games=2)["comparison"], []
        )

    def test_safety_changes_band_and_only_common_bands_are_compared(self):
        """安全度を加えると境界をまたぎ、両方式の共通帯で勝率差が変わる。

        基準は中心0と21の両方で比較可能だが、候補の中心21では負群が空になる。
        """
        # why: 候補の加算忘れと、基準だけで比較対象を選ぶ誤りを検出する。
        report = win_curves.summarize(
            [
                ("sente", [(10, 1), (21, 1)]),
                ("gote", [(0, 1), (9, 1), (0, -1), (11, -1)]),
            ],
            width=21,
            min_games=1,
        )
        self.assertEqual(
            report["curves"]["safety"][21]["positive"],
            {"sente": 2, "gote": 0, "games": 1, "win_rate": 1.0},
        )
        self.assertEqual(
            report["comparison"],
            [{"center": 0, "material_gap": 1 / 3, "safety_gap": 0.0}],
        )

    def test_scores_are_sente_relative_on_gote_turn(self):
        """後手番でも駒得と安全度を先手視点で返す。

        後手玉の隣一マスへ利く先手飛車を置き、手番視点との違いを確認する。
        """
        # why: 後手番に符号を反転したり、危険マス数の引き算を逆にしたりする誤りを検出する。
        position = parse_sfen("4k4/9/4R4/9/9/9/9/9/K8 w - 1").position
        self.assertEqual(win_curves.score_position(position), (150, 1))
