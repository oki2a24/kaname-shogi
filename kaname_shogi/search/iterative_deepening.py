"""同じ開始局面の深さを増やし、完了記録または最終結果を返す。"""

from collections.abc import Callable, Iterator

from ..search_control import SearchControl, SearchSignal
from . import alpha_beta, minimax
from .contracts import ControlledSearchOperations, SearchOperations
from .diagnostics import SearchCounters
from .result import (
    ControlledCompletion,
    ControlledSearchResult,
    IterationResult,
    QuiescenceLimit,
    SearchInterrupted,
    SearchResult,
)


def _validate_max_depth(max_depth: int) -> None:
    """上限の型・範囲を実行開始前に確認する。"""
    if type(max_depth) is not int or max_depth < 1:
        raise ValueError("上限の深さは1以上の整数で指定してください")


def _validate_pruning(pruning: bool) -> None:
    """方式選択がboolかを探索・準備の開始前に確認する。"""
    if type(pruning) is not bool:
        raise ValueError("pruningはboolで指定してください")


def _iterations[M](
    max_depth: int,
    search_depth: Callable[
        [int, M | None, dict[M, M] | None, dict[M, M] | None],
        SearchResult[M] | SearchInterrupted | QuiescenceLimit,
    ],
    before_depth: Callable[[], SearchInterrupted | None],
    on_iteration: (
        Callable[[int, IterationResult[M] | SearchInterrupted | QuiescenceLimit], None]
        | None
    ) = None,
    reuse_root_responses: bool = False,
) -> Iterator[IterationResult[M] | SearchInterrupted | QuiescenceLimit]:
    """深さ・前回手・完了累計を所有する共通反復。準備や応答選択は行わない。

    reuse_root_responsesがTrueなら、完了した反復で得た
    根候補手→応手の対応を次反復へ渡す（F）。中断した反復の
    記録は未完成として捨てる。
    """
    total = 0
    preferred = None
    response_map: dict[M, M] | None = None
    for depth in range(1, max_depth + 1):
        if stopped := before_depth():
            yield stopped
            return
        collected: dict[M, M] | None = {} if reuse_root_responses else None
        result = search_depth(
            depth, preferred, response_map if reuse_root_responses else None, collected
        )
        if isinstance(result, (SearchInterrupted, QuiescenceLimit)):
            if on_iteration is not None:
                on_iteration(depth, result)
            yield result
            return
        if reuse_root_responses:
            response_map = collected
        preferred = result.move
        total += result.visited_nodes
        record = IterationResult(depth, result, total)
        if on_iteration is not None:
            on_iteration(depth, record)
        yield record
        if result.move is None:
            return


def search[N, M](
    node: N,
    max_depth: int,
    operations: SearchOperations[N, M],
    *,
    pruning: bool = True,
    a2_null_move: bool = False,
    reuse_root_responses: bool = False,
    counters: SearchCounters | None = None,
    null_remaining_two_margin: int = 300,
) -> Iterator[IterationResult[M]]:
    """開始局面を深さ1から上限まで探索し、完了記録のイテレーターを返す。

    引数: nodeは開始局面、max_depthはboolを除く1以上の上限、operationsは非破壊な
    局面操作、pruningはboolでTrueが既定のαβ、Falseが全幅探索を選ぶ。
    max_depthとpruningは呼出し時に検査し、不正なら探索前にValueError。
    戻り値: 深さごとの完了記録を順に返すイテレーター。実探索は記録取得時に行う。
    副作用: nodeは変更せずoperationsを探索順に呼ぶ。操作例外はそのまま伝播する。
    前提・設計理由: 反復・前回最善手・累計の扱いは両方式で共通化し、選択した
    指定深さ探索だけを切り替える。時間制御や応答期限は保証しない。
    前回最善手は根の順序だけに使い、結果の評価は各深さで求め直す。
    a2_null_moveは深さ4未満の反復で残り深さ2のヌルムーブ剪定を
    禁止し、深さ4反復でのみ現行条件を使う（A2）。
    reuse_root_responsesは前回反復の応手を根直下で先頭へ移す（F）。
    countersは記録専用。null_remaining_two_marginは残り深さ2の
    境界超過要求で、既定300、候補方式だけ500を渡す。
    手なしなら一件で終了。例外は伝播し、未完了記録は渡さない。
    累計は完了反復だけ。渡した記録と結果を変更せず最新の参照を切り替える。
    """
    _validate_max_depth(max_depth)
    _validate_pruning(pruning)
    method = alpha_beta if pruning else minimax

    def records():
        # Pythonのジェネレーターが反復間の状態を保持する。
        # 他言語なら深さ・前回手・累計を持つIterator等で同じ契約を実現する。
        for record in _iterations(
            max_depth,
            lambda depth, preferred, responses, collected: method.search(
                node,
                depth,
                operations,
                preferred_move=preferred,
                forbid_null_remaining_two=a2_null_move and depth < 4,
                response_map=responses,
                collect_responses=collected,
                counters=counters,
                iteration_depth=depth,
                null_remaining_two_margin=null_remaining_two_margin,
            ),
            lambda: None,
            reuse_root_responses=reuse_root_responses,
        ):
            assert isinstance(record, IterationResult), "停止なしの反復は中断しません"
            yield record

    return records()


def search_controlled[N, M](
    node: N,
    max_depth: int,
    operations: ControlledSearchOperations[N, M],
    control: SearchControl,
    *,
    pruning: bool = True,
    on_iteration: (
        Callable[[int, IterationResult[M] | SearchInterrupted | QuiescenceLimit], None]
        | None
    ) = None,
    a2_null_move: bool = False,
    reuse_root_responses: bool = False,
    counters: SearchCounters | None = None,
    null_remaining_two_margin: int = 300,
) -> ControlledSearchResult[M]:
    """予備手を一度準備し、制御付き反復探索の最終結果を一件返す同期操作。

    引数: nodeは開始局面、max_depthはboolを除く1以上の上限、operationsはprepareを
    含む非破壊な操作、controlは呼出し元が所有する一局分の停止制御、pruningはboolで
    Trueが既定のαβ、Falseが全幅探索を選ぶ。on_iterationは開始した反復の終了結果を
    受ける任意の観測操作。上限と方式は準備前に検査する。
    戻り値: 完了・停止・抑制・上限未完了・合法手なしの状態、選ばれた手、最新完了記録。
    副作用: 同じ開始局面とcontrolでoperationsを呼ぶ。操作例外はそのまま伝播する。
    前提・設計理由: operationsは元局面を変更せず、準備と再調査の合法手が一致する。
    反復・予備手・停止結果の組み立ては共通化し、指定深さ探索の方式だけを切り替える。
    目標で次の深さを始めず、通常停止の中断は中断深さで評価済みの
    最善手、なければ最新完了手、それもなければ予備手を返す。
    静止探索上限では部分採用せず、最新完了手または予備手を返す。
    完了確定後の通常停止で記録を取り消さず、返却直前の抑制では手をなしにする。
    準備のSTOPや手あり準備後の根の手なしは契約違反としてValueError。
    a2_null_move・reuse_root_responses・countersはsearchと同じ。
    on_iterationは開始した各反復の終了結果を一度受ける観測操作。開始前停止には呼ばず、
    例外は伝播する。送信や制御生成は行わず、時間内応答は保証しない。
    """
    _validate_max_depth(max_depth)
    _validate_pruning(pruning)
    method = alpha_beta if pruning else minimax
    last: IterationResult[M] | None = None

    used_partial = False
    interrupted_depth: int | None = None
    partial_changed: bool | None = None

    def finish(
        completion: ControlledCompletion, move: M | None
    ) -> ControlledSearchResult[M]:
        if control.check() is SearchSignal.SUPPRESS:
            completion = ControlledCompletion.SUPPRESSED
        if completion is ControlledCompletion.SUPPRESSED:
            move = None
        return ControlledSearchResult(
            completion,
            move,
            last,
            used_evaluated_partial=used_partial
            and completion is ControlledCompletion.STOPPED,
            interrupted_depth=interrupted_depth,
            partial_changed=partial_changed,
        )

    prepared = operations.prepare(node, control)
    if isinstance(prepared, SearchInterrupted):
        if prepared.reason is not SearchSignal.SUPPRESS:
            raise ValueError(
                "準備は通常停止を保護して手を確保するか手なしを確定する必要があります"
            )
        return finish(ControlledCompletion.SUPPRESSED, None)
    if prepared.move is None:
        return finish(ControlledCompletion.NO_LEGAL_MOVE, None)

    def before_depth() -> SearchInterrupted | None:
        signal = control.check(include_target=True)
        return None if signal is SearchSignal.CONTINUE else SearchInterrupted(signal)

    completion = ControlledCompletion.COMPLETE
    move = prepared.move

    def search_depth(depth, preferred, responses, collected):
        return method.search_controlled(
            node,
            depth,
            operations,
            control,
            preferred_move=preferred,
            forbid_null_remaining_two=a2_null_move and depth < 4,
            response_map=responses,
            collect_responses=collected,
            counters=counters,
            iteration_depth=depth,
            null_remaining_two_margin=null_remaining_two_margin,
        )

    current_depth = 0

    def track_iteration(depth, record):
        nonlocal current_depth
        current_depth = depth
        if on_iteration is not None:
            on_iteration(depth, record)

    for record in _iterations(
        max_depth,
        search_depth,
        before_depth,
        track_iteration,
        reuse_root_responses=reuse_root_responses,
    ):
        if isinstance(record, SearchInterrupted):
            completion = (
                ControlledCompletion.SUPPRESSED
                if record.reason is SearchSignal.SUPPRESS
                else ControlledCompletion.STOPPED
            )
            if record.best_move is not None:
                # 中断深さで評価済みの最善手を、浅い完了手や
                # 未評価の予備手より優先する。
                move = record.best_move
                used_partial = True
                interrupted_depth = current_depth or None
                partial_changed = (
                    None if last is None else record.best_move != last.result.move
                )
            break
        if isinstance(record, QuiescenceLimit):
            completion = ControlledCompletion.QUIESCENCE_LIMIT
            break
        if record.result.move is None:
            raise ValueError("手あり準備後の根の完了結果には合法手が必要です")
        last = record
        move = record.result.move
    return finish(completion, move)
