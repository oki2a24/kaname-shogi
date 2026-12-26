"""既存の将棋ルールと、局面非依存の探索を接続する。"""

from dataclasses import replace

from ..evaluation import material_balance, piece_reference_value
from ..lv1_evaluation import evaluate_lv1
from ..model import PieceType, Position, Side
from ..move import BoardMove, Move
from ..movegen import (
    fast_movegen_scope,
    has_legal_move,
    first_legal_move_controlled,
    is_in_check,
    legal_moves,
    legal_moves_controlled,
    position_after_move,
    position_after_move_controlled,
)
from ..search_control import SearchControl, SearchSignal
from .contracts import (
    AdvancedNode,
    ControlledSearchOperations,
    NodeInspection,
    PreparedRoot,
    SearchOperations,
)
from .diagnostics import SearchCounters
from .quiescence import search as quiescence_search
from .result import QuiescenceLimit, Score, SearchInterrupted

# 玉を取る手の優先度。玉には参考価値が定義されていないため、
# どの駒取りよりも先に読む大きな値として扱う。
_KING_CAPTURE_VALUE = 1_000_000


def _ordering_value(piece_type: PieceType) -> int:
    """並び替え用の駒価値を返す。玉は参考価値表を引かず大きな値にする。"""
    if piece_type is PieceType.KING:
        return _KING_CAPTURE_VALUE
    return piece_reference_value(piece_type)


def order_moves(position: Position, moves: tuple[Move, ...]) -> tuple[Move, ...]:
    """合法手を、良い手が先に読まれる順へ並び替えて返す操作。

    引数:
        position: 手を指す前の局面。変更しない。
        moves: 同局面の合法手列（生成順）。

    戻り値:
        入力と同じ手の集合を並び替えた列。優先順は、駒取りの手
        （取る駒の価値が高い順、同価値なら取る側の駒の価値が低い順、
        同点なら成る手が先）、駒を取らない成りの手、その他の手
        （静かな盤上移動と駒打ち）の順である。同点は入力の相対順を保つ。

    副作用:
        なし。局面と入力列を変更しない。

    前提条件・設計理由:
        movesはpositionの合法手であること。合法手生成の固定順は
        データ境界として変えず、探索の都合である並び替えはこの
        アダプタ側に置く。αβ探索では良い手を先に読むほど枝刈りが
        効くため、駒取りと成りを優先する。王手優先・killer・
        history・SEEは第一版に入れず、守られた駒を取る手の
        過大優先は既知の粗さとして受け入れる。玉を取る手は
        参考価値が未定義のため最優先として扱う。
    """

    def key(move: Move) -> tuple[int, int, int, int]:
        if isinstance(move, BoardMove):
            captured = position.board.piece_at(move.destination)
            if captured is not None:
                attacker = position.board.piece_at(move.source)
                attacker_value = (
                    _ordering_value(attacker.piece_type) if attacker is not None else 0
                )
                return (
                    0,
                    -_ordering_value(captured.piece_type),
                    attacker_value,
                    0 if move.promote else 1,
                )
            if move.promote:
                return (1, 0, 0, 0)
        return (2, 0, 0, 0)

    return tuple(sorted(moves, key=key))


def make_operations(
    perspective: Side,
    *,
    evaluation: str = "material",
    move_ordering: bool = False,
    fast_movegen: bool = True,
    leaf_legal_check: bool = False,
) -> SearchOperations[Position, Move]:
    """開始側perspectiveに視点を固定した将棋用操作セットを返す。

    引数:
        perspective: 静的評価を固定する開始側。
        evaluation: 末端評価の種類。"material"は従来の駒得評価、
            "lv1"は駒位置テーブル等の手作り評価（Lv1評価。数値の出所は
            別プロジェクト shogi-ai-muse https://github.com/oki2a24/shogi-ai-muse
            の最弱レベル「Lv1」で、詳細はlv1_evaluationモジュールを参照）。
        move_ordering: Trueなら合法手をorder_movesで並び替えて探索へ渡す。
            既定Falseでは生成順のままで、既存方式の挙動を変えない。
            既定Falseでは既存方式の挙動を変えない。
        fast_movegen: 合法手生成の高速化2件（不可能な駒打ち候補の
            事前除外、玉位置キャッシュ参照）を使うかどうか。既定Trueは
            従来の速度で、FalseはAlphaBeta4Lv1Orderedの高速化なしの
            速度に戻す。選ぶ手と評価値はどちらでも変わらない。
        leaf_legal_check: 葉（残り深さ0、根でない）では合法手を
            全列挙せず、合法手が1手あるかだけを調べるかどうか。
            終端判定だけが要る葉では答えが変わらない等価高速化で、
            既定Falseは従来どおり全列挙する。

    局面は引数として受け取り、元局面を変更しない。合法手生成と王手確認は
    既存規則へ委譲し、非終端の合法手を再利用する。履歴による終局は扱わない。
    各操作の例外は伝播し、探索時間制御や入出力を行わない。
    """
    evaluation = _validate_evaluation(evaluation)

    def evaluate(position: Position) -> Score:
        return _evaluate(position, perspective, evaluation)

    def inspect(position: Position) -> NodeInspection[Move]:
        with fast_movegen_scope(fast_movegen):
            moves = legal_moves(position)
            if move_ordering:
                moves = order_moves(position, moves)
            return _inspection(position, moves, perspective, evaluation)

    def advance(position: Position, move: Move) -> Position:
        with fast_movegen_scope(fast_movegen):
            return position_after_move(position, move)

    def inspect_leaf(position: Position) -> NodeInspection[Move]:
        # 葉では終局かどうかだけが要る。合法手があれば手一覧は使われ
        # ないため、空でないことだけを示す調査結果を返す。
        with fast_movegen_scope(fast_movegen):
            if has_legal_move(position):
                return NodeInspection(
                    (), position.side_to_move == perspective, None
                )
            return _inspection(position, (), perspective, evaluation)

    return SearchOperations(
        inspect,
        advance,
        evaluate,
        inspect_leaf=inspect_leaf if leaf_legal_check else None,
    )


def _validate_evaluation(evaluation: str) -> str:
    """評価名を検証してそのまま返す。未知の名前は構築時に拒否する。"""
    if evaluation not in ("material", "lv1"):
        raise ValueError("未知の評価名です")
    return evaluation


def _evaluate(position: Position, perspective: Side, evaluation: str) -> Score:
    """旧・制御付き操作に共通の開始側固定の静的評価。"""
    if evaluation == "lv1":
        return 0, evaluate_lv1(position, perspective)
    return 0, material_balance(position, perspective)


def _inspection(
    position: Position, moves: tuple[Move, ...], perspective: Side, evaluation: str
) -> NodeInspection[Move]:
    """生成済みの手から開始側の役割と終端値を共通に決める。"""
    maximizing = position.side_to_move == perspective
    if moves:
        return NodeInspection(moves, maximizing, None)
    score = (
        (-1 if maximizing else 1, 0)
        if is_in_check(position.board, position.side_to_move)
        else _evaluate(position, perspective, evaluation)
    )
    return NodeInspection((), maximizing, score)


def _interrupted(control: SearchControl) -> SearchInterrupted:
    """将棋処理の未完了を保持し、後から来た抑制を優先する。"""
    reason = (
        SearchSignal.SUPPRESS
        if control.check() is SearchSignal.SUPPRESS
        else SearchSignal.STOP
    )
    return SearchInterrupted(reason)


def make_controlled_operations(
    perspective: Side,
    *,
    counters: SearchCounters | None = None,
    evaluation: str = "material",
    move_ordering: bool = False,
    fast_movegen: bool = True,
    leaf_legal_check: bool = False,
) -> ControlledSearchOperations[Position, Move]:
    """開始側視点の将棋用制御付き操作セットを作る操作。

    引数:
        perspective: 静的評価を固定する開始側。
        counters: 通常のinspect入口を数える任意データ。Noneなら記録しない。
        evaluation: 末端評価の種類。"material"（従来の駒得評価）または
            "lv1"（駒位置テーブル等の手作り評価。make_operations参照）。
        move_ordering: Trueなら合法手をorder_movesで並び替えて探索へ渡す。
            既定Falseでは生成順のままで、既存方式の挙動を変えない。
            既定Falseでは既存方式の挙動を変えない。
        fast_movegen: 合法手生成の高速化2件を使うかどうか。
            make_operationsの同名引数と同じで、既定Trueは従来の速度、
            Falseは高速化なしの速度に戻す。
        leaf_legal_check: 葉では合法手の有無だけを調べるかどうか。
            make_operationsの同名引数と同じで、既定Falseは従来どおり。
            countersがあれば葉チェック回数と終端回数を記録する。

    戻り値:
        同じSearchControlで準備・合法手調査・遷移を行う操作セット。

    副作用:
        操作セットの構築ではなし。使用時は任意計数だけを更新し、局面は変更しない。
    前提条件・設計理由:
        評価名が未知なら操作セット構築時にValueErrorで拒否する。
        初回準備だけ通常停止を保護し、調査・遷移では目標を適用しない。
        予備手準備と合法手生成内部の試し局面は通常ノードとして数えず、
        実際にinspect操作へ入った回数だけを記録する。時計原点や予算を作らず、
        既存規則の完了／中断を別型へ変換し、故障はそのまま伝播する。
    """

    evaluation = _validate_evaluation(evaluation)

    def prepare(
        position: Position, control: SearchControl
    ) -> PreparedRoot[Move] | SearchInterrupted:
        # 予備手は生成順の最初の合法手のままにする。深さ1の根候補が
        # 一つも評価完了しないまま停止した場合だけ使われ、通常の予算では
        # 起きないため、並び替えの対象にしない。
        with fast_movegen_scope(fast_movegen):
            result = first_legal_move_controlled(
                position, control=control, protect_first_legal=True
            )
        if not result.completed:
            return _interrupted(control)
        return PreparedRoot(result.moves[0] if result.moves else None)

    def inspect(
        position: Position, control: SearchControl
    ) -> NodeInspection[Move] | SearchInterrupted:
        if counters is not None:
            counters.normal_nodes += 1
        with fast_movegen_scope(fast_movegen):
            result = legal_moves_controlled(
                position,
                control=control,
                include_target=False,
                protect_first_legal=False,
            )
            if not result.completed:
                return _interrupted(control)
            moves = (
                order_moves(position, result.moves) if move_ordering else result.moves
            )
            return _inspection(position, moves, perspective, evaluation)

    def advance(
        position: Position, move: Move, control: SearchControl
    ) -> AdvancedNode[Position] | SearchInterrupted:
        with fast_movegen_scope(fast_movegen):
            result = position_after_move_controlled(position, move, control=control)
        if not result.completed:
            return _interrupted(control)
        return AdvancedNode(result.position)

    def inspect_leaf(
        position: Position, control: SearchControl
    ) -> NodeInspection[Move] | SearchInterrupted:
        # 葉では終局かどうかだけが要る。最初の合法手で止まる調査を使い、
        # 全合法手の列挙と並び替えを省く。合法手がある場合の手一覧は
        # 葉では使われない。
        if counters is not None:
            counters.leaf_checks += 1
        with fast_movegen_scope(fast_movegen):
            result = first_legal_move_controlled(
                position, control=control, protect_first_legal=False
            )
            if not result.completed:
                return _interrupted(control)
            if result.moves:
                return NodeInspection(
                    (), position.side_to_move == perspective, None
                )
            if counters is not None:
                counters.leaf_terminals += 1
            return _inspection(position, (), perspective, evaluation)

    return ControlledSearchOperations(
        prepare,
        inspect,
        advance,
        lambda position: _evaluate(position, perspective, evaluation),
        inspect_leaf=inspect_leaf if leaf_legal_check else None,
    )


def make_quiescence_operations(
    perspective: Side,
    additional_depth: int,
    *,
    counters: SearchCounters | None = None,
) -> ControlledSearchOperations[Position, Move]:
    """指定深さの静止探索を通常探索の末端へ接続した操作セットを返す。

    引数:
        perspective: 評価の開始側。通常探索と末端探索で視点を固定する。
        additional_depth: 末端から追加する手数。boolを除く0以上の整数。
        counters: 通常調査と静止探索呼出しを分けて記録する任意データ。

    戻り値:
        既存の合法手・遷移・駒得評価へ委譲し、深さ0で静止探索を行う操作セット。

    副作用:
        操作セットの構築では局面・制御・時計を変更しない。実行時は渡された
        SearchControlに従い、入力局面を直接変更しない。
    前提条件:
        追加深さ0は境界ケースとして許可する。王手なしは静的評価を返し、王手中は
        合法回避を一手として数える。対局・時計予算は呼出し元が用意する。
    """
    if type(additional_depth) is not int or additional_depth < 0:
        raise ValueError("追加深さは0以上の整数で指定してください")

    operations = make_controlled_operations(perspective, counters=counters)
    quiescence_operations = make_controlled_operations(perspective)

    def search_leaf(
        position: Position,
        inspected: NodeInspection[Move],
        lower: Score | None,
        upper: Score | None,
        control: SearchControl,
    ) -> Score | SearchInterrupted | QuiescenceLimit:
        return quiescence_search(
            position,
            inspected,
            additional_depth,
            lower,
            upper,
            control,
            quiescence_operations,
            counters=counters,
        )

    return replace(operations, search_leaf=search_leaf)
