"""αβ枝刈り付きの指定深さ探索の入口。"""

from collections.abc import Mapping

from ..search_control import SearchControl
from . import core
from .contracts import ControlledSearchOperations, SearchOperations
from .diagnostics import SearchCounters
from .result import QuiescenceLimit, SearchInterrupted, SearchResult


def search[N, M](
    node: N,
    depth: int,
    operations: SearchOperations[N, M],
    *,
    preferred_move: M | None = None,
    forbid_null_remaining_two: bool = False,
    null_remaining_two_margin: int = 300,
    response_map: Mapping[M, M] | None = None,
    collect_responses: dict[M, M] | None = None,
    counters: SearchCounters | None = None,
    iteration_depth: int | None = None,
) -> SearchResult[M]:
    """局面を指定深さまでαβ探索し、確定した根の値と最初の最善手を返す。

    depthは0以上の整数。入力を変更せず操作の例外を伝える。
    訪問は開始局面を含み、候補ごとの境界値を確定値として公開しない。
    preferred_moveは根の合法手に限り、その手だけを先頭へ移す。
    Noneは指定なし。不在なら子を探索せずValueError。子の手順序は変えない。
    """
    return core.search(
        node,
        depth,
        operations,
        pruning=True,
        preferred_move=preferred_move,
        forbid_null_remaining_two=forbid_null_remaining_two,
        null_remaining_two_margin=null_remaining_two_margin,
        response_map=response_map,
        collect_responses=collect_responses,
        counters=counters,
        iteration_depth=iteration_depth,
    )


def search_controlled[N, M](
    node: N,
    depth: int,
    operations: ControlledSearchOperations[N, M],
    control: SearchControl,
    *,
    preferred_move: M | None = None,
    forbid_null_remaining_two: bool = False,
    null_remaining_two_margin: int = 300,
    response_map: Mapping[M, M] | None = None,
    collect_responses: dict[M, M] | None = None,
    counters: SearchCounters | None = None,
    iteration_depth: int | None = None,
) -> SearchResult[M] | SearchInterrupted | QuiescenceLimit:
    """指定深さのαβ完了結果、通常中断、静止探索上限未完了を返す同期操作。

    depthはbool以外の0以上。優先手は根の調査完了後に照合する。
    同一制御で上限・通常停止・抑制だけを確認し、目標と予備手保護は使わない。
    操作の非破壊契約を前提とし、故障をそのまま伝える。準備と反復は行わない。
    """
    return core.search_controlled(
        node,
        depth,
        operations,
        control,
        pruning=True,
        preferred_move=preferred_move,
        forbid_null_remaining_two=forbid_null_remaining_two,
        null_remaining_two_margin=null_remaining_two_margin,
        response_map=response_map,
        collect_responses=collect_responses,
        counters=counters,
        iteration_depth=iteration_depth,
    )
