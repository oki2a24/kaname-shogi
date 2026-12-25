"""局面操作から独立した、指定深さ探索の共有本体。"""

from collections.abc import Mapping

from ..search_control import SearchControl, SearchSignal
from .contracts import (
    AdvancedNode,
    ControlledSearchOperations,
    PreparedRoot,
    SearchOperations,
)
from .diagnostics import SearchCounters
from .result import QuiescenceLimit, Score, SearchInterrupted, SearchResult


def search[N, M](
    node: N,
    depth: int,
    operations: SearchOperations[N, M],
    *,
    pruning: bool,
    preferred_move: M | None = None,
    forbid_null_remaining_two: bool = False,
    null_remaining_two_margin: int = 300,
    response_map: Mapping[M, M] | None = None,
    collect_responses: dict[M, M] | None = None,
    counters: SearchCounters | None = None,
    iteration_depth: int | None = None,
) -> SearchResult[M]:
    """操作セットで深さ優先探索し、根の値・手・訪問数を返す内部操作。

    depthはboolを除く0以上の整数。不正な深さはValueError。
    各訪問で局面調査を一度行い、終端評価を深さ打切りより優先する。
    操作の非破壊契約を前提とし、例外を隠さない。計数は実行ごとに独立。
    pruning=Trueでは未設定境界をNoneで表し、上下限が交差したら省略する。
    内部の返却値は境界の場合があるが、無境界で開始した根の値は確定する。
    同値で先行最善手を上書きせず、境界値を候補の確定値として公開しない。
    preferred_moveは根だけで先頭へ移す。根の調査後、子へ進む前に照合し、
    不在なら深さ0・終端でもValueError。Noneは指定なし専用。
    forbid_null_remaining_twoは残り深さ2のヌルムーブ剪定だけを禁止する
    （A2: 深さ3反復で好手を見逃す剪定を止める）。response_mapは
    根候補手→前回反復の有力応手で、根直下だけその応手を先頭へ移す
    （F。並び替えのみで値は変わらない。非合法なら何もしない）。
    collect_responsesには根候補手ごとに今回選ばれた応手を記録する。
    countersとiteration_depthは記録専用で結果を変えない。
    null_remaining_two_marginは残り深さ2で要求する境界超過量で、
    既定300は既存方式の条件。候補方式だけが500を渡す。
    """
    adapted = ControlledSearchOperations(
        lambda current, control: PreparedRoot(None),
        lambda current, control: operations.inspect(current),
        lambda current, move, control: AdvancedNode(operations.advance(current, move)),
        operations.evaluate,
        null_move=operations.null_move,
    )
    result = _search(
        node,
        depth,
        adapted,
        None,
        pruning=pruning,
        preferred_move=preferred_move,
        forbid_null_remaining_two=forbid_null_remaining_two,
        null_remaining_two_margin=null_remaining_two_margin,
        response_map=response_map,
        collect_responses=collect_responses,
        counters=counters,
        iteration_depth=iteration_depth,
    )
    assert isinstance(result, SearchResult), "停止なしの探索は中断しません"
    return result


def search_controlled[N, M](
    node: N,
    depth: int,
    operations: ControlledSearchOperations[N, M],
    control: SearchControl,
    *,
    pruning: bool,
    preferred_move: M | None = None,
    forbid_null_remaining_two: bool = False,
    null_remaining_two_margin: int = 300,
    response_map: Mapping[M, M] | None = None,
    collect_responses: dict[M, M] | None = None,
    counters: SearchCounters | None = None,
    iteration_depth: int | None = None,
) -> SearchResult[M] | SearchInterrupted | QuiescenceLimit:
    """同じ再帰本体で制御付き指定深さ探索を行う内部操作。

    深さはboolを除く0以上、制御は呼出し元の一回分。目標・初手保護を適用しない。
    完了した根の値だけを公開し、中断に評価値を付けず返す。中断時点で
    評価が完了した根候補があれば、その最善手をbest_moveとして運ぶ。
    元局面を変更せず故障を伝播。A2・F・記録の引数はsearchと同じ。
    中断した反復のcollect_responsesは未完成として扱い、呼出し側は
    完了した反復の記録だけを次反復へ渡すこと。
    """
    return _search(
        node,
        depth,
        operations,
        control,
        pruning=pruning,
        preferred_move=preferred_move,
        forbid_null_remaining_two=forbid_null_remaining_two,
        null_remaining_two_margin=null_remaining_two_margin,
        response_map=response_map,
        collect_responses=collect_responses,
        counters=counters,
        iteration_depth=iteration_depth,
    )


def _search[N, M](
    node: N,
    depth: int,
    operations: ControlledSearchOperations[N, M],
    control: SearchControl | None,
    *,
    pruning: bool,
    preferred_move: M | None = None,
    forbid_null_remaining_two: bool = False,
    null_remaining_two_margin: int = 300,
    response_map: Mapping[M, M] | None = None,
    collect_responses: dict[M, M] | None = None,
    counters: SearchCounters | None = None,
    iteration_depth: int | None = None,
) -> SearchResult[M] | SearchInterrupted | QuiescenceLimit:
    """停止なし／制御付きを共有する唯一の再帰・採点・枝刈り本体。"""
    if type(depth) is not int or depth < 0:
        raise ValueError("深さは0以上の整数で指定してください")
    visits = 0
    root_scores: list[tuple[M, Score]] = []

    def interrupted() -> SearchInterrupted | None:
        if control is None:
            return None
        signal = control.check()
        return None if signal is SearchSignal.CONTINUE else SearchInterrupted(signal)

    def visit(
        current: N,
        remaining: int,
        lower: Score | None = None,
        upper: Score | None = None,
        *,
        root: bool = False,
        allow_null: bool = True,
        ply: int = 0,
        root_move: M | None = None,
    ) -> tuple[Score, M | None] | SearchInterrupted | QuiescenceLimit:
        nonlocal visits
        visits += 1
        if stopped := interrupted():
            return stopped
        inspected = operations.inspect(current, control)
        if isinstance(inspected, SearchInterrupted):
            return inspected
        if stopped := interrupted():
            return stopped
        moves = inspected.moves
        if root and preferred_move is not None:
            if preferred_move not in moves:
                raise ValueError("優先手は開始局面の合法手から指定してください")
            moves = (preferred_move,) + tuple(m for m in moves if m != preferred_move)
        if ply == 1 and response_map is not None and root_move in response_map:
            # F: 前回反復でこの根候補に対して選ばれた応手を先頭へ移す。
            # 根直下だけの並び替えで、手の集合と評価は変えない。
            saved = response_map[root_move]
            if saved in moves and moves[0] != saved:
                moves = (saved,) + tuple(m for m in moves if m != saved)
                if counters is not None:
                    counters.f_applications += 1
        if inspected.terminal_score is not None:
            return inspected.terminal_score, None
        if remaining == 0:
            if stopped := interrupted():
                return stopped
            if operations.search_leaf is not None:
                if control is None:
                    raise ValueError("末端追加探索には停止制御が必要です")
                leaf_result = operations.search_leaf(
                    current, inspected, lower, upper, control
                )
                if isinstance(leaf_result, (SearchInterrupted, QuiescenceLimit)):
                    return leaf_result
                # 評価が完了した候補は、直後の停止確認で捨てない。
                # 停止は次の候補を始める前の確認で効く。
                # ただし根自体の評価（深さ0）は候補ではないため、
                # 評価後の停止を従来どおり中断として返す。
                if root and (stopped := interrupted()):
                    return stopped
                return leaf_result, None
            score = operations.evaluate(current)
            if root and (stopped := interrupted()):
                return stopped
            return score, None
        # ヌルムーブ剪定（パス剪定）: 自分が1手パスして相手に手番を
        # 渡しても、相手は境界を破れないほどこの局面が良いなら、
        # 実際の手を全部読む前にこの枝を切る。条件は、根でないこと、
        # 残り深さ2以上、静的評価が既に境界の外側にあること
        # （残り深さ2ではパス後の確認が静的評価だけになるため、
        # 境界をマージン以上越えていること。既定300は事前診断で
        # 誤切断が差300未満に集中したためで、候補は500を使う）、
        # 詰み評価（終端成分）が絡まないこと、直前がパスでないこと。
        # パス後の探索は深さを通常より1手余分に減らす（削減量1）。
        # 深さ上限4の本探索では削減量2にするとパス後の読みが静的評価
        # だけに崩れるため、相手の応手1手を残せる削減量1を選ぶ。
        # 王手されている局面でパスできない判断は操作側（null_moveが
        # Noneを返す）に委ねる。
        if (
            pruning
            and allow_null
            and not root
            and remaining >= 2
            and not (forbid_null_remaining_two and remaining == 2)
            and operations.null_move is not None
        ):
            bound = upper if inspected.maximizing else lower
            if bound is not None and bound[0] == 0:
                static = operations.evaluate(current)
                margin = null_remaining_two_margin if remaining == 2 else 0
                excess = (
                    static[1] - bound[1]
                    if inspected.maximizing
                    else bound[1] - static[1]
                )
                beyond = excess >= margin
                if (
                    counters is not None
                    and remaining == 2
                    and static[0] == 0
                    and 300 <= excess < 500
                    and not beyond
                ):
                    counters.record_nmp_remaining_two_suppressed()
                if static[0] == 0 and beyond:
                    if counters is not None and remaining == 2:
                        counters.record_nmp_remaining_two_excess(excess)
                    null_node = operations.null_move(current)
                    if null_node is not None:
                        if inspected.maximizing:
                            null_lower, null_upper = (0, bound[1] - 1), bound
                        else:
                            null_lower, null_upper = bound, (0, bound[1] + 1)
                        null_child = visit(
                            null_node,
                            remaining - 2,
                            null_lower,
                            null_upper,
                            allow_null=False,
                            ply=ply + 1,
                            root_move=root_move,
                        )
                        if isinstance(null_child, (SearchInterrupted, QuiescenceLimit)):
                            return null_child
                        null_value, _ = null_child
                        pruned = (
                            null_value >= bound
                            if inspected.maximizing
                            else null_value <= bound
                        )
                        if counters is not None:
                            counters.record_nmp(
                                depth if iteration_depth is None else iteration_depth,
                                inspected.maximizing,
                                remaining,
                                pruned,
                            )
                        if pruned:
                            return bound, None
        best: Score | None = None
        selected: M | None = None

        def partial(stopped: SearchInterrupted) -> SearchInterrupted:
            # 根で評価済み候補があれば、その最善手を中断へ運ぶ。
            # 未評価の予備手へ落ちる非対称をなくすためである。
            if root and stopped.reason is SearchSignal.STOP:
                if selected is None and stopped.best_move is None:
                    return stopped
                # 操作側が付けたbest_moveは照合できないため使わず、
                # 根で評価済みのselectedだけを運ぶ。
                return SearchInterrupted(stopped.reason, selected)
            return stopped

        for move in moves:
            if stopped := interrupted():
                return partial(stopped)
            advanced = operations.advance(current, move, control)
            if isinstance(advanced, SearchInterrupted):
                return partial(advanced)
            if stopped := interrupted():
                return partial(stopped)
            child = visit(
                advanced.node,
                remaining - 1,
                lower,
                upper,
                ply=ply + 1,
                root_move=move if root else root_move,
            )
            if isinstance(child, SearchInterrupted):
                return partial(child)
            if isinstance(child, QuiescenceLimit):
                return child
            value, _ = child
            if root and not pruning:
                root_scores.append((move, value))
            if best is None or (value > best if inspected.maximizing else value < best):
                best, selected = value, move
            if stopped := interrupted():
                return partial(stopped)
            if pruning:
                if inspected.maximizing:
                    lower = best if lower is None else max(lower, best)
                else:
                    upper = best if upper is None else min(upper, best)
                if lower is not None and upper is not None and lower >= upper:
                    break
        assert best is not None, "非終端の局面調査は一つ以上の手を返す必要があります"
        if (
            ply == 1
            and collect_responses is not None
            and root_move is not None
            and selected is not None
        ):
            # Fの材料: この根候補に対して今回選ばれた応手を記録する。
            collect_responses[root_move] = selected
        return best, selected

    result = visit(node, depth, root=True)
    if isinstance(result, (SearchInterrupted, QuiescenceLimit)):
        return result
    if stopped := interrupted():
        return stopped
    score, move = result
    return SearchResult(score, move, visits, None if pruning else tuple(root_scores))
