"""MCTS根の有力候補を静止探索で再評価する。"""

from dataclasses import dataclass
from fractions import Fraction

from ..model import Position
from ..move import Move
from ..search_control import SearchControl, SearchSignal
from . import shogi
from .mcts import MctsResult
from .quiescence import search as quiescence_search
from .result import QuiescenceLimit, Score, SearchInterrupted

_MINIMUM_VISITS = 20
_MAXIMUM_SCORE_GAP = Fraction(2, 100)
_QUIESCENCE_DEPTH = 2


@dataclass(frozen=True)
class MctsQuiescenceResult:
    """静止探索後の選択手と実行状態を保持する不変データ。

    フィールド:
        move: 採用する合法手。応答抑制時だけNone。
        started: 条件を満たし静止探索による候補評価を開始したか。
        completed: 二候補の評価がどちらも完了したか。
        switched: MCTSの1位から2位へ切り替えたか。
        interruption: STOP/SUPPRESS、または中断なしを表す値。

    副作用:
        なし。候補・局面・探索制御を変更しない。
    前提条件:
        静止探索未開始・未完了ならMCTSの1位を採用する。切替は両候補評価の完了後
        に限り、SUPPRESS時は採用手を返さない。
    """

    move: Move | None
    started: bool
    completed: bool
    switched: bool
    interruption: SearchSignal | None

    def __post_init__(self) -> None:
        if type(self.started) is not bool or type(self.completed) is not bool:
            raise ValueError("静止探索の開始・完了状態はboolが必要です")
        if type(self.switched) is not bool:
            raise ValueError("静止探索の切替状態はboolが必要です")
        if self.interruption not in (
            None,
            SearchSignal.STOP,
            SearchSignal.SUPPRESS,
        ):
            raise ValueError("静止探索の中断理由はSTOP、SUPPRESS、Noneが必要です")
        if self.completed and not self.started:
            raise ValueError("静止探索を開始せず完了にはできません")
        if self.switched and not self.completed:
            raise ValueError("静止探索が完了しなければ手を切り替えられません")
        if self.interruption is SearchSignal.SUPPRESS and self.move is not None:
            raise ValueError("応答抑制時に選択手を返せません")


def choose_with_quiescence(
    position: Position,
    result: MctsResult,
    control: SearchControl,
) -> MctsQuiescenceResult:
    """MCTS上位2候補を比較し、歩1枚以上の改善時だけ2位へ切り替える。

    引数:
        position: MCTS根と同じ局面。開始側は現在の手番側で固定する。
        result: 根候補の訪問数・開始側得点で順位付けされたMCTS結果。
        control: 二候補の静止探索で共有する停止・抑制制御。

    戻り値:
        採用手、静止探索の開始・完了・切替状態、中断理由。両候補を評価し切れない
        場合はMCTSの1位を返す。SUPPRESS時は応答手を返さない。

    例外:
        ValueError: MCTS結果または探索制御の型が異なる場合。
        将棋規則・静止探索からの例外はそのまま伝播する。

    副作用:
        局面・MCTS結果を変更せず、渡された制御で探索を止める。

    前提条件・設計理由:
        resultはpositionを根にしてsearch_mctsが返した結果である。上位二候補が
        それぞれ20回以上訪問され、平均得点差が2ポイント以内のときだけ調べる。
        各候補の直後から開始側視点の静止探索を最大2手行い、両方完了し2位が
        1位を歩1枚以上上回る場合だけ切り替える。歩の価値は既存の駒得評価に従う。
    """
    if not isinstance(position, Position):
        raise ValueError("静止探索にはPositionが必要です")
    if not isinstance(result, MctsResult):
        raise ValueError("静止探索にはMctsResultが必要です")
    if not isinstance(control, SearchControl):
        raise ValueError("静止探索にはSearchControlが必要です")

    if result.interruption is SearchSignal.SUPPRESS or result.move is None:
        return MctsQuiescenceResult(
            None,
            False,
            False,
            False,
            SearchSignal.SUPPRESS
            if result.interruption is SearchSignal.SUPPRESS
            else None,
        )

    if len(result.root_stats) < 2:
        return MctsQuiescenceResult(result.move, False, False, False, None)
    first, second = result.root_stats[:2]
    if first.move != result.move:
        raise ValueError("MCTS選択手は根統計の1位と一致する必要があります")
    if first.visits < _MINIMUM_VISITS or second.visits < _MINIMUM_VISITS:
        return MctsQuiescenceResult(result.move, False, False, False, None)
    if not _scores_within_gap(
        first.score_total, first.visits, second.score_total, second.visits
    ):
        return MctsQuiescenceResult(result.move, False, False, False, None)

    operations = shogi.make_quiescence_operations(
        position.side_to_move, _QUIESCENCE_DEPTH
    )
    scores: list[Score] = []
    started = False
    for move in (first.move, second.move):
        signal = control.check()
        if signal is not SearchSignal.CONTINUE:
            return _incomplete_result(result.move, started, signal)
        started = True
        advanced = operations.advance(position, move, control)
        if isinstance(advanced, SearchInterrupted):
            return _incomplete_result(result.move, started, advanced.reason)
        inspected = operations.inspect(advanced.node, control)
        if isinstance(inspected, SearchInterrupted):
            return _incomplete_result(result.move, started, inspected.reason)
        evaluated = quiescence_search(
            advanced.node,
            inspected,
            _QUIESCENCE_DEPTH,
            None,
            None,
            control,
            operations,
        )
        if isinstance(evaluated, SearchInterrupted):
            return _incomplete_result(result.move, started, evaluated.reason)
        if isinstance(evaluated, QuiescenceLimit):
            return _incomplete_result(result.move, started, None)
        scores.append(evaluated)

    switched = _gains_at_least_one_pawn(scores[1], scores[0])
    return MctsQuiescenceResult(
        second.move if switched else result.move,
        True,
        True,
        switched,
        None,
    )


def _scores_within_gap(
    first_total: int,
    first_visits: int,
    second_total: int,
    second_visits: int,
) -> bool:
    """勝ち2・引き分け1・負け0点を平均得点へ直し差を正確に比べる。"""
    first_mean = Fraction(first_total, 2 * first_visits)
    second_mean = Fraction(second_total, 2 * second_visits)
    return abs(first_mean - second_mean) <= _MAXIMUM_SCORE_GAP


def _gains_at_least_one_pawn(candidate: Score, baseline: Score) -> bool:
    """同じ終局区分なら駒得1点、区分改善なら優先候補より良いと判定する。"""
    if candidate[0] != baseline[0]:
        return candidate[0] > baseline[0]
    return candidate[1] >= baseline[1] + 1


def _incomplete_result(
    fallback: Move,
    started: bool,
    interruption: SearchSignal | None,
) -> MctsQuiescenceResult:
    """未完了の比較ではMCTS順位を保ち、応答抑制だけ手を伏せる。"""
    return MctsQuiescenceResult(
        None if interruption is SearchSignal.SUPPRESS else fallback,
        started,
        False,
        False,
        interruption,
    )
