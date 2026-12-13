"""Lv1評価（駒位置テーブル等の手作り評価）の公開契約を確認する。

数値の出所は別プロジェクト shogi-ai-muse
(https://github.com/oki2a24/shogi-ai-muse) の最弱レベル「Lv1」の
手作り評価で、人が調整した手調整値である。
"""

import unittest
from dataclasses import FrozenInstanceError

from kaname_shogi.lv1_evaluation import (
    evaluate_lv1,
    format_lv1_breakdown,
    lv1_breakdown,
)
from kaname_shogi.model import Position, Side, create_initial_position
from kaname_shogi.sfen import parse_sfen


def _position(sfen: str) -> Position:
    return parse_sfen(sfen).position


class Lv1EvaluationTests(unittest.TestCase):
    """Lv1評価の部品・符号・内訳表示の公開契約を確認する。"""

    def test_initial_position_is_even(self):
        """平手初期局面の評価値と各部品はすべて0になる。

        先後で相殺すべき部品が片側だけに寄る誤りを検出する。
        """
        position = create_initial_position()
        breakdown = lv1_breakdown(position, Side.SENTE)
        self.assertEqual(breakdown.piece_square, 0)
        self.assertEqual(breakdown.hand, 0)
        self.assertEqual(breakdown.defender_proximity, 0)
        self.assertEqual(breakdown.big_piece_proximity, 0)
        self.assertEqual(breakdown.slider_activity, 0)
        self.assertEqual(breakdown.king_safety, 0)
        self.assertEqual(breakdown.total, 0)
        self.assertEqual(evaluate_lv1(position, Side.SENTE), 0)

    def test_gold_position_and_king_safety_breakdown(self):
        """金の位置価値と玉安全度の内訳が代表局面で一致する。

        筋の折り畳み（中央ほど高い）と、玉に隣接する守り駒への加点22点の
        取り違えを検出する。玉は先手５九・後手５一に固定する。
        """
        cases = (
            # 金９九: PST490、安全度0
            ("4k4/9/9/9/9/9/9/9/G3K4 b - 1", 490, 0, 490),
            # 金５八: PST502、安全度22
            ("4k4/9/9/9/9/9/9/4G4/4K4 b - 1", 502, 22, 524),
            # 金６九: PST499、安全度22
            ("4k4/9/9/9/9/9/9/9/3GK4 b - 1", 499, 22, 521),
        )
        for sfen, pst, safety, total in cases:
            with self.subTest(sfen=sfen):
                breakdown = lv1_breakdown(_position(sfen), Side.SENTE)
                self.assertEqual(breakdown.piece_square, pst)
                self.assertEqual(breakdown.king_safety, safety)
                self.assertEqual(breakdown.total, total)

    def test_hand_piece_values(self):
        """持ち駒は基本価値より少し高い専用価値で数える（深く進んだ歩は例外）。

        持ち駒を盤上の基本価値で数える誤りと、全7種の値の取り違えを検出する。
        """
        cases = (
            ("P", 110),
            ("L", 330),
            ("N", 350),
            ("S", 470),
            ("G", 520),
            ("B", 880),
            ("R", 950),
        )
        for hand, value in cases:
            with self.subTest(hand=hand):
                sfen = f"4k4/9/9/9/9/9/9/9/4K4 b {hand} 1"
                breakdown = lv1_breakdown(_position(sfen), Side.SENTE)
                self.assertEqual(breakdown.hand, value)
                self.assertEqual(breakdown.total, value)

    def test_rook_slider_activity(self):
        """飛車の利きは駒にぶつかるマスまで数え、1マス4点で加点する。

        利きの数え方（ぶつかるマスを含む）と左右対称性を検出する。
        """
        cases = (
            ("4k4/9/9/9/9/9/9/9/R3K4 b - 1", 880, 48, 928),
            ("4k4/9/9/9/9/9/9/9/4K3R b - 1", 880, 48, 928),
            ("4k4/9/9/9/9/9/9/9/3RK4 b - 1", 889, 48, 937),
        )
        for sfen, pst, activity, total in cases:
            with self.subTest(sfen=sfen):
                breakdown = lv1_breakdown(_position(sfen), Side.SENTE)
                self.assertEqual(breakdown.piece_square, pst)
                self.assertEqual(breakdown.slider_activity, activity)
                self.assertEqual(breakdown.total, total)

    def test_pawn_advance_and_gote_sign(self):
        """歩は相手陣に近いほど高く、後手の駒は負に数える。

        段の向きを先後で反転し忘れる誤りと、符号の誤りを検出する。
        """
        gote_pawn = _position("4k4/9/9/9/9/9/9/4p4/4K4 w - 1")
        self.assertEqual(evaluate_lv1(gote_pawn, Side.SENTE), -145)
        sente_pawn = _position("P3k4/9/9/9/9/9/9/9/4K4 b - 1")
        self.assertEqual(evaluate_lv1(sente_pawn, Side.SENTE), 154)

    def test_defender_and_big_piece_proximity(self):
        """敵玉に近い守り駒と大駒へ距離に応じた小さな加点をする。

        守り駒（金・銀系）と馬・龍の区別、距離6未満だけ加点する
        条件の誤りを検出する。
        """
        silver = _position("4k4/9/9/4S4/9/9/9/9/4K4 b - 1")
        breakdown = lv1_breakdown(silver, Side.SENTE)
        self.assertEqual(breakdown.defender_proximity, 9)
        self.assertEqual(breakdown.total, 469)

        horse = _position("4k4/9/9/4+B4/9/9/9/9/4K4 b - 1")
        breakdown = lv1_breakdown(horse, Side.SENTE)
        self.assertEqual(breakdown.big_piece_proximity, 6)
        self.assertEqual(breakdown.slider_activity, 56)
        self.assertEqual(breakdown.total, 1138)

    def test_perspective_flips_sign(self):
        """後手視点では全ての部品と合計の符号が反転する。

        視点変換を合計だけに適用し内訳と食い違う誤りと、接近・利きの
        符号を視点によらず先手基準にする誤りを検出する。全6部品が
        非ゼロの複合局面を使う。
        """
        position = _position("4k4/9/9/4+B4/5S3/9/9/4G4/4K4 b P 1")
        sente = lv1_breakdown(position, Side.SENTE)
        gote = lv1_breakdown(position, Side.GOTE)
        for field in (
            "piece_square",
            "hand",
            "defender_proximity",
            "big_piece_proximity",
            "slider_activity",
            "king_safety",
        ):
            with self.subTest(field=field):
                self.assertNotEqual(getattr(sente, field), 0)
                self.assertEqual(getattr(gote, field), -getattr(sente, field))
        self.assertEqual(gote.total, -sente.total)
        self.assertEqual(
            evaluate_lv1(position, Side.GOTE), -evaluate_lv1(position, Side.SENTE)
        )

    def test_missing_king_raises(self):
        """玉が欠けた局面では評価せずValueErrorにする。

        玉位置を仮定して安全度や接近を誤って計算する実装を検出する。
        """
        position = _position("9/9/9/9/4P4/9/9/9/4K4 b - 1")
        with self.assertRaisesRegex(ValueError, "玉"):
            lv1_breakdown(position, Side.SENTE)

    def test_dragon_and_bishop_slider_activity(self):
        """龍は縦横、角は斜めの滑り方向の利きを数える。

        龍の利き方向の取り違えと、素の角を利き計算から外す誤りを
        検出する。中央５五に置いた代表値で固定する。
        """
        dragon = lv1_breakdown(_position("4k4/9/9/9/4+R4/9/9/9/4K4 b - 1"), Side.SENTE)
        self.assertEqual(dragon.slider_activity, 64)
        self.assertEqual(dragon.big_piece_proximity, 4)
        self.assertEqual(dragon.total, 1234)
        bishop = lv1_breakdown(_position("4k4/9/9/9/4B4/9/9/9/4K4 b - 1"), Side.SENTE)
        self.assertEqual(bishop.slider_activity, 64)
        self.assertEqual(bishop.total, 912)

    def test_promoted_minors_are_defenders(self):
        """と金・成銀などの成駒も金・銀系の守り駒として数える。

        守り駒集合から成駒を外す誤りを、安全度と接近の両方で検出する。
        """
        tokin = lv1_breakdown(_position("4k4/9/9/9/9/9/9/4+P4/4K4 b - 1"), Side.SENTE)
        self.assertEqual(tokin.king_safety, 22)
        self.assertEqual(tokin.total, 554)
        pro_silver = lv1_breakdown(
            _position("4k4/9/9/4+S4/9/9/9/9/4K4 b - 1"), Side.SENTE
        )
        self.assertEqual(pro_silver.defender_proximity, 9)
        self.assertEqual(pro_silver.total, 541)

    def test_proximity_distance_boundary(self):
        """接近加点はマンハッタン距離5で1倍、距離6で0になる。

        距離の境界条件と、斜め方向も距離に含める数え方を検出する。
        """
        distance_five = lv1_breakdown(
            _position("4k4/9/9/9/9/4S4/9/9/4K4 b - 1"), Side.SENTE
        )
        self.assertEqual(distance_five.defender_proximity, 3)
        distance_six = lv1_breakdown(
            _position("4k4/9/9/9/9/9/4S4/9/4K4 b - 1"), Side.SENTE
        )
        self.assertEqual(distance_six.defender_proximity, 0)
        diagonal = lv1_breakdown(_position("4k4/9/9/9/5S3/9/9/9/4K4 b - 1"), Side.SENTE)
        self.assertEqual(diagonal.defender_proximity, 3)

    def test_all_defender_types_count_for_safety_and_proximity(self):
        """金・銀系6種すべてが安全度と接近の両方で守り駒になる。

        守り駒集合から成香・成桂などを外す誤りと、部品ごとに数える
        駒種が食い違う誤りを検出する。
        """
        cases = (
            # (５八の駒, 安全度込み合計, ５四の駒, 接近込み合計)
            ("G", 524, "G", 511),
            ("S", 478, "S", 469),
            ("+P", 554, "+P", 541),
            ("+L", 554, "+L", 541),
            ("+N", 554, "+N", 541),
            ("+S", 554, "+S", 541),
        )
        for safety_piece, safety_total, proximity_piece, proximity_total in cases:
            with self.subTest(piece=safety_piece):
                safety = lv1_breakdown(
                    _position(f"4k4/9/9/9/9/9/9/4{safety_piece}4/4K4 b - 1"),
                    Side.SENTE,
                )
                self.assertEqual(safety.king_safety, 22)
                self.assertEqual(safety.total, safety_total)
                proximity = lv1_breakdown(
                    _position(f"4k4/9/9/4{proximity_piece}4/9/9/9/9/4K4 b - 1"),
                    Side.SENTE,
                )
                self.assertEqual(proximity.defender_proximity, 9)
                self.assertEqual(proximity.total, proximity_total)

    def test_enemy_defender_next_to_king_is_not_safety(self):
        """敵の金が玉に隣接しても自玉の安全度には数えない。

        安全度の味方判定を外し、敵の守り駒まで数える誤りを検出する。
        """
        breakdown = lv1_breakdown(
            _position("4k4/9/9/9/9/9/9/4g4/4K4 w - 1"), Side.SENTE
        )
        self.assertEqual(breakdown.king_safety, 0)
        self.assertEqual(breakdown.defender_proximity, -15)
        self.assertEqual(breakdown.total, -517)

    def test_big_piece_proximity_distance_boundary(self):
        """大駒接近も距離5で1倍、距離6で0になる。

        大駒接近だけ境界条件がずれる誤りを検出する。
        """
        distance_five = lv1_breakdown(
            _position("4k4/9/9/9/9/4+B4/9/9/4K4 b - 1"), Side.SENTE
        )
        self.assertEqual(distance_five.big_piece_proximity, 2)
        distance_six = lv1_breakdown(
            _position("4k4/9/9/9/9/9/4+B4/9/4K4 b - 1"), Side.SENTE
        )
        self.assertEqual(distance_six.big_piece_proximity, 0)

    def test_duplicate_king_raises(self):
        """同じ側の玉が2枚ある局面では評価せずValueErrorにする。

        玉の重複を許してどちらか一方で安全度を計算する誤りを検出する。
        """
        position = _position("4k4/9/9/9/9/9/9/9/3KK4 b - 1")
        with self.assertRaisesRegex(ValueError, "玉"):
            lv1_breakdown(position, Side.SENTE)

    def test_breakdown_is_immutable(self):
        """内訳の項目へ代入すると例外になる。

        変更不可と文書化した値が後から書き換えられる誤りを検出する。
        """
        breakdown = lv1_breakdown(create_initial_position(), Side.SENTE)
        with self.assertRaises(FrozenInstanceError):
            breakdown.hand = 1

    def test_complex_position_matches_source_value(self):
        """持ち駒のある複雑局面の合計が出所の値と一致する。

        持ち駒の添字や成駒・接近・利きの複合的な取り違えを検出する。
        期待値は出所プロジェクトのテストで使われている値である。
        """
        sfen = "lns1k4/3ggs3/p2pp4/1r4ppp/1p1S5/3l1PP2/PP+BPPp1P1/3KSR3/LN1GG4 w BNLPn2p 28"
        self.assertEqual(evaluate_lv1(_position(sfen), Side.SENTE), 1709)

    def test_format_breakdown_shows_components_and_total(self):
        """内訳表示に各部品名と合計が含まれる。

        部品名と点数の対応・順序の入れ替えと、末尾改行の付加を検出する。
        """
        position = _position("4k4/9/9/9/9/9/9/4G4/4K4 b P 1")
        text = format_lv1_breakdown(lv1_breakdown(position, Side.SENTE))
        self.assertEqual(
            text,
            "駒位置: 502\n持ち駒: 110\n守り駒接近: 0\n大駒接近: 0\n"
            "大駒の利き: 0\n玉安全度: 22\n合計: 634",
        )


if __name__ == "__main__":
    unittest.main()
