"""駒の移動先候補を求め、移動・駒取りを局面へ適用する。

movegenはmove generation（指し手生成）の略。現段階では歩・金・銀・桂・香・飛車・角と成駒6種の移動先、
空いている到着マスへの盤面移動、相手駒を取って指した側の持ち駒へ加える局面への移動適用、持ち駒を
空マスへ打つ局面への適用を扱う。成功時だけ手番を交代する。王手を検出し、自玉を相手の利きに残す
移動・駒打ちを拒否する。全駒の専用関数を
作る方針はまだ決めず、次の駒を学ぶ際に共有できる処理を検討する。

契約と判断の背景：docs/design/02-pawn-move-candidates.md、
docs/learning/06-pawn-move-candidates.md、docs/design/03-gold-move-candidates.md、
docs/design/04-silver-move-candidates.md、docs/design/05-lance-move-candidates.md、
docs/design/06-rook-move-candidates.md、docs/design/07-bishop-move-candidates.md、
docs/learning/18-knight-move-candidates.md、docs/knowledge/15-knight-move-candidates.md、
docs/design/08-knight-move-candidates.md、docs/design/13-capture-and-hands.md、
docs/design/14-hand-drops.md。
"""

import random
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from enum import Enum, auto
from functools import partial

from .evaluation import (
    _material_balance_after_move,
)
from .evaluation import (
    material_balance as _material_balance,
)
from .model import BasicPieceType, Board, Piece, PieceType, Position, Side, Square
from .move import BoardMove, DropMove, Move
from .search_control import SearchControl, SearchSignal


class MoveSelectionPolicy(Enum):
    """一手選択方式を表す値。通常CLI・USIに公開するかは方式ごとに異なる。"""

    RANDOM = auto()
    MATERIAL = auto()
    TWO_PLY_MATERIAL = auto()
    FOUR_PLY_FULL_WIDTH = auto()
    FOUR_PLY_ALPHA_BETA = auto()
    FOUR_PLY_ALPHA_BETA_Q2 = auto()
    FOUR_PLY_ALPHA_BETA_Q4 = auto()
    FOUR_PLY_ALPHA_BETA_LV1 = auto()
    # 強さ調整の段階。Lv1手作り評価（別プロジェクト shogi-ai-muse
    # https://github.com/oki2a24/shogi-ai-muse の最弱レベル「Lv1」の
    # 手作り評価）のまま、探索深さの上限だけを1・2・3手に下げる。
    ONE_PLY_ALPHA_BETA_LV1 = auto()
    TWO_PLY_ALPHA_BETA_LV1 = auto()
    THREE_PLY_ALPHA_BETA_LV1 = auto()
    # 深さ上限4・Lv1手作り評価のまま、駒取り・成り優先の手の
    # 並び替えだけを加えた方式。AlphaBeta4Lv1との差を測るため、
    # 深さと評価は揃える。
    FOUR_PLY_ALPHA_BETA_LV1_ORDERED = auto()
    # 深さ上限4・Lv1手作り評価・手の並び替えのまま、ヌルムーブ剪定
    # （パス剪定）だけを加えた方式。並び替え方式との差を測るため、
    # 深さと評価と並び替えは揃える。
    FOUR_PLY_ALPHA_BETA_LV1_ORDERED_NMP = auto()
    # 深さ上限4・Lv1手作り評価・手の並び替えのまま、合法手生成の
    # 高速化2件（不可能な駒打ち候補の事前除外、玉位置キャッシュ）を
    # 有効にした方式。AlphaBeta4Lv1Orderedは高速化なしのまま残し、
    # 高速化だけの差を直接対局で測れるようにする。未測定の候補。
    FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST = auto()
    # Fast基盤にA2（深さ3反復では残り深さ2のヌルムーブ剪定を禁止し、
    # 深さ4反復でのみ現行条件）とF（前回反復の応手を根直下で
    # 先頭へ移す並び替え）を加えた候補方式。未測定。
    # 勝ってもヌルムーブ剪定単独の成功とは呼ばず、束ね全体の成果とする。
    FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F = auto()
    # A2+Fの残り深さ2マージンを300から500へ変えた候補方式。
    # 対局判定専用で、USI Difficulty・通常CLIへは公開しない。
    # 勝っても束ね全体の成果とし、配置は判定後の別判断とする。
    FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F_MARGIN500 = auto()
    MATERIAL_ROOK_MOBILITY = auto()
    MATERIAL_KING_SAFETY_MATERIAL_ONLY = auto()
    MATERIAL_KING_SAFETY = auto()
    MATERIAL_UNDEFENDED_PIECE_MATERIAL_ONLY = auto()
    MATERIAL_UNDEFENDED_PIECE = auto()
    MATERIAL_PIECE_THREAT_V0 = auto()
    MATERIAL_PIECE_THREAT_V1 = auto()
    MATERIAL_PIECE_THREAT_VALUE_V1 = auto()
    MCTS = auto()
    MCTS_QUIESCENCE = auto()
    RESEARCH_C_SAFETY_0 = auto()
    RESEARCH_C_SAFETY_1 = auto()
    RESEARCH_C_SAFETY_2 = auto()
    RESEARCH_C_SAFETY_3 = auto()
    RESEARCH_C_SAFETY_4 = auto()
    RESEARCH_C_SAFETY_5 = auto()
    RESEARCH_C_SAFETY_6 = auto()
    RESEARCH_C_SAFETY_7 = auto()
    RESEARCH_C_SAFETY_8 = auto()


_DROP_PIECE_TYPES = (
    BasicPieceType.ROOK,
    BasicPieceType.BISHOP,
    BasicPieceType.GOLD,
    BasicPieceType.SILVER,
    BasicPieceType.KNIGHT,
    BasicPieceType.LANCE,
    BasicPieceType.PAWN,
)

# 盤全体の読み取りで同じ不変座標を何度も生成しない。Squareの筋優先順を保つ。
_BOARD_SQUARES = tuple(
    Square(file, rank) for file in range(1, 10) for rank in range(1, 10)
)

# 合法手生成の高速化2件（不可能な駒打ち候補の事前除外と、玉位置
# キャッシュ参照）の有効・無効。既定は有効で、既存方式と対局進行の
# 共通処理は従来どおり高速化ありで動く。AlphaBeta4Lv1Orderedの探索
# だけが範囲を宣言して無効化し、高速化なしの速度を保つ。
_FAST_MOVEGEN: ContextVar[bool] = ContextVar("kaname_fast_movegen", default=True)


@contextmanager
def fast_movegen_scope(enabled: bool) -> Iterator[None]:
    """合法手生成の高速化をenabledで使う範囲を宣言する操作。

    引数: enabledは高速化2件を使うならTrue、使わないならFalse。
    戻り値: 範囲を表すコンテキストマネージャ。
    副作用: 範囲の中だけ設定を切り替え、抜けるとき（例外時も）
    元の設定へ戻す。局面は変更しない。
    前提・設計理由: 設定は実行文脈ごとに保持するため、並列対局の
    別プロセス・別スレッドへ漏れない。玉位置キャッシュの保持自体は
    Boardが常に行い、無効時は参照せず盤面走査へ戻るだけなので、
    範囲をまたいで局面を使っても古い玉位置を読むことはない。
    """
    token = _FAST_MOVEGEN.set(enabled)
    try:
        yield
    finally:
        _FAST_MOVEGEN.reset(token)


_RAY_DIRECTIONS = (
    (0, -1),
    (1, -1),
    (1, 0),
    (1, 1),
    (0, 1),
    (-1, 1),
    (-1, 0),
    (-1, -1),
)
_KNIGHT_SOURCE_OFFSETS = tuple(
    (file_delta, rank_delta) for file_delta in (-1, 1) for rank_delta in (-2, 2)
) + tuple((file_delta, rank_delta) for file_delta in (-2, 2) for rank_delta in (-1, 1))


def move_piece(board: Board, source: Square, destination: Square) -> None:
    """空いている到着マスへ駒を移し、渡された盤面を変更する。

    引数:
        board: 変更対象の盤面。
        source: 移動元の筋・段を表すSquare。
        destination: 移動先の筋・段を表すSquare。

    戻り値:
        なし（None）。成功時はboardの配置を変更する。

    例外:
        ValueError: 出発マスが空、到着マスに駒がある、または同じマスを
            出発・到着に指定した場合。不正時は盤面を変更しない。

    移動方向や候補生成結果は検証しない。候補生成と盤面変更を別の責務に
    するため、今回はBoard単位の可変操作として設計している。検証をすべて
    先に行い、成功後に出発マスを空にして到着マスへ同じPieceを置く。
    駒取り、手番更新、成り、王手、合法手判定は扱わない。
    """
    if source == destination:
        raise ValueError("出発マスと到着マスは別にしてください")

    piece = board.piece_at(source)
    if piece is None:
        raise ValueError("出発マスに駒がありません")
    if board.piece_at(destination) is not None:
        raise ValueError("到着マスは空にしてください")

    board.set_piece(source, None)
    board.set_piece(destination, piece)


def _move_candidates_for_piece(board: Board, source: Square) -> list[Square]:
    """sourceの駒種に対応する既存の移動先候補を返す非公開の操作。"""
    piece = board.piece_at(source)
    if piece is None:
        raise ValueError("出発マスに駒がありません")
    candidate_functions = {
        PieceType.KING: king_move_candidates,
        PieceType.ROOK: rook_move_candidates,
        PieceType.BISHOP: bishop_move_candidates,
        PieceType.GOLD: gold_move_candidates,
        PieceType.SILVER: silver_move_candidates,
        PieceType.KNIGHT: knight_move_candidates,
        PieceType.LANCE: lance_move_candidates,
        PieceType.PAWN: pawn_move_candidates,
        PieceType.PRO_PAWN: pro_pawn_move_candidates,
        PieceType.PRO_LANCE: pro_lance_move_candidates,
        PieceType.PRO_KNIGHT: pro_knight_move_candidates,
        PieceType.PRO_SILVER: pro_silver_move_candidates,
        PieceType.HORSE: horse_move_candidates,
        PieceType.DRAGON: dragon_move_candidates,
    }
    return candidate_functions[piece.piece_type](board, source)


def _path_to_target_is_clear(board: Board, source: Square, target: Square) -> bool:
    """sourceとtargetの間に遮蔽物がなければTrueを返す非公開操作。

    呼び出し側が同筋・同段・斜めの位置関係を確認してから使う。target自身は
    利きの対象なので占有駒を調べず、中間マスだけを近い順に確認する。
    """
    file_delta = target.file - source.file
    rank_delta = target.rank - source.rank
    file_step = (file_delta > 0) - (file_delta < 0)
    rank_step = (rank_delta > 0) - (rank_delta < 0)
    file = source.file + file_step
    rank = source.rank + rank_step
    while file != target.file or rank != target.rank:
        if board.piece_at(Square(file, rank)) is not None:
            return False
        file += file_step
        rank += rank_step
    return True


def _piece_attacks_target(
    board: Board,
    piece: Piece,
    source: Square,
    target: Square,
    *,
    intervening_squares_are_clear: bool = False,
) -> bool:
    """候補listを作らず、駒種と遮蔽物からsourceのtargetへの利きを調べる。

    利きは合法手やピンを判定しない幾何学的な関係なので、targetの占有だけを
    無視し、中間マスの駒は長距離移動の遮蔽物として調べる。合法手生成は
    `_move_candidates_for_piece`を使い続け、真偽だけを必要とする評価・王手照会で
    14項目dictと全候補listを作らない。

    `intervening_squares_are_clear=True`は、呼出し側がtargetからの8方向rayで
    最初に見つかった駒を渡す場合に限る。そのときだけ途中マスを再走査せず、
    それ以外の呼出しでは既定値Falseのまま盤面から遮蔽を調べる。
    """
    if source == target:
        return False

    file_delta = target.file - source.file
    rank_delta = target.rank - source.rank
    file_distance = abs(file_delta)
    rank_distance = abs(rank_delta)
    forward = -1 if piece.side == Side.SENTE else 1
    piece_type = piece.piece_type

    if piece_type == PieceType.KING:
        return max(file_distance, rank_distance) == 1
    if piece_type == PieceType.PAWN:
        return file_delta == 0 and rank_delta == forward
    if piece_type == PieceType.KNIGHT:
        return file_distance == 1 and rank_delta == 2 * forward
    if piece_type == PieceType.SILVER:
        return (rank_delta == forward and file_distance <= 1) or (
            rank_delta == -forward and file_distance == 1
        )
    if piece_type in (
        PieceType.GOLD,
        PieceType.PRO_PAWN,
        PieceType.PRO_LANCE,
        PieceType.PRO_KNIGHT,
        PieceType.PRO_SILVER,
    ):
        return (
            (rank_delta == forward and file_distance <= 1)
            or (rank_delta == 0 and file_distance == 1)
            or (rank_delta == -forward and file_distance == 0)
        )
    if piece_type == PieceType.LANCE:
        if file_delta != 0 or rank_delta * forward <= 0:
            return False
        return intervening_squares_are_clear or _path_to_target_is_clear(
            board, source, target
        )
    if piece_type == PieceType.BISHOP:
        if file_distance != rank_distance:
            return False
        return intervening_squares_are_clear or _path_to_target_is_clear(
            board, source, target
        )
    if piece_type == PieceType.ROOK:
        if file_delta != 0 and rank_delta != 0:
            return False
        return intervening_squares_are_clear or _path_to_target_is_clear(
            board, source, target
        )
    if piece_type == PieceType.HORSE:
        if file_distance == rank_distance:
            return intervening_squares_are_clear or _path_to_target_is_clear(
                board, source, target
            )
        return file_distance + rank_distance == 1
    if piece_type == PieceType.DRAGON:
        if file_delta == 0 or rank_delta == 0:
            return intervening_squares_are_clear or _path_to_target_is_clear(
                board, source, target
            )
        return file_distance == rank_distance == 1

    # _move_candidates_for_pieceも未定義の駒種をKeyErrorにする。
    raise KeyError(piece_type)


def is_piece_attacking_square(board: Board, source: Square, target: Square) -> bool:
    """指定駒がtargetへ利いているかを返す読み取り操作。

    引数:
        board: 指定駒と対象マスを含む盤面。盤面は変更しない。
        source: 利きの起点となる盤上駒の筋・段。
        target: 利きの有無を調べる筋・段。

    戻り値:
        sourceの駒の候補マスにtargetが含まれる場合はTrue。sourceが空か、sourceと
        targetが同じならFalse。

    副作用:
        なし。盤面を複製・変更せず、target以外の中間マスだけを遮蔽物として読む。

    前提条件:
        board、source、targetが有効な盤面・盤内マスである。手番・合法性・ピンを
        判定せず、既存の候補生成規則による幾何学的な利きを返す。

    対象自身を利きの起点にしない。駒種別ごとの幾何を直接判定し、target上の駒は
    味方・相手ともに利きの対象として数える。長距離駒ではtargetまでの中間マスだけを
    調べるため、盤複製と候補list生成を避けられる。合法手生成は既存候補関数を使う。
    盤面読み取り・直接判定からの例外は呼び出し元へ伝播する。
    """
    piece = board.piece_at(source)
    if piece is None or source == target:
        return False
    return _piece_attacks_target(board, piece, source, target)


def is_square_attacked(board: Board, target: Square, attacking_side: Side) -> bool:
    """指定側の盤上駒がtargetへ利いているかを返す読み取り操作。

    引数:
        board: 利きを調べる盤面。玉の有無は問わない。
        target: 利きの有無を調べる筋・段のマス。
        attacking_side: 利きを調べる駒の所有者。

    戻り値:
        attacking_sideの盤上駒の幾何学的な利きがtargetへ届く場合はTrue。
        玉・手番・持ち駒・合法性は判定に必要としない。

    副作用:
        元の盤面を変更しない。盤面読み取り・直接判定の例外は呼び出し側へ伝える。

    targetから8方向のrayを見て最初の駒だけを調べ、桂馬の飛び越しsourceを別に見る。
    ray上の最初の駒より先はsliderにとって遮られるため、全81マスを走査しない。
    target上の駒は占有条件に使わず、ピン駒を含む幾何学的な利きを返す。候補listや
    盤複製を作らず、source候補も到達可能な位置へ絞ってbool判定する。
    """
    return _is_target_attacked_by_side(board, target, attacking_side)


def _attacked_sides_for_target(board: Board, target: Square) -> tuple[bool, bool]:
    """targetを先手・後手が幾何学的に攻撃しているか、一巡して返す。

    戻り値の先頭は先手、二番目は後手の攻撃を表す。両側を評価するU集計が
    同じtargetへ二度rayをたどらずに済むよう、各方向の最初の駒と桂sourceを
    一回ずつ調べる。候補列挙順や合法性、ピン判定は行わず、盤面は変更しない。
    盤面読み取りと駒の幾何判定が送出する例外は呼出し元へ伝える。
    """
    sente_attacked = False
    gote_attacked = False
    for file_step, rank_step in _RAY_DIRECTIONS:
        file = target.file + file_step
        rank = target.rank + rank_step
        while 1 <= file <= 9 and 1 <= rank <= 9:
            source = _BOARD_SQUARES[(file - 1) * 9 + rank - 1]
            piece = board.piece_at(source)
            if piece is not None:
                if _piece_attacks_target(
                    board,
                    piece,
                    source,
                    target,
                    intervening_squares_are_clear=True,
                ):
                    if piece.side == Side.SENTE:
                        sente_attacked = True
                    else:
                        gote_attacked = True
                    if sente_attacked and gote_attacked:
                        return True, True
                break
            file += file_step
            rank += rank_step

    for file_step, rank_step in _KNIGHT_SOURCE_OFFSETS:
        file = target.file + file_step
        rank = target.rank + rank_step
        if not (1 <= file <= 9 and 1 <= rank <= 9):
            continue
        source = _BOARD_SQUARES[(file - 1) * 9 + rank - 1]
        piece = board.piece_at(source)
        if piece is not None and _piece_attacks_target(board, piece, source, target):
            if piece.side == Side.SENTE:
                sente_attacked = True
            else:
                gote_attacked = True
            if sente_attacked and gote_attacked:
                return True, True
    return sente_attacked, gote_attacked


def _is_target_attacked_by_side(
    board: Board, target: Square, attacking_side: Side
) -> bool:
    """targetに届きうる最寄りray駒と桂sourceだけを調べる内部照会。"""
    for file_step, rank_step in _RAY_DIRECTIONS:
        file = target.file + file_step
        rank = target.rank + rank_step
        while 1 <= file <= 9 and 1 <= rank <= 9:
            source = _BOARD_SQUARES[(file - 1) * 9 + rank - 1]
            piece = board.piece_at(source)
            if piece is not None:
                if piece.side == attacking_side and _piece_attacks_target(
                    board,
                    piece,
                    source,
                    target,
                    intervening_squares_are_clear=True,
                ):
                    return True
                break
            file += file_step
            rank += rank_step

    for file_step, rank_step in _KNIGHT_SOURCE_OFFSETS:
        file = target.file + file_step
        rank = target.rank + rank_step
        if not (1 <= file <= 9 and 1 <= rank <= 9):
            continue
        source = _BOARD_SQUARES[(file - 1) * 9 + rank - 1]
        piece = board.piece_at(source)
        if (
            piece is not None
            and piece.side == attacking_side
            and _piece_attacks_target(board, piece, source, target)
        ):
            return True
    return False


def _opponent_side(side: Side) -> Side:
    """sideと反対の先後を返す非公開の値操作。"""
    return Side.GOTE if side == Side.SENTE else Side.SENTE


def _find_king_square(board: Board, side: Side) -> Square | None:
    """指定側の玉のマスを返し、なければNoneを返す非公開の読み取り操作。

    高速化が有効な範囲では、Boardが配置変更へ追随させて保持している
    玉位置をそのまま返し、盤面全体の走査はしない。王手判定は合法手
    生成の中で繰り返し呼ばれるので、ここでの走査が探索時間の大きな
    部分を占めていた。高速化が無効な範囲（AlphaBeta4Lv1Orderedの
    探索）では、高速化前のとおり筋優先で盤面を走査して探す。
    どちらも同側の玉が複数ある部分局面では最初の玉を返す。
    """
    if _FAST_MOVEGEN.get():
        return board.king_square(side)
    for square in _BOARD_SQUARES:
        if board.piece_at(square) == Piece(PieceType.KING, side):
            return square
    return None


def is_in_check(board: Board, side: Side) -> bool:
    """指定側の玉が相手の駒の幾何学的な利きに入っているかを返す。

    引数:
        board: 王手を調べる盤面。盤面は変更しない。
        side: 玉を調べる先手・後手。

    戻り値:
        指定側の玉が盤上にあり、相手側のいずれかの駒が玉へ幾何学的に利けば
        True。玉がない部分局面、またはどの相手駒からも攻撃されていない場合は
        False。

    玉を見つけた後、玉から見た8方向rayの最初の駒と桂馬sourceだけを直接判定する。
    ray上の最初の駒以遠はsliderを遮るため、他の全駒を盤から読む必要がない。
    ピンや合法性は除外せず、判定だけを行って盤面・手番・持ち駒を変更しない。
    玉がない部分局面をFalseとするのは、候補生成を個別に確認する既存テストとの互換性のため。
    """
    king_square = _find_king_square(board, side)
    if king_square is None:
        return False

    return _is_target_attacked_by_side(board, king_square, _opponent_side(side))


def _is_enemy_camp(side: Side, rank: int) -> bool:
    """rank段がsideから見た相手陣（1〜3段または7〜9段）ならTrueを返す。"""
    return rank <= 3 if side == Side.SENTE else rank >= 7


def _promoted_piece_type(piece_type: PieceType) -> PieceType:
    """成れる基本駒種を盤上の成駒種へ変換する。"""
    promoted = {
        PieceType.PAWN: PieceType.PRO_PAWN,
        PieceType.LANCE: PieceType.PRO_LANCE,
        PieceType.KNIGHT: PieceType.PRO_KNIGHT,
        PieceType.SILVER: PieceType.PRO_SILVER,
        PieceType.BISHOP: PieceType.HORSE,
        PieceType.ROOK: PieceType.DRAGON,
    }
    try:
        return promoted[piece_type]
    except KeyError as error:
        raise ValueError("指定した駒種は成れません") from error


def _can_promote(piece: Piece, source: Square, destination: Square) -> bool:
    """駒と移動元・移動先から、成りを選択できるか判定する。"""
    if piece.is_promoted or piece.piece_type in (PieceType.KING, PieceType.GOLD):
        return False
    return _is_enemy_camp(piece.side, source.rank) or _is_enemy_camp(
        piece.side, destination.rank
    )


def _must_promote(piece: Piece, destination: Square) -> bool:
    """歩・香・桂が到達先で不成にできないか判定する。"""
    last_rank = 1 if piece.side == Side.SENTE else 9
    if piece.piece_type in (PieceType.PAWN, PieceType.LANCE):
        return destination.rank == last_rank
    if piece.piece_type == PieceType.KNIGHT:
        second_last_rank = 2 if piece.side == Side.SENTE else 8
        return destination.rank in (last_rank, second_last_rank)
    return False


def _apply_move_unchecked(
    position: Position, source: Square, destination: Square, *, promote: bool = False
) -> None:
    """自玉の安全確認を除く移動規則を局面へ適用する非公開操作。

    引数:
        position: 変更対象の盤面と手番を持つ可変の局面。
        source: 移動元の筋・段を表すSquare。
        destination: 移動先の筋・段を表すSquare。
        promote: 成りを選択するならTrue。省略時は不成として扱う。

    戻り値:
        なし（None）。成功時だけposition.boardとposition.side_to_moveを変更する。
        駒取りの成功時は、指した側の持ち駒も変更する。

    例外:
        ValueError: 出発駒の所有者と手番が一致しない場合、到着マスが出発駒の
            移動先候補に含まれない場合、相手の玉を取ろうとした場合、または
            成れない駒への成り指定、成りが必要な局面での不成指定、move_pieceが拒否する
            空の出発マス、同一マスの場合。失敗時は盤面、
            手番、先手・後手の持ち駒を変更しない。

    出発駒の所有者と局面の手番を照合し、既存の移動先候補に到着マスが含まれる
    ときだけ局面を変更する。成りは移動元または移動先が相手陣にある場合だけ
    選択でき、歩・香・桂が行き所を失う場合は強制される。成駒は成駒自身の候補を
    用いて移動し、移動後も成駒のまま保持する。到着マスが空なら盤面移動をmove_pieceへ委譲する。
    相手駒なら、出発駒を到着マスへ移し、取られた駒種を指した側の持ち駒へ1枚
    加える。これにより、手番を知らないBoardの配置責務と、対局を一手進める
    Positionの局面責務を分ける。玉は持ち駒にならないため取れない。成功後だけ
    手番を交代する。自玉が相手の利きに残るかは呼び出し側で確認する。
    """
    piece = position.board.piece_at(source)
    if piece is not None and piece.side != position.side_to_move:
        raise ValueError("手番と出発駒の所有者が一致しません")
    if piece is not None and destination not in _move_candidates_for_piece(
        position.board, source
    ):
        raise ValueError("到着マスは出発駒の移動先候補に含まれません")
    if piece is not None:
        if promote and not _can_promote(piece, source, destination):
            raise ValueError("この移動では成れません")
        if not promote and _must_promote(piece, destination):
            raise ValueError("この移動では成りが必要です")

    moving_piece = (
        Piece(_promoted_piece_type(piece.piece_type), piece.side)
        if piece is not None and promote
        else piece
    )

    if piece is None:
        move_piece(position.board, source, destination)
    else:
        target_piece = position.board.piece_at(destination)
        if target_piece is None:
            if moving_piece is piece:
                move_piece(position.board, source, destination)
            else:
                position.board.set_piece(source, None)
                position.board.set_piece(destination, moving_piece)
        else:
            if target_piece.piece_type == PieceType.KING:
                raise ValueError("玉は取れません")
            hand = (
                position.sente_hand
                if position.side_to_move == Side.SENTE
                else position.gote_hand
            )
            hand.add(target_piece.base_piece_type)
            position.board.set_piece(source, None)
            position.board.set_piece(destination, moving_piece)
    if position.side_to_move == Side.SENTE:
        position.side_to_move = Side.GOTE
    else:
        position.side_to_move = Side.SENTE


def _apply_if_king_safe(
    position: Position, apply_unchecked: Callable[[Position], None]
) -> None:
    """複製局面で試し指しし、自玉が安全なら本物へ同じ操作を適用する。"""
    side = position.side_to_move
    trial = position.copy()
    apply_unchecked(trial)
    if is_in_check(trial.board, side):
        raise ValueError("自玉が王手になる手は指せません")
    apply_unchecked(position)


def apply_move(
    position: Position, source: Square, destination: Square, *, promote: bool = False
) -> None:
    """候補内の移動を試し指しし、自玉が安全な場合だけ局面へ適用する。

    引数:
        position: 変更対象の盤面・手番・持ち駒を持つ可変の局面。
        source: 移動元の筋・段を表すSquare。
        destination: 移動先の筋・段を表すSquare。
        promote: 成りを選択するならTrue。省略時は不成として扱う。

    戻り値:
        なし（None）。成功時だけpositionの盤面・持ち駒・手番を変更する。

    例外:
        ValueError: 既存の移動規則に反する場合、または試し指し後に自玉が
            相手の利きに残る場合。失敗時は本物の局面を変更しない。

    既存の成り、駒取り、手番交代などの検証は `_apply_move_unchecked` と同じである。
    成り、駒取り、手番交代などの既存検証に成功した後、独立した複製局面で
    試し指しを行う。指した側の玉が相手の利きに残る場合は `ValueError` とし、
    本物の盤面・持ち駒・手番を変更しない。相手玉への王手は許可するが、
    詰みと打ち歩詰めは検証しない。
    """
    _apply_if_king_safe(
        position,
        lambda trial: _apply_move_unchecked(
            trial, source, destination, promote=promote
        ),
    )


def _has_unpromoted_pawn_on_file(board: Board, side: Side, file: int) -> bool:
    """sideの未成の歩がfile筋にあればTrueを返し、盤面を変更しない。

    引数:
        board: 調べる盤面。内容は変更しない。
        side: 歩の所有者として調べる先手・後手。
        file: 調べる筋。公開操作ではないため、apply_dropからSquare.fileを渡す。

    戻り値:
        指定筋の1段から9段に、指定側の未成の歩が1枚でもあればTrue。なければ
        False。

    PieceType.PAWNだけを未成の歩として扱い、PieceType.PRO_PAWN（と金）は二歩の
    対象から除外する。持ち駒の基本駒種とは異なり、盤上の成り状態を判定する。
    """
    for rank in range(1, 10):
        piece = board.piece_at(Square(file, rank))
        if piece == Piece(PieceType.PAWN, side):
            return True
    return False


def _has_no_legal_destination(
    piece_type: BasicPieceType, side: Side, rank: int
) -> bool:
    """piece_typeをsideがrank段へ打ったとき行き所がなければTrueを返す。

    引数:
        piece_type: 打つ基本駒種を表すデータ。
        side: 打つ先手・後手を表す値。
        rank: 打ち先の段を表す1〜9の整数。公開操作ではないため、apply_dropから
            Square.rankを渡す。

    戻り値:
        歩・香・桂を打った直後に一度も進めない段ならTrue、それ以外ならFalse。

    盤面・持ち駒・手番は変更しない。盤面を読まない判定にすることで、二歩の筋を
    走査する判定と責務を分ける。
    """
    last_rank = 1 if side == Side.SENTE else 9
    if piece_type in (BasicPieceType.PAWN, BasicPieceType.LANCE):
        return rank == last_rank
    if piece_type == BasicPieceType.KNIGHT:
        second_last_rank = 2 if side == Side.SENTE else 8
        return rank in (last_rank, second_last_rank)
    return False


def _apply_drop_unchecked(
    position: Position, piece_type: BasicPieceType, destination: Square
) -> None:
    """自玉の安全確認を除く駒打ち規則を局面へ適用する非公開操作。

    引数:
        position: 変更対象の盤面、手番、双方の持ち駒を持つ可変の局面。
        piece_type: 打つ玉以外の基本駒種を表すデータ。
        destination: 打ち先の筋・段を表すSquare。

    戻り値:
        なし（None）。成功時は手番側の持ち駒を1枚減らし、その側のPieceを
        destinationへ置き、手番を交代する。

    例外:
        ValueError: 玉を指定した場合、手番側が指定駒種を持たない場合、
            destinationが占有されている場合、持ち歩を打つ同じ筋に手番側の
            未成の歩がある場合、または歩・香・桂を行き所のない段へ打つ場合。
            失敗時は盤面、手番、先手・後手の持ち駒を変更しない。

        駒打ちは盤上の出発マスと移動先候補を持たないため、盤上移動のapply_moveと
        分ける。歩を打つときは二歩を検証する。歩・香・桂は行き所のない段への
        打ちも検証する。自玉が相手の利きに残るかは呼び出し側で確認する。
    """
    if piece_type == BasicPieceType.KING:
        raise ValueError("玉は打てません")
    if position.board.piece_at(destination) is not None:
        raise ValueError("到着マスは空にしてください")
    if piece_type == BasicPieceType.PAWN and _has_unpromoted_pawn_on_file(
        position.board, position.side_to_move, destination.file
    ):
        raise ValueError("同じ筋に歩があるため二歩です")
    if _has_no_legal_destination(piece_type, position.side_to_move, destination.rank):
        raise ValueError("行き所のない段へは打てません")

    hand = (
        position.sente_hand
        if position.side_to_move == Side.SENTE
        else position.gote_hand
    )
    hand.remove(piece_type)
    position.board.set_piece(
        destination, Piece(PieceType[piece_type.name], position.side_to_move)
    )
    if position.side_to_move == Side.SENTE:
        position.side_to_move = Side.GOTE
    else:
        position.side_to_move = Side.SENTE


def _apply_drop(
    position: Position,
    piece_type: BasicPieceType,
    destination: Square,
    *,
    check_uchi_fuzume: bool,
) -> None:
    """駒打ちを適用し、必要なら打ち歩詰めを拒否する非公開操作。"""
    _apply_drop_controlled(
        position,
        piece_type,
        destination,
        check_uchi_fuzume=check_uchi_fuzume,
        control=None,
    )


def apply_drop(
    position: Position, piece_type: BasicPieceType, destination: Square
) -> None:
    """持ち駒を試し打ちし、自玉が安全な場合だけ局面へ適用する。

    引数:
        position: 変更対象の盤面・手番・持ち駒を持つ可変の局面。
        piece_type: 打つ玉以外の基本駒種を表すデータ。
        destination: 打ち先の筋・段を表すSquare。

    戻り値:
        なし（None）。成功時だけ指定側の持ち駒、盤面、手番を変更する。

    例外:
        ValueError: 玉、持ち駒不足、占有マス、二歩、行き所のない段、試し打ち後に
            自玉が相手の利きに残る場合、または持ち歩で相手玉へ解除不能な王手を
            かける場合。失敗時は本物の局面を変更しない。

    既存の玉・占有・持ち駒・二歩・行き所のない駒の検証を行った後、独立した
    複製局面で試し打ちする。打った側の玉が相手の利きに残る場合、または持ち歩で
    相手玉へ解除不能な王手をかける場合は `ValueError` とし、本物の盤面・持ち駒・
    手番を変更しない。打ち歩詰めの確認中は非公開操作で再帰を一段止める。
    """
    _apply_drop(position, piece_type, destination, check_uchi_fuzume=True)


def _legal_moves(position: Position, *, check_uchi_fuzume: bool) -> tuple[Move, ...]:
    """指定方針で、手番側の合法手を固定順に列挙する非公開操作。"""
    return _legal_moves_controlled(
        position, check_uchi_fuzume=check_uchi_fuzume, control=None
    ).moves


def _has_legal_move(position: Position, *, check_uchi_fuzume: bool) -> bool:
    """指定方針で、手番側に合法手があるかを返す非公開操作。

    打ち歩詰めの確認中に、公開の `legal_moves` を再帰呼び出ししないための
    内部境界である。通常の有無判定では最初の合法手が見つかった時点で探索を
    終了し、合法手がないときだけ全候補を調べる。
    """
    result = _legal_moves_controlled(
        position,
        check_uchi_fuzume=check_uchi_fuzume,
        control=None,
        _first_only=True,
    )
    return bool(result.moves)


def legal_moves(position: Position) -> tuple[Move, ...]:
    """手番側の全合法手を、固定順の変更不可タプルで返す。

    引数:
        position: 調べる盤面、手番、先手・後手の持ち駒を持つ局面。

    戻り値:
        現在実装済みの規則で適用できる `BoardMove` または `DropMove` のタプル。
        合法手がなければ空タプルを返す。順序は盤上移動、駒打ちの順で、各内部
        順序は出発・打ち先の１一から九九、不成から成り、駒打ちの飛・角・金・
        銀・桂・香・歩で固定する。

    副作用:
        positionの盤面、手番、双方の持ち駒を変更しない。各候補は独立した
        `Position.copy()` へ試し指し・試し打ちして確認する。

    前提条件:
        一覧の各要素は既存の `apply_move` / `apply_drop` で適用できた一手である。
        成り、二歩、行き所のない駒、自玉の安全、打ち歩詰めの規則は既存操作へ
        委譲する。固定順は評価や強さの優先順位ではなく、再現可能なデータ境界を
        作るために定める。
    """
    return _legal_moves(position, check_uchi_fuzume=True)


def choose_weak_move(moves: tuple[Move, ...], rng: random.Random) -> Move | None:
    """合法手一覧から、指定された乱数生成器で一手を選ぶ。

    引数:
        moves: `legal_moves` が返した合法手の変更不可タプル。
        rng: 呼び出し側が用意する `random.Random`。テストでは固定種を渡せる。

    戻り値:
        movesが空でなければ、その中から一様に選んだ一手。空ならNone。

    副作用:
        局面や一手の値は変更しない。抽選のために渡されたrngの状態だけを進める。

    前提条件:
        movesの合法性は `legal_moves` が保証し、ここでは再検証しない。今回の
        弱い選択器は終局・投了・勝敗を決めず、合法手がないことだけをNoneで
        表す。乱数生成器を内部で作らないことで、本番の変化とテストの再現性を
        両立する。
    """
    if not moves:
        return None
    return rng.choice(moves)


def material_balance(position: Position, perspective: Side) -> int:
    """指定側の駒得差を共有評価へ委ねて返す互換操作。

    positionは変更せず、perspective側の非玉駒合計から相手側を引く。
    駒価値の正本はevaluationに置き、従来の呼出入口を維持する。
    """
    return _material_balance(position, perspective)


def _position_after_move(position: Position, move: Move) -> Position:
    """元局面を変更せず独立した複製へ一手を適用する非公開操作。

    合法手を前提とし、盤上移動・駒打ちを既存操作へ委ねる。
    未知の型のTypeErrorと不合法手のValueErrorを呼び出し側へ伝える。
    """
    _, trial = _position_after_move_controlled(position, move, control=None)
    return trial


def _two_ply_score(after_move: Position, perspective: Side) -> tuple[int, int]:
    """一手後から全応手を読み、開始側に最も不利な評価を返す非公開操作。

    after_moveは相手手番、perspectiveは開始側を表す。元局面を変更せず、
    各応手を独立した複製へ適用する。勝ち・通常・負けを組の第一要素で分け、
    駒得差の大きさで勝敗の優先順位が逆転することを防ぐ。
    詰みでない手なしは静的評価。詰みの防御確認より先の駒得探索はしない。
    """
    return _two_ply_score_controlled(after_move, perspective, control=None).score


def _choose_two_ply_material_move(
    position: Position, moves: tuple[Move, ...], rng: random.Random
) -> Move | None:
    """各候補の最悪応手評価を比較し、最高候補だけを一回抽選する非公開操作。

    movesはpositionの合法手を前提とする。空ならNone。開始側視点を固定し、
    position・持ち駒・movesを変更しない。抽選時だけrngの状態を進める。
    """
    if not moves:
        return None
    scored_moves = [
        (
            move,
            _evaluate_candidate(
                position, move, MoveSelectionPolicy.TWO_PLY_MATERIAL, control=None
            ).score,
        )
        for move in moves
    ]
    best_score = max(score for _, score in scored_moves)
    best_moves = tuple(move for move, score in scored_moves if score == best_score)
    return rng.choice(best_moves)


def choose_move(
    position: Position,
    moves: tuple[Move, ...],
    policy: MoveSelectionPolicy,
    rng: random.Random,
) -> Move | None:
    """方針に従い、渡された合法手から一手を選ぶ。

    引数:
        position: 合法手の元になった局面。候補評価では変更しない。
        moves: その局面の合法手を表す変更不可タプル。
        policy: 一様ランダム・一手駒得・二手先読み（駒得）・駒得と飛車可動性の
            一手評価、比較用の玉周辺安全度・未守備駒評価・支えのない被攻撃駒の
            価値評価の一手方式のいずれか。
        rng: 乱数選択を呼び出し側で再現可能にする生成器。

    戻り値:
        空のmovesならNone。RANDOMなら既存選択器の一手、MATERIALなら元の手番から
        見た一手後の駒得差が最大の手。MATERIAL_ROOK_MOBILITYなら一手後の駒得と
        飛車可動性の合成値を開始側視点で評価し、一手詰みを優先する。
        比較用の玉周辺安全度・未守備駒評価方式は、主評価の駒得重み10と対象重み
        0または1で評価し、同じ一手詰み優先の選択器を使う。V0/V1はM/Uの重みを
        10/1に固定し、V重みだけを0/1へ切り替える比較専用方式である。価値V1は
        駒得10・支えのない被攻撃駒の価値合計1・支えあり低価値駒脅威1で評価する。
        TWO_PLY_MATERIALなら相手の全応手後の最悪評価が最大の手。同点最高候補だけから
        一様に抽選する。

    副作用:
        positionとmovesを変更しない。抽選時だけrngの状態を進める。

    前提条件:
        movesはpositionの合法手を渡す。MATERIALは各候補をPosition.copy()へ一度
        適用して局面点を計算し、相手の応手を含む探索をしない。既存選択との互換性
        を保つためRANDOMはchoose_weak_moveへ委譲する。MATERIAL_ROOK_MOBILITYは
        評価関数を差し替えられる既存の一手選択操作へ委譲し、B1の評価部品と
        一手詰み優先を再利用する。玉周辺安全度・未守備駒評価・駒脅威と価値の
        比較用方式も一手詰み優先の一手選択操作へ委譲する。TWO_PLY_MATERIALは
        開始側視点のまま自分一手＋相手一手まで読み、詰みの勝ちを通常駒得より
        高く、詰みの負けを低く扱う。詰みでない手なしは静的駒得で比較する。
        勝ち同士・負け同士は同点とし、詰みまでの距離は比較しない。
    """
    if not moves:
        return None
    if policy == MoveSelectionPolicy.RANDOM:
        return choose_weak_move(moves, rng)
    if policy == MoveSelectionPolicy.TWO_PLY_MATERIAL:
        return _choose_two_ply_material_move(position, moves, rng)
    if policy == MoveSelectionPolicy.MATERIAL_ROOK_MOBILITY:
        from .material_rook_mobility import evaluate_material_rook_mobility
        from .one_ply_selection import choose_one_ply_move

        return choose_one_ply_move(
            position,
            moves,
            rng,
            evaluate=evaluate_material_rook_mobility,
        )
    if policy in (
        MoveSelectionPolicy.MATERIAL_KING_SAFETY_MATERIAL_ONLY,
        MoveSelectionPolicy.MATERIAL_KING_SAFETY,
    ):
        from .material_king_safety import (
            KingSafetyWeights,
            evaluate_material_king_safety,
        )
        from .one_ply_selection import choose_one_ply_move

        safety_weight = (
            0 if policy == MoveSelectionPolicy.MATERIAL_KING_SAFETY_MATERIAL_ONLY else 1
        )
        weights = KingSafetyWeights(material=10, safety=safety_weight)
        return choose_one_ply_move(
            position,
            moves,
            rng,
            evaluate=partial(evaluate_material_king_safety, weights=weights),
        )
    if policy in (
        MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE_MATERIAL_ONLY,
        MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE,
    ):
        from .material_undefended_piece import (
            UndefendedPieceWeights,
            evaluate_material_undefended_piece,
        )
        from .one_ply_selection import choose_one_ply_move

        undefended_weight = (
            0
            if policy == MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE_MATERIAL_ONLY
            else 1
        )
        weights = UndefendedPieceWeights(material=10, undefended=undefended_weight)
        return choose_one_ply_move(
            position,
            moves,
            rng,
            evaluate=partial(evaluate_material_undefended_piece, weights=weights),
        )
    if policy in (
        MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V0,
        MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1,
    ):
        from .material_piece_threat import (
            PieceThreatWeights,
            _evaluate_material_piece_threat_with_material,
            evaluate_material_piece_threat,
        )
        from .one_ply_selection import choose_one_ply_move

        supported_weight = (
            0 if policy == MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V0 else 1
        )
        weights = PieceThreatWeights(
            material=10, undefended=1, supported_threat=supported_weight
        )
        if policy == MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V0:
            return choose_one_ply_move(
                position,
                moves,
                rng,
                evaluate=partial(evaluate_material_piece_threat, weights=weights),
            )

        perspective = position.side_to_move
        base_material = material_balance(position, perspective)

        def evaluate_with_move(after: Position, move: Move, side: Side) -> int:
            material = _material_balance_after_move(
                position, after, move, side, base_material
            )
            return _evaluate_material_piece_threat_with_material(
                after, side, material, weights=weights
            )

        return choose_one_ply_move(
            position,
            moves,
            rng,
            evaluate=partial(evaluate_material_piece_threat, weights=weights),
            evaluate_with_move=evaluate_with_move,
        )
    if policy == MoveSelectionPolicy.MATERIAL_PIECE_THREAT_VALUE_V1:
        from .material_piece_threat_value import (
            PieceThreatValueWeights,
            _evaluate_material_piece_threat_value_with_material,
            evaluate_material_piece_threat_value,
        )
        from .one_ply_selection import choose_one_ply_move

        weights = PieceThreatValueWeights(
            material=10, undefended_value=1, supported_threat=1
        )

        perspective = position.side_to_move
        base_material = material_balance(position, perspective)

        def evaluate_with_move(after: Position, move: Move, side: Side) -> int:
            material = _material_balance_after_move(
                position, after, move, side, base_material
            )
            return _evaluate_material_piece_threat_value_with_material(
                after, side, material, weights=weights
            )

        return choose_one_ply_move(
            position,
            moves,
            rng,
            evaluate=partial(evaluate_material_piece_threat_value, weights=weights),
            evaluate_with_move=evaluate_with_move,
        )
    if policy != MoveSelectionPolicy.MATERIAL:
        raise ValueError("未知の一手選択方針です")

    scored_moves = [
        (move, _evaluate_candidate(position, move, policy, control=None).score)
        for move in moves
    ]

    best_score = max(score for _, score in scored_moves)
    best_moves = tuple(move for move, score in scored_moves if score == best_score)
    return rng.choice(best_moves)


def has_legal_move(position: Position) -> bool:
    """手番側に現在実装済みの規則で指せる手が一つでもあるかを返す。

    引数:
        position: 調べる盤面、手番、先後の持ち駒を持つ局面。

    戻り値:
        手番側の盤上移動または駒打ちを一つでも適用できるならTrue。全候補が
        既存規則で拒否されるならFalse。

    副作用:
        positionの盤面、手番、双方の持ち駒を変更しない。

    手番側の全駒の既存候補を調べ、不成と成りの両方を複製局面へ試し指しする。
    さらに玉以外の全持ち駒種と全81マスを複製局面へ試し打ちする。既存の
    apply_moveとapply_dropに、成り、二歩、行き所のない駒、自玉の安全、打ち歩詰めの
    検証を委ねることで、詰み判定用に同じ規則を重複実装しない。
    """
    return bool(legal_moves(position))


def _is_checkmate(position: Position, *, check_uchi_fuzume: bool) -> bool:
    """指定方針で、手番側が詰みかを返す非公開操作。"""
    return _is_checkmate_controlled(
        position, check_uchi_fuzume=check_uchi_fuzume, control=None
    ).value


def _is_checkmate_for_known_king(
    position: Position, king_square: Square | None
) -> bool:
    """事前に分かっている手番側の玉位置から詰みを調べる。

    引数:
        position: 詰みを調べる局面。合法手を適用した直後の別局面を想定する。
        king_square: 同じ手番側の玉があると事前に確認したマス。Noneなら玉なしを表す。

    戻り値:
        既知の玉が王手を受け、打ち歩詰め規則を含む合法応手がなければTrue。

    副作用:
        positionを変更しない。玉位置が古い場合は公開is_checkmateへfallbackする。

    合法な一手では手番反対側の玉位置は変わらないため、候補ごとの全盤玉探索を
    繰り返さず、既知マスへの直接利き判定を行う。王手でない場合は合法応手探索も
    省略し、王手なら既存のfirst-legal-move判定を再利用する。
    """
    if king_square is None:
        return False

    side = position.side_to_move
    king = position.board.piece_at(king_square)
    if king is None or king.piece_type != PieceType.KING or king.side != side:
        return is_checkmate(position)

    if not _is_target_attacked_by_side(
        position.board, king_square, _opponent_side(side)
    ):
        return False
    return not _has_legal_move(position, check_uchi_fuzume=True)


def is_checkmate(position: Position) -> bool:
    """手番側が王手を受け、合法手がなければ詰みかを返す。

    引数:
        position: 調べる盤面、手番、先後の持ち駒を持つ局面。

    戻り値:
        手番側の玉が盤上にあり王手を受け、現在実装済みの規則で防ぐ手が
        一つもないときTrue。それ以外はFalse。

    副作用:
        positionの盤面、手番、双方の持ち駒を変更しない。

    詰みは防ぎようのない王手なので、王手でない局面を合法手なしだけで詰みには
    しない。玉がない部分局面も、既存のis_in_checkと同じく詰みではないFalseと
    する。打ち歩詰め自体を返り値として判定するのではなく、合法手探索で
    打ち歩詰めとなる駒打ちを除外する。終局規則のうち投了、千日手、持将棋、
    入玉、反則勝敗はこの操作の対象外である。
    """
    return _is_checkmate(position, check_uchi_fuzume=True)


def is_game_over(position: Position) -> bool:
    """今回の範囲で、詰みによって対局が終局かを返す。

    引数:
        position: 調べる盤面、手番、先後の持ち駒を持つ局面。

    戻り値:
        今回唯一扱う終局である詰みならTrue、それ以外ならFalse。

    副作用:
        positionの盤面、手番、双方の持ち駒を変更しない。

    終局という判定を詰みから分けることで、将来に投了や千日手などを扱う場所を
    明確にする。今回の終局範囲は詰みだけなので、is_checkmateの結果を返す。
    """
    return is_checkmate(position)


def king_move_candidates(board: Board, source: Square) -> list[Square]:
    """出発マスの玉について、周囲8方向の移動先候補を返す。

    `PieceType.KING`は玉（王）を表す駒種のデータであり、
    `king_move_candidates`は候補を求める操作である。玉は先後によらず
    同じ8方向へ1マス進む。盤外と自駒のマスを除き、空マスと相手駒の
    マスを固定順で返す。盤面を変更せず、王手や合法手判定は扱わない。

    引数:
        board: 調べる盤面。
        source: 玉（KING）がある出発マス。

    戻り値:
        上、右上、右、右下、下、左下、左、左上の順の新しいリスト。

    例外:
        ValueError: 出発マスが空、または玉以外の場合。
    """
    piece = board.piece_at(source)
    if piece is None or piece.piece_type != PieceType.KING:
        raise ValueError("出発マスには玉を指定してください")
    offsets = ((0, -1), (-1, -1), (-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1))
    candidates = []
    for file_delta, rank_delta in offsets:
        target_file = source.file + file_delta
        target_rank = source.rank + rank_delta
        if not (1 <= target_file <= 9 and 1 <= target_rank <= 9):
            continue
        target = Square(target_file, target_rank)
        occupant = board.piece_at(target)
        if occupant is not None and occupant.side == piece.side:
            continue
        candidates.append(target)
    return candidates


def knight_move_candidates(board: Board, source: Square) -> list[Square]:
    """出発マスの桂馬について、移動先候補を返す。

    `PieceType.KNIGHT`は桂馬を表す駒種のデータであり、
    `knight_move_candidates`はその駒の移動先候補を求める操作である。

    引数:
        board: 調べる盤面。盤面の駒は正しいPieceTypeとSideを持つこと。
        source: 桂馬（KNIGHT）がある出発マス。検証済みのSquareを渡す。

    戻り値:
        右前（筋−1）・左前（筋＋1）の順に、盤内で到達できるマスを並べた
        新しいリスト。先手は段−2、後手は段＋2へ進む。盤外のマスと自駒の
        あるマスは含めず、相手駒のあるマスは含める。途中のマスは調べず、
        桂馬の飛び越しを妨げない。候補がなければ空リストを返す。

    例外:
        ValueError: 出発マスが空、または桂馬以外の場合。
        呼び出しの誤りを通常の候補なしと区別する。

    出発駒のPiece.sideから先後を読み、Position.side_to_moveは参照しないため、
    手番に関係なく先後どちらの桂馬も調べられる。候補計算は盤面を変更せず、
    相手駒も取り除かない。戻り値は呼び出しごとに独立したリストである。
    成桂・成り・行き所のない桂の合法性、駒取り、実際の移動、王手、合法手の
    確定、持ち駒は扱わない。候補順は再現性と読みやすさのためで、指し手の
    優先順位ではない。
    """
    piece = board.piece_at(source)
    if piece is None or piece.piece_type != PieceType.KNIGHT:
        raise ValueError("出発マスには桂馬を指定してください")
    forward = -2 if piece.side == Side.SENTE else 2
    candidates = []
    for file_delta in (-1, 1):
        target_file = source.file + file_delta
        target_rank = source.rank + forward
        if not (1 <= target_file <= 9 and 1 <= target_rank <= 9):
            continue
        target = Square(target_file, target_rank)
        occupant = board.piece_at(target)
        if occupant is not None and occupant.side == piece.side:
            continue
        candidates.append(target)
    return candidates


def bishop_move_candidates(board: Board, source: Square) -> list[Square]:
    """出発マスの角について、斜め4方向の移動先候補を返す。

    引数:
        board: 調べる盤面。駒は正しいPieceTypeとSideを持つこと。
        source: 角（BISHOP）がある出発マス。検証済みのSquareを渡す。

    戻り値:
        右前・左前・右後ろ・左後ろの順に、各方向の近いマスから並べた
        新しいリスト。空マスと最初の相手駒のマスを含み、自駒のマスと
        その先は含めない。候補なしは空リスト。

    例外:
        ValueError: 出発マスが空、または角以外の場合。
        呼び出しの誤りを通常の候補なしと区別する。

    先後は出発マスのPiece.sideから読み、右は筋−1、左は筋＋1とする。
    前は先手なら段−1、後手なら段＋1であり、後ろはその反対である。
    方向ごとに同じ走査を行い、盤外または駒に当たった方向だけを終了する。
    順序は再現性と読みやすさのためで、指し手の優先順位ではない。

    盤面を変更せず、相手駒も取り除かない。手番を持つPositionを受け取らず、
    どちらの角も調べられる。成り・馬・王手は扱わず、合法手の確定ではない。
    飛車との処理共有は、斜め方向の走査を学ぶ今回の範囲では先取りしない。
    """
    piece = board.piece_at(source)
    if piece is None or piece.piece_type != PieceType.BISHOP:
        raise ValueError("出発マスには角を指定してください")

    forward = -1 if piece.side == Side.SENTE else 1
    directions = ((-1, forward), (1, forward), (-1, -forward), (1, -forward))
    candidates = []
    for file_step, rank_step in directions:
        next_file = source.file + file_step
        next_rank = source.rank + rank_step
        while 1 <= next_file <= 9 and 1 <= next_rank <= 9:
            target = Square(next_file, next_rank)
            occupant = board.piece_at(target)
            if occupant is not None and occupant.side == piece.side:
                break
            candidates.append(target)
            if occupant is not None:
                break
            next_file += file_step
            next_rank += rank_step
    return candidates


def rook_move_candidates(board: Board, source: Square) -> list[Square]:
    """出発マスの飛車について、縦横4方向の移動先候補を返す。

    引数:
        board: 調べる盤面。駒は正しいPieceTypeとSideを持つこと。
        source: 飛車（ROOK）がある出発マス。検証済みのSquareを渡す。

    戻り値:
        右・左・前・後ろの順に、各方向の近いマスから並べた新しいリスト。
        空マスと最初の相手駒のマスを含み、自駒のマスとその先は含めない。
        候補なしは空リスト。

    例外:
        ValueError: 出発マスが空、または飛車以外の場合。
        呼び出しの誤りを通常の候補なしと区別する。

    先後は出発マスのPiece.sideから読み、右は筋−1、左は筋＋1とする。
    前は先手なら段−1、後手なら段＋1であり、後ろはその反対である。
    方向ごとに同じ走査を行い、盤外または駒に当たった方向だけを終了する。
    順序は再現性と読みやすさのためで、指し手の優先順位ではない。

    盤面を変更せず、相手駒も取り除かない。手番を持つPositionを受け取らず、
    どちらの飛車も調べられる。成り・王手は扱わず、合法手の確定ではない。
    香との処理共有は、4方向の走査を学ぶ今回の範囲では先取りしない。
    """
    piece = board.piece_at(source)
    if piece is None or piece.piece_type != PieceType.ROOK:
        raise ValueError("出発マスには飛車を指定してください")

    forward = -1 if piece.side == Side.SENTE else 1
    directions = ((-1, 0), (1, 0), (0, forward), (0, -forward))
    candidates = []
    for file_step, rank_step in directions:
        next_file = source.file + file_step
        next_rank = source.rank + rank_step
        while 1 <= next_file <= 9 and 1 <= next_rank <= 9:
            target = Square(next_file, next_rank)
            occupant = board.piece_at(target)
            if occupant is not None and occupant.side == piece.side:
                break
            candidates.append(target)
            if occupant is not None:
                break
            next_file += file_step
            next_rank += rank_step
    return candidates


def lance_move_candidates(board: Board, source: Square) -> list[Square]:
    """出発マスの香について、前方の移動先候補を0〜8個のリストで返す。

    引数:
        board: 調べる盤面。駒は正しいPieceTypeとSideを持つこと。
        source: 香（LANCE）がある出発マス。検証済みのSquareを渡す。

    戻り値:
        同じ筋の前方にあるSquareを、出発点に近い順に並べた新しいリスト。
        自駒の手前または最初の相手駒のマスまでを含む。候補なしは空リスト。
        順序は再現性と読みやすさのためで、強さの優先順位ではない。

    例外:
        ValueError: 出発マスが空、または香以外の場合。
        呼び出しの誤りを通常の候補なしと区別する。

    所有者は盤上のPiece.sideから読み、先手は段−1、後手は段＋1で調べる。
    筋は変えず、段が盤内であることを確かめてからSquareを作る。
    自駒も相手駒も飛び越せないため、駒に当たった時点で繰り返しを止める。
    香の一方向の停止条件を直接読めるよう、飛・角との共有は先取りしない。

    盤面を変更せず、相手駒も取り除かない。手番を持つPositionを受け取らず、
    どちらの香も調べられる。成香・成り・王手は扱わず、合法手の確定ではない。
    最奥段も候補に含み得るが不成を合法と認める意味ではなく、相手の玉の
    マスも含み得るが玉取りを合法と認める意味ではない。
    """
    piece = board.piece_at(source)
    if piece is None or piece.piece_type != PieceType.LANCE:
        raise ValueError("出発マスには香を指定してください")
    forward = -1 if piece.side == Side.SENTE else 1
    candidates = []
    next_rank = source.rank + forward
    while 1 <= next_rank <= 9:
        target = Square(source.file, next_rank)
        occupant = board.piece_at(target)
        if occupant is not None and occupant.side == piece.side:
            break
        candidates.append(target)
        if occupant is not None:
            break
        next_rank += forward
    return candidates


def silver_move_candidates(board: Board, source: Square) -> list[Square]:
    """出発マスの銀について、移動先候補を0〜5個のリストで返す。

    引数:
        board: 調べる盤面。駒は正しいPieceTypeとSideを持つこと。
        source: 銀（SILVER）がある出発マス。検証済みのSquareを渡す。

    戻り値:
        盤外と自駒のマスを除いた、移動先Squareの新しいリスト。
        候補なしは空リスト。前、前方の筋＋1、前方の筋−1、後方の筋＋1、
        後方の筋−1の順で返す。再現性のための順序で、強さの優先順位ではない。

    例外:
        ValueError: 出発マスが空、または銀以外の場合。
        呼び出しの誤りを通常の候補なしと区別する。

    先後は盤上のPiece.sideから読み、先手の前は段−1、後手は段＋1。
    筋・段が盤内かを確認してからSquareを作り、通常の盤外を例外にしない。
    金との方向の違いを読み比べられるよう、専用の短い関数と5方向の表を使う。

    盤面を変更せず、相手駒も取り除かない。手番を持つPositionを受け取らず、
    どちらの銀も調べられる。成銀・成り・王手は扱わず、合法手の確定ではない。
    相手の玉のマスも含み得るが、玉取りを合法とする意味ではない。
    """
    piece = board.piece_at(source)
    if piece is None or piece.piece_type != PieceType.SILVER:
        raise ValueError("出発マスには銀を指定してください")
    forward = -1 if piece.side == Side.SENTE else 1
    offsets = ((0, forward), (1, forward), (-1, forward), (1, -forward), (-1, -forward))
    candidates = []
    for df, dr in offsets:
        next_file, next_rank = source.file + df, source.rank + dr
        if not (1 <= next_file <= 9 and 1 <= next_rank <= 9):
            continue
        target = Square(next_file, next_rank)
        occupant = board.piece_at(target)
        if occupant is not None and occupant.side == piece.side:
            continue
        candidates.append(target)
    return candidates


def gold_move_candidates(board: Board, source: Square) -> list[Square]:
    """出発マスの金について、移動先候補を0〜6個のリストで返す。

    引数:
        board: 調べる盤面。駒は正しいPieceTypeとSideを持つこと。
        source: 金（GOLD）がある出発マス。検証済みのSquareを渡す。

    戻り値:
        盤外と自駒のマスを除いた、移動先Squareの新しいリスト。
        候補なしは空リスト。前、前方の筋＋1、前方の筋−1、横の筋＋1、
        横の筋−1、真後ろの順で返す。順序は指し手の優先順位ではない。

    例外:
        ValueError: 出発マスが空、または金以外の場合。
        呼び出しの誤りを通常の候補なしと区別する。

    先後は盤上のPiece.sideから読み、先手の前は段−1、後手は段＋1。
    筋・段を盤内と確認してからSquareを作り、通常の盤外に例外を使わない。
    6方向を増減の組で表し、同じ除外条件を順に適用する。

    盤面を変更せず、相手駒も取り除かない。手番を持つPositionを受け取らず、
    どちらの金も調べられる。王手などは検証せず、合法手の確定ではない。
    相手の玉のマスも含み得るが、玉取りを合法とする意味ではない。
    金以外の成り駒への対応や全駒の共通化は、必要になった段階で設計する。
    """
    piece = board.piece_at(source)
    if piece is None or piece.piece_type != PieceType.GOLD:
        raise ValueError("出発マスには金を指定してください")
    forward = -1 if piece.side == Side.SENTE else 1
    offsets = (
        (0, forward),
        (1, forward),
        (-1, forward),
        (1, 0),
        (-1, 0),
        (0, -forward),
    )
    candidates = []
    for df, dr in offsets:
        next_file, next_rank = source.file + df, source.rank + dr
        if not (1 <= next_file <= 9 and 1 <= next_rank <= 9):
            continue
        target = Square(next_file, next_rank)
        occupant = board.piece_at(target)
        if occupant is not None and occupant.side == piece.side:
            continue
        candidates.append(target)
    return candidates


def _gold_like_move_candidates(board: Board, source: Square) -> list[Square]:
    """金と同じ6方向を、駒種検証済みの成駒について調べる非公開操作。"""
    piece = board.piece_at(source)
    forward = -1 if piece.side == Side.SENTE else 1
    offsets = (
        (0, forward),
        (1, forward),
        (-1, forward),
        (1, 0),
        (-1, 0),
        (0, -forward),
    )
    candidates = []
    for df, dr in offsets:
        next_file, next_rank = source.file + df, source.rank + dr
        if not (1 <= next_file <= 9 and 1 <= next_rank <= 9):
            continue
        target = Square(next_file, next_rank)
        occupant = board.piece_at(target)
        if occupant is not None and occupant.side == piece.side:
            continue
        candidates.append(target)
    return candidates


def _promoted_minor_candidates(
    board: Board, source: Square, piece_type: PieceType, name: str
) -> list[Square]:
    """指定した金相当の成駒だけを受け付け、候補を返す非公開操作。"""
    piece = board.piece_at(source)
    if piece is None or piece.piece_type != piece_type:
        raise ValueError(f"出発マスには{name}を指定してください")
    return _gold_like_move_candidates(board, source)


def pro_pawn_move_candidates(board: Board, source: Square) -> list[Square]:
    """と金（PRO_PAWN）の金と同じ移動先候補を返す。"""
    return _promoted_minor_candidates(board, source, PieceType.PRO_PAWN, "と金")


def pro_lance_move_candidates(board: Board, source: Square) -> list[Square]:
    """成香（PRO_LANCE）の金と同じ移動先候補を返す。"""
    return _promoted_minor_candidates(board, source, PieceType.PRO_LANCE, "成香")


def pro_knight_move_candidates(board: Board, source: Square) -> list[Square]:
    """成桂（PRO_KNIGHT）の金と同じ移動先候補を返す。"""
    return _promoted_minor_candidates(board, source, PieceType.PRO_KNIGHT, "成桂")


def pro_silver_move_candidates(board: Board, source: Square) -> list[Square]:
    """成銀（PRO_SILVER）の金と同じ移動先候補を返す。"""
    return _promoted_minor_candidates(board, source, PieceType.PRO_SILVER, "成銀")


def pawn_move_candidates(board: Board, source: Square) -> list[Square]:
    """出発マスの歩について、移動先候補を0個または1個のリストで返す。

    引数:
        board: 調べる盤面。正しいPieceTypeとSideを持つ駒が配置されていること。
        source: 歩がある出発マス。検証済みのSquareを渡す。

    戻り値:
        一歩前が盤外または自駒のマスなら新しい空リスト。
        空マスまたは相手駒のマスなら、そのSquareだけを含む新しいリスト。

    例外:
        ValueError: 出発マスが空、または歩（PAWN）以外の場合。
        これは呼び出しの誤りであり、通常の「候補なし」と区別する。

    先後は出発マスのPiece.sideから読む。別引数にして盤上の所有者と
    食い違わせない。手番を持つPositionは受け取らず、どちらの歩も調べられる。
    先手は段−1、後手は段＋1で筋は不変。盤外は計算の通常の結果として
    Square生成前に除外し、Squareの例外を捕捉して候補なしにはしない。

    盤面は変更しない。相手駒があっても取り除かない。成り・王手・手番の
    制約は未検証なので、候補は合法手の確定ではない。相手の玉のマスも
    同じ占有条件で扱うが、玉取りを合法と認める意味ではない。
    """
    piece = board.piece_at(source)
    if piece is None or piece.piece_type != PieceType.PAWN:
        raise ValueError("出発マスには歩を指定してください")

    next_rank = source.rank + (-1 if piece.side == Side.SENTE else 1)
    if not 1 <= next_rank <= 9:
        return []

    target = Square(source.file, next_rank)
    occupant = board.piece_at(target)
    if occupant is not None and occupant.side == piece.side:
        return []
    return [target]


def horse_move_candidates(board: Board, source: Square) -> list[Square]:
    """馬（HORSE）の角の長距離と縦横1マスの候補を返す。"""
    piece = board.piece_at(source)
    if piece is None or piece.piece_type != PieceType.HORSE:
        raise ValueError("出発マスには馬を指定してください")
    forward = -1 if piece.side == Side.SENTE else 1
    directions = ((-1, forward), (1, forward), (-1, -forward), (1, -forward))
    candidates = []
    for file_step, rank_step in directions:
        next_file = source.file + file_step
        next_rank = source.rank + rank_step
        while 1 <= next_file <= 9 and 1 <= next_rank <= 9:
            target = Square(next_file, next_rank)
            occupant = board.piece_at(target)
            if occupant is not None and occupant.side == piece.side:
                break
            candidates.append(target)
            if occupant is not None:
                break
            next_file += file_step
            next_rank += rank_step
    for file_step, rank_step in ((0, forward), (-1, 0), (0, -forward), (1, 0)):
        next_file, next_rank = source.file + file_step, source.rank + rank_step
        if not (1 <= next_file <= 9 and 1 <= next_rank <= 9):
            continue
        target = Square(next_file, next_rank)
        occupant = board.piece_at(target)
        if occupant is None or occupant.side != piece.side:
            candidates.append(target)
    return candidates


def dragon_move_candidates(board: Board, source: Square) -> list[Square]:
    """竜（DRAGON）の飛車の長距離と斜め1マスの候補を返す。"""
    piece = board.piece_at(source)
    if piece is None or piece.piece_type != PieceType.DRAGON:
        raise ValueError("出発マスには竜を指定してください")
    forward = -1 if piece.side == Side.SENTE else 1
    directions = ((-1, 0), (1, 0), (0, forward), (0, -forward))
    candidates = []
    for file_step, rank_step in directions:
        next_file = source.file + file_step
        next_rank = source.rank + rank_step
        while 1 <= next_file <= 9 and 1 <= next_rank <= 9:
            target = Square(next_file, next_rank)
            occupant = board.piece_at(target)
            if occupant is not None and occupant.side == piece.side:
                break
            candidates.append(target)
            if occupant is not None:
                break
            next_file += file_step
            next_rank += rank_step
    for file_step, rank_step in (
        (-1, forward),
        (1, forward),
        (-1, -forward),
        (1, -forward),
    ):
        next_file, next_rank = source.file + file_step, source.rank + rank_step
        if not (1 <= next_file <= 9 and 1 <= next_rank <= 9):
            continue
        target = Square(next_file, next_rank)
        occupant = board.piece_at(target)
        if occupant is None or occupant.side != piece.side:
            candidates.append(target)
    return candidates


@dataclass(frozen=True)
class LegalMovesResult:
    """合法手調査の完了状態と確定手一覧のデータ。"""

    completed: bool
    moves: tuple[Move, ...]


@dataclass(frozen=True)
class HasLegalMoveResult:
    """手あり調査の完了状態と真偽、不明Noneのデータ。"""

    completed: bool
    value: bool | None


@dataclass(frozen=True)
class CheckmateResult:
    """詰み調査の完了状態と真偽、不明Noneのデータ。"""

    completed: bool
    value: bool | None


@dataclass(frozen=True)
class _ApplicationResult:
    """一手適用の完了状態データ。"""

    completed: bool


def _stopped(
    control: SearchControl | None,
    *,
    include_target: bool = False,
    protect_first_legal: bool = False,
) -> bool:
    """停止なしと注入制御の確認を共有する非公開操作。"""
    return (
        control is not None
        and control.check(
            include_target=include_target, protect_first_legal=protect_first_legal
        )
        != SearchSignal.CONTINUE
    )


def _legal_moves_controlled(
    position: Position,
    *,
    check_uchi_fuzume: bool,
    control: SearchControl | None,
    root: bool = False,
    include_target: bool = False,
    protect_first_legal: bool = False,
    _first_only: bool = False,
) -> LegalMovesResult:
    """固定順で確定手を集め、中断は未完了として伝える操作。

    根の最初の手だけ通常停止を保護する。下位合法性確認へ同じ保護を渡すが、
    抑制は保留しない。元局面は変更せず、ValueErrorの違法候補だけ除外する。
    _first_onlyは手あり確認専用で、最初の合法手により必要な調査の完了を表す。
    """
    moves = []

    def interrupted():
        return _stopped(
            control,
            include_target=root or include_target,
            protect_first_legal=(root or protect_first_legal) and not moves,
        )

    for file in range(1, 10):
        for rank in range(1, 10):
            if interrupted():
                return LegalMovesResult(False, tuple(moves))
            source = Square(file, rank)
            piece = position.board.piece_at(source)
            if piece is None or piece.side != position.side_to_move:
                continue
            for destination in _move_candidates_for_piece(position.board, source):
                for promote in (False, True):
                    if interrupted():
                        return LegalMovesResult(False, tuple(moves))
                    try:
                        apply_move(
                            position.copy(), source, destination, promote=promote
                        )
                    except ValueError:
                        continue
                    if interrupted():
                        return LegalMovesResult(False, tuple(moves))
                    moves.append(BoardMove(source, destination, promote))
                    if _first_only:
                        return LegalMovesResult(True, tuple(moves))

    hand = (
        position.sente_hand
        if position.side_to_move == Side.SENTE
        else position.gote_hand
    )
    for piece_type in _DROP_PIECE_TYPES:
        for file in range(1, 10):
            for rank in range(1, 10):
                if interrupted():
                    return LegalMovesResult(False, tuple(moves))
                destination = Square(file, rank)
                # 持ち駒なし・占有・二歩・行き所なしは、局面をコピーして
                # 試す前に分かる不可能な駒打ちである。高速化が有効な
                # 範囲では候補の走査順と停止確認の位置を保ったまま
                # 事前に除外し、コピーと適用だけを省く。高速化が無効な
                # 範囲（AlphaBeta4Lv1Orderedの探索）では、高速化前の
                # とおり全候補をコピーして試す。
                if _FAST_MOVEGEN.get() and (
                    hand.count(piece_type) == 0
                    or position.board.piece_at(destination) is not None
                    or (
                        piece_type == BasicPieceType.PAWN
                        and _has_unpromoted_pawn_on_file(
                            position.board, position.side_to_move, file
                        )
                    )
                    or _has_no_legal_destination(
                        piece_type, position.side_to_move, rank
                    )
                ):
                    continue
                try:
                    result = _apply_drop_controlled(
                        position.copy(),
                        piece_type,
                        destination,
                        check_uchi_fuzume=check_uchi_fuzume,
                        control=control,
                        protect_first_legal=(root or protect_first_legal) and not moves,
                    )
                except ValueError:
                    continue
                if not result.completed or interrupted():
                    return LegalMovesResult(False, tuple(moves))
                moves.append(DropMove(piece_type, destination))
                if _first_only:
                    return LegalMovesResult(True, tuple(moves))
    return LegalMovesResult(True, tuple(moves))


def _has_legal_move_controlled(
    position: Position,
    *,
    check_uchi_fuzume: bool,
    control: SearchControl | None,
    protect_first_legal: bool = False,
) -> HasLegalMoveResult:
    """全調査の真偽と中断の不明を分ける。局面は変更しない。"""
    result = _legal_moves_controlled(
        position,
        check_uchi_fuzume=check_uchi_fuzume,
        control=control,
        protect_first_legal=protect_first_legal,
        _first_only=True,
    )
    return HasLegalMoveResult(
        result.completed, bool(result.moves) if result.completed else None
    )


def _is_checkmate_controlled(
    position: Position,
    *,
    check_uchi_fuzume: bool,
    control: SearchControl | None,
    protect_first_legal: bool = False,
) -> CheckmateResult:
    """王手でなければ確定False、防御調査中断は不明として返す操作。"""
    side = position.side_to_move
    if _find_king_square(position.board, side) is None or not is_in_check(
        position.board, side
    ):
        return CheckmateResult(True, False)
    if control is None:
        return CheckmateResult(
            True, not _has_legal_move(position, check_uchi_fuzume=check_uchi_fuzume)
        )
    result = _has_legal_move_controlled(
        position,
        check_uchi_fuzume=check_uchi_fuzume,
        control=control,
        protect_first_legal=protect_first_legal,
    )
    return CheckmateResult(
        result.completed, not result.value if result.completed else None
    )


def _apply_drop_controlled(
    position: Position,
    piece_type: BasicPieceType,
    destination: Square,
    *,
    check_uchi_fuzume: bool,
    control: SearchControl | None,
    protect_first_legal: bool = False,
) -> _ApplicationResult:
    """試し打ちと打ち歩詰め確認が完了した場合だけ元局面を変更する操作。

    中断は未完了で元局面不変。違法手は従来どおりValueErrorとする。
    """

    def interrupted():
        return _stopped(control, protect_first_legal=protect_first_legal)

    if interrupted():
        return _ApplicationResult(False)
    side = position.side_to_move
    trial = position.copy()
    _apply_drop_unchecked(trial, piece_type, destination)
    if interrupted():
        return _ApplicationResult(False)
    if is_in_check(trial.board, side):
        raise ValueError("自玉が王手になる手は指せません")
    if check_uchi_fuzume and piece_type == BasicPieceType.PAWN:
        if control is None:
            mate = CheckmateResult(True, _is_checkmate(trial, check_uchi_fuzume=False))
        else:
            mate = _is_checkmate_controlled(
                trial,
                check_uchi_fuzume=False,
                control=control,
                protect_first_legal=protect_first_legal,
            )
        if not mate.completed or interrupted():
            return _ApplicationResult(False)
        if mate.value:
            raise ValueError("打ち歩詰めはできません")
    if interrupted():
        return _ApplicationResult(False)
    _apply_drop_unchecked(position, piece_type, destination)
    return _ApplicationResult(True)


def _position_after_move_controlled(
    position: Position,
    move: Move,
    *,
    control: SearchControl | None,
) -> tuple[_ApplicationResult, Position | None]:
    """独立複製へ適用する操作。中断時は部分局面を渡さず元局面を保存する。

    未知型TypeError、違法ValueError、故障はそのまま呼出し側へ伝える。
    """
    if not isinstance(move, (BoardMove, DropMove)):
        raise TypeError("対応していない一手の型です")
    if _stopped(control):
        return _ApplicationResult(False), None
    trial = position.copy()
    if isinstance(move, BoardMove):
        apply_move(trial, move.source, move.destination, promote=move.promote)
    elif control is None:
        apply_drop(trial, move.piece_type, move.destination)
    else:
        result = _apply_drop_controlled(
            trial,
            move.piece_type,
            move.destination,
            check_uchi_fuzume=True,
            control=control,
        )
        if not result.completed:
            return result, None
    if _stopped(control):
        return _ApplicationResult(False), None
    return _ApplicationResult(True), trial


@dataclass(frozen=True)
class CandidateEvaluation:
    """候補評価の完了状態と比較点、不明Noneのデータ。"""

    completed: bool
    score: tuple[int, int] | None


def _two_ply_score_controlled(
    after_move: Position,
    perspective: Side,
    *,
    control: SearchControl | None,
) -> CandidateEvaluation:
    """全応手の最悪点を求める操作。目標は無視し上限/要求の中断は点を渡さない。"""

    def mate(current):
        return (
            CheckmateResult(True, is_checkmate(current))
            if control is None
            else _is_checkmate_controlled(
                current, check_uchi_fuzume=True, control=control
            )
        )

    if _stopped(control):
        return CandidateEvaluation(False, None)
    result = mate(after_move)
    if not result.completed or _stopped(control):
        return CandidateEvaluation(False, None)
    if result.value:
        return CandidateEvaluation(True, (1, 0))
    replies = (
        LegalMovesResult(True, legal_moves(after_move))
        if control is None
        else _legal_moves_controlled(
            after_move, check_uchi_fuzume=True, control=control
        )
    )
    if not replies.completed or _stopped(control):
        return CandidateEvaluation(False, None)
    scores = []
    if not replies.moves:
        score = (0, material_balance(after_move, perspective))
    else:
        for reply in replies.moves:
            if _stopped(control):
                return CandidateEvaluation(False, None)
            if control is None:
                applied, leaf = (
                    _ApplicationResult(True),
                    _position_after_move(after_move, reply),
                )
            else:
                applied, leaf = _position_after_move_controlled(
                    after_move, reply, control=control
                )
            if not applied.completed or _stopped(control):
                return CandidateEvaluation(False, None)
            result = mate(leaf)
            if not result.completed or _stopped(control):
                return CandidateEvaluation(False, None)
            score = (
                (-1, 0) if result.value else (0, material_balance(leaf, perspective))
            )
            if _stopped(control):
                return CandidateEvaluation(False, None)
            scores.append(score)
        score = min(scores)
    if _stopped(control):
        return CandidateEvaluation(False, None)
    return CandidateEvaluation(True, score)


def _evaluate_candidate(
    position: Position,
    move: Move,
    policy: MoveSelectionPolicy,
    *,
    control: SearchControl | None,
) -> CandidateEvaluation:
    """一候補の適用から採点復帰後確認までを評価完了単位にする操作。

    元局面不変。RANDOM/未知方針はValueError、適用/採点の故障を中断へ変換しない。
    停止なしの従来評価も同じ処理を使う。目標は候補開始側だけが確認する。
    """
    if policy not in (
        MoveSelectionPolicy.MATERIAL,
        MoveSelectionPolicy.TWO_PLY_MATERIAL,
        MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE,
        MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1,
        MoveSelectionPolicy.MATERIAL_PIECE_THREAT_VALUE_V1,
    ):
        raise ValueError("候補評価に対応していない方針です")
    if control is None:
        applied, after = _ApplicationResult(True), _position_after_move(position, move)
    else:
        applied, after = _position_after_move_controlled(
            position, move, control=control
        )
    if not applied.completed or _stopped(control):
        return CandidateEvaluation(False, None)
    if policy in (
        MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE,
        MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1,
        MoveSelectionPolicy.MATERIAL_PIECE_THREAT_VALUE_V1,
    ):
        mate = (
            CheckmateResult(True, is_checkmate(after))
            if control is None
            else _is_checkmate_controlled(
                after, check_uchi_fuzume=True, control=control
            )
        )
        if not mate.completed or _stopped(control):
            return CandidateEvaluation(False, None)
        if mate.value:
            return CandidateEvaluation(True, (1, 0))
        if policy == MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE:
            from .material_undefended_piece import evaluate_material_undefended_piece

            normal_score = evaluate_material_undefended_piece(
                after, position.side_to_move
            )
        elif policy == MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1:
            from .material_piece_threat import (
                PieceThreatWeights,
                evaluate_material_piece_threat,
            )

            normal_score = evaluate_material_piece_threat(
                after,
                position.side_to_move,
                weights=PieceThreatWeights(
                    material=10, undefended=1, supported_threat=1
                ),
            )
        else:
            from .material_piece_threat_value import (
                PieceThreatValueWeights,
                evaluate_material_piece_threat_value,
            )

            normal_score = evaluate_material_piece_threat_value(
                after,
                position.side_to_move,
                weights=PieceThreatValueWeights(
                    material=10, undefended_value=1, supported_threat=1
                ),
            )
        score = (0, normal_score)
    elif policy == MoveSelectionPolicy.MATERIAL:
        score = (0, material_balance(after, position.side_to_move))
    elif control is None:
        score = _two_ply_score(after, position.side_to_move)
    else:
        result = _two_ply_score_controlled(
            after, position.side_to_move, control=control
        )
        if not result.completed:
            return result
        score = result.score
    if _stopped(control):
        return CandidateEvaluation(False, None)
    return CandidateEvaluation(True, score)


class SearchCompletion(Enum):
    """全完了・通常中断・応答抑制の最終状態データ。"""

    COMPLETE = auto()
    INTERRUPTED = auto()
    SUPPRESSED = auto()


@dataclass(frozen=True)
class SearchResult:
    """探索の最終状態と応答候補の一手データ。"""

    completion: SearchCompletion
    move: Move | None


def search_move(
    position: Position,
    policy: MoveSelectionPolicy,
    rng: random.Random,
    control: SearchControl,
) -> SearchResult:
    """根の合法手調査から、完了候補または予備手を選ぶ操作。

    引数:
        position: 探索開始局面。盤面・両持駒・手番を変更しない。
        policy: RANDOM/一手駒得/二手駒得/10M+U枚数+V1/10M+U価値合計+V1の方針データ。
            V0は比較専用。
        rng: 全完了ランダムまたは完了最高同点の一回抽選に使う生成器。
        control: 読取り原点と予算を持つ一探索専用制御。
    戻り値:
        COMPLETEは全調査完了（Noneだけが合法手なし）、INTERRUPTEDは合法手必須、
        SUPPRESSEDはNoneで応答を抑制する。抑制を投了と解釈しないこと。
    副作用:
        抽選時だけrngを進め、入出力・スレッド生成・待機は行わない。
    前提条件・設計理由:
        通常停止は根の最初の合法手確保まで保留する。目標は新候補開始を止め、
        上限/要求は確認点で中断する。完了前の仮点は使わず、完了候補0なら予備手。
        例外を正常停止へ変換しない。結果返却とUSI送信は原子的でないため、
        後続の送信担当が共通Lock下で再び抑制を確認する必要がある。
    """
    if policy not in (
        MoveSelectionPolicy.RANDOM,
        MoveSelectionPolicy.MATERIAL,
        MoveSelectionPolicy.TWO_PLY_MATERIAL,
        MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE,
        MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1,
        MoveSelectionPolicy.MATERIAL_PIECE_THREAT_VALUE_V1,
    ):
        raise ValueError("未知の一手選択方針です")
    generated = _legal_moves_controlled(
        position, check_uchi_fuzume=True, control=control, root=True
    )
    if control.check() == SearchSignal.SUPPRESS:
        return SearchResult(SearchCompletion.SUPPRESSED, None)
    if not generated.completed:
        return SearchResult(SearchCompletion.INTERRUPTED, generated.moves[0])
    if not generated.moves:
        return SearchResult(SearchCompletion.COMPLETE, None)
    fallback = generated.moves[0]
    if policy == MoveSelectionPolicy.RANDOM:
        signal = control.check(include_target=True)
        if signal == SearchSignal.SUPPRESS:
            return SearchResult(SearchCompletion.SUPPRESSED, None)
        if signal == SearchSignal.STOP:
            return SearchResult(SearchCompletion.INTERRUPTED, fallback)
        return SearchResult(SearchCompletion.COMPLETE, rng.choice(generated.moves))
    scored_moves = []
    completion = SearchCompletion.COMPLETE
    for move in generated.moves:
        if control.check(include_target=True) != SearchSignal.CONTINUE:
            completion = SearchCompletion.INTERRUPTED
            break
        evaluated = _evaluate_candidate(position, move, policy, control=control)
        if not evaluated.completed:
            completion = SearchCompletion.INTERRUPTED
            break
        scored_moves.append((move, evaluated.score))
    if control.check() == SearchSignal.SUPPRESS:
        return SearchResult(SearchCompletion.SUPPRESSED, None)
    if not scored_moves:
        return SearchResult(SearchCompletion.INTERRUPTED, fallback)
    best_score = max(score for _, score in scored_moves)
    best_moves = tuple(move for move, score in scored_moves if score == best_score)
    if control.check() == SearchSignal.SUPPRESS:
        return SearchResult(SearchCompletion.SUPPRESSED, None)
    return SearchResult(completion, rng.choice(best_moves))


def position_after_move(position: Position, move: Move) -> Position:
    """合法手を独立複製へ適用した局面を返す公開操作。

    引数は元のpositionと、その局面の合法手move。元局面と別枝を変更せず、
    新しいPositionを返す。未知の手の型はTypeError、不合法手はValueError。
    既存の停止なし適用へ委譲し、新探索と従来方式で規則を重複実装しない。
    """
    return _position_after_move(position, move)


def legal_moves_controlled(
    position: Position,
    *,
    control: SearchControl,
    include_target: bool = False,
    protect_first_legal: bool = False,
) -> LegalMovesResult:
    """停止可能な全合法手調査を返す操作。元局面を変更しない。

    controlは同じ探索の制御。目標適用と最初の合法手までの保護は独立指定。
    打ち歩詰めまで確認し、未完了一覧を手なし確定と扱わない。故障は伝播する。
    """
    return _legal_moves_controlled(
        position,
        check_uchi_fuzume=True,
        control=control,
        include_target=include_target,
        protect_first_legal=protect_first_legal,
    )


def first_legal_move_controlled(
    position: Position,
    *,
    control: SearchControl,
    protect_first_legal: bool = False,
) -> LegalMovesResult:
    """最初の合法手だけを取得する操作。完了時の一覧は0または1件。

    controlと保護指定を下位の打ち歩詰め確認にも渡す。目標は適用しない。
    元局面を変更せず、空の未完了結果と手なし確定を区別する。故障は伝播する。
    """
    return _legal_moves_controlled(
        position,
        check_uchi_fuzume=True,
        control=control,
        protect_first_legal=protect_first_legal,
        _first_only=True,
    )


@dataclass(frozen=True)
class MoveApplicationResult:
    """適用完了状態と次局面を持つ不変データ。

    completedがTrueならPosition、FalseならNoneだけ許可し、違反はValueError。
    構築に副作用なし。次局面の独立性は適用操作側の前提とする。
    """

    completed: bool
    position: Position | None

    def __post_init__(self) -> None:
        if type(self.completed) is not bool or (
            not isinstance(self.position, Position)
            if self.completed
            else self.position is not None
        ):
            raise ValueError("適用の完了状態と次局面の組合せが不正です")


def position_after_move_controlled(
    position: Position,
    move: Move,
    *,
    control: SearchControl,
) -> MoveApplicationResult:
    """独立局面への適用を既存処理へ委譲し、公開データで返す操作。

    controlは同じ探索の制御。元盤面・両持駒・手番を変えず、完了時だけ
    独立局面を返す。中断はNone。未知手TypeError・違法手ValueError・故障は伝播。
    """
    applied, after = _position_after_move_controlled(position, move, control=control)
    return MoveApplicationResult(applied.completed, after)
