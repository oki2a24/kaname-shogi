"""探索の評価と完了結果を表すデータ。"""

from dataclasses import dataclass
from enum import Enum, auto

from ..search_control import SearchSignal

# 勝敗区分を先に比較する評価データ。通常時だけ第二要素を比較する。
type Score = tuple[int, int]


@dataclass(frozen=True)
class SearchResult[M]:
    """確定した根の値・選択手・訪問回数のデータ。

    scoreは開始側視点、moveは手なし時None。visited_nodesは開始局面も含む。
    root_scoresは全幅側だけが保持する順序付き確定評価で、αβ側はNone。
    このデータ自身は局面を変更せず、未完了探索の結果を表さない。
    """

    score: Score
    move: M | None
    visited_nodes: int
    root_scores: tuple[tuple[M, Score], ...] | None


@dataclass(frozen=True)
class IterationResult[M]:
    """一つの深さの探索完了と、それまでの累計を保持するデータ。

    depthは完了した深さ、resultは今回の探索結果そのもの、
    total_visited_nodesは完了反復の訪問数の和。比較用や未完了分は含めない。
    フィールドは変更不可。任意の手型Mの中身まで凍結せず、呼出し側も
    手を変更しないことを前提とする。過去記録を最新の探索から独立させる。
    """

    depth: int
    result: SearchResult[M]
    total_visited_nodes: int


@dataclass(frozen=True)
class SearchInterrupted[M]:
    """通常停止または抑制の理由と、評価済み最善手を持つ不変な中断データ。

    引数reasonはSTOP/SUPPRESSのみ。best_moveは中断した深さで評価が
    完了した根候補の中の最善手で、評価済み候補がなければNone。
    評価値・訪問数は持たず、未完了値の採点利用を防ぐ。抑制時は
    手を漏らさないためbest_moveを持てない。不正値はValueError、
    副作用はない。
    """

    reason: SearchSignal
    best_move: M | None = None

    def __post_init__(self) -> None:
        if self.reason not in (SearchSignal.STOP, SearchSignal.SUPPRESS):
            raise ValueError("中断理由はSTOPまたはSUPPRESSが必要です")
        if self.reason is SearchSignal.SUPPRESS and self.best_move is not None:
            raise ValueError("抑制の中断は最善手を持てません")


@dataclass(frozen=True)
class QuiescenceLimit:
    """静止探索の上限で未完了となったことだけを示す不変マーカー。

    引数・評価・手・停止要求を持たず、通常停止とは別の未完了理由を伝える。
    探索制御や局面に副作用を与えない。
    """


class ControlledCompletion(Enum):
    """要求完了・手なし・停止・上限未完了・応答抑制の状態データ。"""

    COMPLETE = auto()
    NO_LEGAL_MOVE = auto()
    STOPPED = auto()
    QUIESCENCE_LIMIT = auto()
    SUPPRESSED = auto()


@dataclass(frozen=True)
class ControlledSearchResult[M]:
    """終了状態・応答候補・最後の完了記録を保持する不変データ。

    引数は終了状態と手、IterationResultまたはNone、部分評価採用の有無。
    組合せ不正はValueError。完了・静止探索上限の手は記録があれば一致する。
    通常停止では中断深さで評価済みの最善手が記録の手と異なってよく、
    その場合はused_evaluated_partialがTrueになる。SUPPRESSEDは手なし。
    副作用なし。合法性と要求深さの一致は探索側の前提であり、ここでは検査しない。
    """

    completion: ControlledCompletion
    move: M | None
    last_completed: IterationResult[M] | None
    used_evaluated_partial: bool = False
    # 部分採用した中断反復の深さと、前回完了手から変わったかどうか。
    # 部分採用でない場合と、完了記録がない場合はNone。
    interrupted_depth: int | None = None
    partial_changed: bool | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.completion, ControlledCompletion):
            raise ValueError("終了状態が不正です")
        last = self.last_completed
        if last is not None and not isinstance(last, IterationResult):
            raise ValueError("完了記録はIterationResultまたはNoneが必要です")
        if self.completion is ControlledCompletion.NO_LEGAL_MOVE:
            valid = self.move is None and last is None
        elif self.completion is ControlledCompletion.SUPPRESSED:
            valid = self.move is None
        else:
            valid = self.move is not None
            if self.completion is ControlledCompletion.COMPLETE:
                valid = valid and last is not None
            if last is not None and self.move != last.result.move:
                # 完了記録と異なる手は、部分評価の採用として
                # 明示された通常停止の場合だけ許す。
                valid = valid and self.completion is ControlledCompletion.STOPPED
                valid = valid and self.used_evaluated_partial
        if self.used_evaluated_partial:
            valid = valid and self.completion is ControlledCompletion.STOPPED
            valid = valid and self.move is not None
        if not valid:
            raise ValueError("終了状態と応答手・完了記録の組合せが不正です")
