"""駒位置テーブル等の手作り評価（Lv1評価）を部品ごとに計算する。

数値の出所は別プロジェクト shogi-ai-muse
(https://github.com/oki2a24/shogi-ai-muse) の最弱レベル「Lv1」の
手作り評価である。shogi-ai-museはRust製将棋エンジンと強さ実験の
別リポジトリで、Lv1はニューラルネットワークではなく人が設計した
評価関数で局面を数値化する。数値の正本は同リポジトリの
rust/src/evaluate.rs の DEFAULT_WEIGHTS で、Lv1からLv5まで共通の
手作り評価である（取り込み時点は2026-12-13、コミット5bdf047）。
ここではその数値（人が調整した手調整値）をそのまま取り込み、kaname-shogiの盤面表現に合わせて
部品ごとに名前のある関数と定数へ分けて再実装する。

評価値は歩を約100とする単位で、指定した視点側が有利なら正になる。
部品は次の6つである。

- 駒位置: 駒種ごとに「どの位置にいると何点か」を表で持つ。
  左右対称に折り畳み、段は所有者から見た向きで数える
  （相手陣に近い段ほど歩などは高く、自陣側で玉は高い。金は段に
  よらず中央に近い筋ほど高い）。
- 持ち駒: 専用価値で数える。盤上の基本価値より少し高いが、
  敵陣深く進んだ歩（位置価値127〜154点）よりは低くなる。
- 守り駒接近: 金・銀系の駒が敵玉に近いほど小さく加点する。
- 大駒接近: 馬・龍が敵玉に近いほど小さく加点する。
- 大駒の利き: 角・馬は斜め、飛・龍は縦横の滑り方向に利いている
  マス数に加点する。馬・龍が成りで得る王将型の1マス利きは含まない
  （出所の数え方）。
- 玉安全度: 玉の周囲8マスにいる味方の金・銀系の駒に加点する。
"""

from dataclasses import dataclass

from .model import BasicPieceType, PieceType, Position, Side, Square

# 駒位置テーブル。駒種ごとに、所有者から見た段（相手陣側の1段目から
# 自陣側の9段目）×左右対称化した筋（端から中央）の45マス分の値。
# 出所は冒頭のとおり shogi-ai-muse のLv1手調整値。
_PIECE_SQUARE_TABLE: dict[PieceType, tuple[tuple[int, ...], ...]] = {
    PieceType.PAWN: (  # 歩
        (154, 154, 154, 154, 154),
        (145, 145, 145, 145, 145),
        (136, 136, 136, 136, 136),
        (127, 127, 127, 127, 127),
        (118, 118, 118, 118, 118),
        (109, 109, 109, 109, 109),
        (100, 100, 100, 100, 100),
        (100, 100, 100, 100, 100),
        (100, 100, 100, 100, 100),
    ),
    PieceType.LANCE: (  # 香
        (318, 318, 318, 318, 318),
        (315, 315, 315, 315, 315),
        (312, 312, 312, 312, 312),
        (309, 309, 309, 309, 309),
        (306, 306, 306, 306, 306),
        (303, 303, 303, 303, 303),
        (300, 300, 300, 300, 300),
        (300, 300, 300, 300, 300),
        (300, 300, 300, 300, 300),
    ),
    PieceType.KNIGHT: (  # 桂
        (330, 333, 336, 339, 342),
        (328, 331, 334, 337, 340),
        (326, 329, 332, 335, 338),
        (324, 327, 330, 333, 336),
        (322, 325, 328, 331, 334),
        (320, 323, 326, 329, 332),
        (320, 323, 326, 329, 332),
        (320, 323, 326, 329, 332),
        (320, 323, 326, 329, 332),
    ),
    PieceType.SILVER: (  # 銀
        (450, 454, 458, 462, 466),
        (448, 452, 456, 460, 464),
        (446, 450, 454, 458, 462),
        (444, 448, 452, 456, 460),
        (442, 446, 450, 454, 458),
        (440, 444, 448, 452, 456),
        (440, 444, 448, 452, 456),
        (440, 444, 448, 452, 456),
        (440, 444, 448, 452, 456),
    ),
    PieceType.GOLD: (  # 金
        (490, 493, 496, 499, 502),
        (490, 493, 496, 499, 502),
        (490, 493, 496, 499, 502),
        (490, 493, 496, 499, 502),
        (490, 493, 496, 499, 502),
        (490, 493, 496, 499, 502),
        (490, 493, 496, 499, 502),
        (490, 493, 496, 499, 502),
        (490, 493, 496, 499, 502),
    ),
    PieceType.BISHOP: (  # 角
        (820, 825, 830, 835, 840),
        (822, 827, 832, 837, 842),
        (824, 829, 834, 839, 844),
        (826, 831, 836, 841, 846),
        (828, 833, 838, 843, 848),
        (826, 831, 836, 841, 846),
        (824, 829, 834, 839, 844),
        (822, 827, 832, 837, 842),
        (820, 825, 830, 835, 840),
    ),
    PieceType.ROOK: (  # 飛
        (880, 883, 886, 889, 892),
        (880, 883, 886, 889, 892),
        (880, 883, 886, 889, 892),
        (880, 883, 886, 889, 892),
        (880, 883, 886, 889, 892),
        (880, 883, 886, 889, 892),
        (880, 883, 886, 889, 892),
        (880, 883, 886, 889, 892),
        (880, 883, 886, 889, 892),
    ),
    PieceType.PRO_PAWN: (  # と金
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
    ),
    PieceType.PRO_LANCE: (  # 成香
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
    ),
    PieceType.PRO_KNIGHT: (  # 成桂
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
    ),
    PieceType.PRO_SILVER: (  # 成銀
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
        (520, 523, 526, 529, 532),
    ),
    PieceType.HORSE: (  # 馬
        (1050, 1055, 1060, 1065, 1070),
        (1052, 1057, 1062, 1067, 1072),
        (1054, 1059, 1064, 1069, 1074),
        (1056, 1061, 1066, 1071, 1076),
        (1058, 1063, 1068, 1073, 1078),
        (1056, 1061, 1066, 1071, 1076),
        (1054, 1059, 1064, 1069, 1074),
        (1052, 1057, 1062, 1067, 1072),
        (1050, 1055, 1060, 1065, 1070),
    ),
    PieceType.DRAGON: (  # 龍
        (1150, 1154, 1158, 1162, 1166),
        (1150, 1154, 1158, 1162, 1166),
        (1150, 1154, 1158, 1162, 1166),
        (1150, 1154, 1158, 1162, 1166),
        (1150, 1154, 1158, 1162, 1166),
        (1150, 1154, 1158, 1162, 1166),
        (1150, 1154, 1158, 1162, 1166),
        (1150, 1154, 1158, 1162, 1166),
        (1150, 1154, 1158, 1162, 1166),
    ),
    PieceType.KING: (  # 玉
        (-120, -120, -120, -120, -120),
        (-90, -90, -90, -90, -90),
        (-60, -60, -60, -60, -60),
        (-30, -30, -30, -30, -30),
        (0, 0, 0, 0, 0),
        (10, 10, 10, 10, 10),
        (20, 20, 20, 20, 20),
        (30, 30, 30, 30, 30),
        (40, 40, 40, 40, 40),
    ),
}

# 持ち駒の価値。盤上の基本価値より少し高い（深く進んだ歩は例外）。
_HAND_VALUES = {
    BasicPieceType.PAWN: 110,  # 歩
    BasicPieceType.LANCE: 330,  # 香
    BasicPieceType.KNIGHT: 350,  # 桂
    BasicPieceType.SILVER: 470,  # 銀
    BasicPieceType.GOLD: 520,  # 金
    BasicPieceType.BISHOP: 880,  # 角
    BasicPieceType.ROOK: 950,  # 飛
}

# 敵玉への接近1マスあたりの加点（距離6未満のとき (6-距離) 倍する）。
_DEFENDER_PROXIMITY_WEIGHT = 3
_BIG_PIECE_PROXIMITY_WEIGHT = 2
# 大駒の利き1マスあたりの加点。
_SLIDER_ACTIVITY_WEIGHT = 4
# 玉に隣接する味方の守り駒1枚あたりの加点。
_KING_SAFETY_WEIGHT = 22

# 玉の守り駒とみなす駒種（金・銀系。成駒を含む）。
_DEFENDER_TYPES = frozenset(
    {
        PieceType.GOLD,
        PieceType.SILVER,
        PieceType.PRO_PAWN,
        PieceType.PRO_LANCE,
        PieceType.PRO_KNIGHT,
        PieceType.PRO_SILVER,
    }
)

_BISHOP_DIRECTIONS = ((1, 1), (1, -1), (-1, 1), (-1, -1))
_ROOK_DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))


@dataclass(frozen=True)
class Lv1EvaluationBreakdown:
    """Lv1評価の部品ごとの内訳を表す変更不可の値。

    各項目は指定した視点側から見た符号付きの点数で、正が視点側に
    有利である。合計は total で得る。局面そのものは保持しない。

    項目と日本語名の対応: piece_square=駒位置、hand=持ち駒、
    defender_proximity=守り駒接近、big_piece_proximity=大駒接近、
    slider_activity=大駒の利き、king_safety=玉安全度。
    """

    piece_square: int
    hand: int
    defender_proximity: int
    big_piece_proximity: int
    slider_activity: int
    king_safety: int

    @property
    def total(self) -> int:
        """全ての部品を合計した評価値を返す読み取り専用の値。副作用はない。"""
        return (
            self.piece_square
            + self.hand
            + self.defender_proximity
            + self.big_piece_proximity
            + self.slider_activity
            + self.king_safety
        )


def _opponent_side(side: Side) -> Side:
    """sideと反対の先後を返す非公開の値操作。"""
    return Side.GOTE if side == Side.SENTE else Side.SENTE


def _find_king_squares(position: Position) -> dict[Side, Square]:
    """両側の玉を一度走査で見つけ、正確に一枚ずつであることを検証する。"""
    candidates: dict[Side, list[Square]] = {side: [] for side in Side}
    for file in range(1, 10):
        for rank in range(1, 10):
            square = Square(file, rank)
            piece = position.board.piece_at(square)
            if piece is not None and piece.piece_type == PieceType.KING:
                candidates[piece.side].append(square)
    if any(len(candidates[side]) != 1 for side in Side):
        raise ValueError("先手・後手の玉はそれぞれ1枚必要です")
    return {side: candidates[side][0] for side in Side}


def _piece_square_value(piece_type: PieceType, side: Side, square: Square) -> int:
    """盤上の駒1枚の駒位置テーブル値を、所有者視点の向きで返す。

    段は相手陣側を1段目として数える。先手は盤の段そのまま、後手は
    上下を反転する。筋は左右対称に折り畳み、端から中央へ数える。
    """
    owner_rank = square.rank if side == Side.SENTE else 10 - square.rank
    # 筋は1・9筋が端、5筋が中央。端からの距離で折り畳む。
    folded_file = min(square.file, 10 - square.file)
    return _PIECE_SQUARE_TABLE[piece_type][owner_rank - 1][folded_file - 1]


def _slider_activity(
    position: Position, square: Square, directions: tuple[tuple[int, int], ...]
) -> int:
    """駒が指定方向へ利かせているマスの数を返す。

    駒にぶつかるマスまでを数え、その先は数えない。ぶつかった駒が
    味方か相手かは区別しない（取り込み元の数え方に合わせる）。
    """
    count = 0
    for file_delta, rank_delta in directions:
        file = square.file + file_delta
        rank = square.rank + rank_delta
        while 1 <= file <= 9 and 1 <= rank <= 9:
            count += 1
            if position.board.piece_at(Square(file, rank)) is not None:
                break
            file += file_delta
            rank += rank_delta
    return count


def _count_king_defenders(position: Position, king_square: Square, side: Side) -> int:
    """玉の周囲8マスにいる、指定側の金・銀系の駒の数を返す。"""
    count = 0
    for file_delta in (-1, 0, 1):
        for rank_delta in (-1, 0, 1):
            if file_delta == 0 and rank_delta == 0:
                continue
            file = king_square.file + file_delta
            rank = king_square.rank + rank_delta
            if not 1 <= file <= 9 or not 1 <= rank <= 9:
                continue
            piece = position.board.piece_at(Square(file, rank))
            if (
                piece is not None
                and piece.side == side
                and piece.piece_type in _DEFENDER_TYPES
            ):
                count += 1
    return count


def lv1_breakdown(position: Position, perspective: Side) -> Lv1EvaluationBreakdown:
    """局面のLv1評価を部品ごとの内訳で返す読み取り操作。

    引数:
        position: 評価する盤面・手番・先後の持ち駒を持つ局面。変更しない。
        perspective: 正の値を有利とする先手または後手。

    戻り値:
        駒位置・持ち駒・守り駒接近・大駒接近・大駒の利き・玉安全度の
        各部品を、視点側から見た符号付き点数で持つ内訳。

    例外:
        ValueError: 先手または後手の玉が欠けているか、同じ側に複数ある場合。

    副作用:
        局面と持ち駒を変更しない。

    前提条件:
        手番は評価に影響しない。数値の出所と部品の意味はモジュール
        冒頭の説明を参照する。
    """
    kings = _find_king_squares(position)
    totals = {
        "piece_square": 0,
        "hand": 0,
        "defender_proximity": 0,
        "big_piece_proximity": 0,
        "slider_activity": 0,
        "king_safety": 0,
    }

    for file in range(1, 10):
        for rank in range(1, 10):
            square = Square(file, rank)
            piece = position.board.piece_at(square)
            if piece is None:
                continue
            sign = 1 if piece.side == perspective else -1
            totals["piece_square"] += sign * _piece_square_value(
                piece.piece_type, piece.side, square
            )
            if piece.piece_type in (PieceType.BISHOP, PieceType.HORSE):
                totals["slider_activity"] += (
                    sign
                    * _SLIDER_ACTIVITY_WEIGHT
                    * _slider_activity(position, square, _BISHOP_DIRECTIONS)
                )
            elif piece.piece_type in (PieceType.ROOK, PieceType.DRAGON):
                totals["slider_activity"] += (
                    sign
                    * _SLIDER_ACTIVITY_WEIGHT
                    * _slider_activity(position, square, _ROOK_DIRECTIONS)
                )
            enemy_king = kings[_opponent_side(piece.side)]
            distance = abs(file - enemy_king.file) + abs(rank - enemy_king.rank)
            if distance < 6:
                if piece.piece_type in _DEFENDER_TYPES:
                    totals["defender_proximity"] += (
                        sign * _DEFENDER_PROXIMITY_WEIGHT * (6 - distance)
                    )
                elif piece.piece_type in (PieceType.HORSE, PieceType.DRAGON):
                    totals["big_piece_proximity"] += (
                        sign * _BIG_PIECE_PROXIMITY_WEIGHT * (6 - distance)
                    )

    for side, hand in (
        (Side.SENTE, position.sente_hand),
        (Side.GOTE, position.gote_hand),
    ):
        sign = 1 if side == perspective else -1
        totals["hand"] += sign * sum(
            hand.count(piece_type) * value for piece_type, value in _HAND_VALUES.items()
        )
        totals["king_safety"] += (
            sign
            * _KING_SAFETY_WEIGHT
            * _count_king_defenders(position, kings[side], side)
        )

    return Lv1EvaluationBreakdown(**totals)


def evaluate_lv1(position: Position, perspective: Side) -> int:
    """局面のLv1評価の合計を、指定側から見た符号付きで返す。

    戻り値は内訳の合計。引数・例外・前提条件は lv1_breakdown と
    同じで、副作用はない。内訳が不要な呼び出し側向けに、合計だけを
    返す入口として用意する。
    """
    return lv1_breakdown(position, perspective).total


def format_lv1_breakdown(breakdown: Lv1EvaluationBreakdown) -> str:
    """評価の内訳を、学習と振り返りに使う日本語の複数行文字列にする。

    引数:
        breakdown: lv1_breakdown が返した内訳。

    戻り値:
        部品名と点数を1行ずつ並べ、最後に合計を示す文字列。
        末尾に改行は付けない。

    副作用:
        なし。渡された内訳を変更しない。

    前提条件:
        breakdown は Lv1EvaluationBreakdown の値であること（直接作った値でもよい）。
    """
    lines = (
        ("駒位置", breakdown.piece_square),
        ("持ち駒", breakdown.hand),
        ("守り駒接近", breakdown.defender_proximity),
        ("大駒接近", breakdown.big_piece_proximity),
        ("大駒の利き", breakdown.slider_activity),
        ("玉安全度", breakdown.king_safety),
        ("合計", breakdown.total),
    )
    return "\n".join(f"{label}: {value}" for label, value in lines)
