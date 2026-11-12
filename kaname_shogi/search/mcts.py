"""UCB1によるモンテカルロ木探索で将棋の一手を選ぶ。"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from enum import Enum, auto

from ..game_record import GameRecord
from ..model import Position, Side
from ..move import BoardMove, DropMove, Move
from ..movegen import is_in_check, legal_moves, position_after_move
from ..repetition import RepetitionOutcome, RepetitionOutcomeKind, RepetitionTracker
from ..search_control import SearchControl, SearchSignal

MAX_PLAYOUT_PLIES = 256
_UCT_EXPLORATION_COEFFICIENT = 1.0


class MctsPlayoutEndReason(Enum):
    """完了した仮対局を終わらせた理由。"""

    CHECKMATE = auto()
    NO_LEGAL_MOVE = auto()
    REPETITION = auto()
    PERPETUAL_CHECK_LOSS = auto()
    UNRESOLVED_DOUBLE_PERPETUAL_CHECK = auto()
    PLY_LIMIT = auto()


@dataclass(frozen=True)
class MctsRootMoveStat:
    """根の候補手に対する完了プレイアウトの統計値。

    引数:
        move: 根候補の合法手。
        visits: この候補から完了したプレイアウト数。
        score_total: 勝ち2、引き分け1、負け0を合計した整数点。

    戻り値:
        候補、訪問数、開始側から見た得点合計を保持する変更不可の値。

    副作用:
        なし。平均点は勝率相当の0.0から1.0へ正規化して返す。
    前提条件:
        score_totalはvisits回の各結果を0/1/2点で足した値。未訪問候補の平均は
        並び順を安定させる中立値0.5とし、訪問数が同じ候補の評価には実測値だけを使う。
    """

    move: Move
    visits: int
    score_total: int

    @property
    def mean_score(self) -> float:
        """開始側の平均得点を0.0から1.0の範囲で返す読み取り値。"""
        if self.visits == 0:
            return 0.5
        return self.score_total / (2 * self.visits)


@dataclass(frozen=True)
class MctsResult:
    """探索が返す一手、停止理由、根統計、完了プレイアウト件数。

    引数:
        move: 選択した合法手。SUPPRESS時、根に候補がない場合、根履歴が終局済みの場合はNone。
        interruption: 通常停止・応答抑制の理由。最後まで未停止ならNone。
        root_stats: 訪問数、開始側の平均得点、候補順で並んだ根候補統計。
        completed_playouts: 終局理由と、その理由で完了した試行数の組。

    戻り値:
        探索完了分だけを含む変更不可の結果。

    副作用:
        なし。入力の棋譜・局面・指し手候補を変更しない。
    前提条件:
        通常停止では完了統計の最上位手を返す。完了試行がなければ候補順先頭を返す。
        抑制は他の停止理由より優先し、応答手を持たない。
    """

    move: Move | None
    interruption: SearchSignal | None
    root_stats: tuple[MctsRootMoveStat, ...]
    completed_playouts: tuple[tuple[MctsPlayoutEndReason, int], ...]

    def __post_init__(self) -> None:
        if self.interruption not in (
            None,
            SearchSignal.STOP,
            SearchSignal.SUPPRESS,
        ):
            raise ValueError("MCTS中断理由はSTOP、SUPPRESS、Noneが必要です")
        if self.interruption is SearchSignal.SUPPRESS and self.move is not None:
            raise ValueError("応答抑制時に選択手を返せません")


@dataclass(frozen=True)
class _PlayoutOutcome:
    reason: MctsPlayoutEndReason
    winner: Side | None


@dataclass
class _Node:
    position: Position
    move: Move | None
    moves: tuple[Move, ...]
    terminal: _PlayoutOutcome | None = None
    expanded_count: int = 0
    visits: int = 0
    score_total: int = 0
    children: list[_Node] = field(default_factory=list)


@dataclass(frozen=True)
class _IterationResult:
    outcome: _PlayoutOutcome | None
    interruption: SearchSignal | None
    path: tuple[_Node, ...] = ()


def search_mcts(
    record: GameRecord,
    candidates: tuple[Move, ...],
    rng: random.Random,
    control: SearchControl,
) -> MctsResult:
    """実戦履歴を引き継いだUCT探索で根候補から一手を選ぶ。

    引数:
        record: 実戦開始局面と確定着手を保持する棋譜。
        candidates: 現局面の合法手を候補順に並べたタプル。
        rng: プレイアウトで合法手を一様に選ぶ乱数生成器。
        control: 目標・上限時間と応答抑制を共有する探索制御。

    戻り値:
        訪問数、開始側の平均成績、候補順で順位付けした選択手と完了試行件数。
        STOP時は完了済み最上位手、完了試行0回時は候補順先頭を返す。SUPPRESS時は
        手を返さない。候補が空なら手なしで返す。

    例外:
        ValueError: 棋譜履歴が反復判定を再構成できない場合、または候補手が不正な場合。
        局面操作、乱数、探索制御からの例外はそのまま伝播する。

    副作用:
        乱数生成器を使う。棋譜・局面・候補を変更せず、探索木と仮対局履歴は呼出し内に
        閉じる。各完了結果を通った木の全ノードへ逆伝播する。

    前提条件・設計理由:
        recordは対局継続中で、candidatesはrecord.current_positionの重複しない合法手一覧である。
        木の枝は未展開手を候補順で一度ずつ作る。選択済み枝では訪問側の平均得点と
        `sqrt(2 ln(parent_visits) / child_visits)`を係数1.0で組み合わせる。
        プレイアウトは各局面の合法手から一様に選び、根から数えて最大256手とする。
        反復履歴は棋譜全体から各試行ごとに再構成し、仮着手を兄弟枝・実戦棋譜へ混ぜない。
        時間停止時の未完了試行は訪問数と得点へ加えない。
    """
    if not isinstance(record, GameRecord):
        raise ValueError("MCTSにはGameRecordが必要です")
    if not isinstance(candidates, tuple) or any(
        not isinstance(move, (BoardMove, DropMove)) for move in candidates
    ):
        raise ValueError("候補はMoveのタプルが必要です")
    if not isinstance(rng, random.Random) and not callable(
        getattr(rng, "choice", None)
    ):
        raise ValueError("プレイアウトにはchoice操作を持つ乱数生成器が必要です")
    if not isinstance(control, SearchControl):
        raise ValueError("MCTSにはSearchControlが必要です")
    if len(set(candidates)) != len(candidates):
        raise ValueError("根候補に重複した手を指定できません")
    if not candidates:
        return MctsResult(None, None, (), ())

    history_positions = tuple(record.iter_positions())
    root_position = history_positions[-1]
    root_side = root_position.side_to_move
    actual_tracker = RepetitionTracker.from_positions(history_positions)
    if _repetition_outcome(actual_tracker.current_outcome) is not None:
        return MctsResult(None, None, (), ())

    root = _Node(root_position, None, candidates)
    completed_counts: dict[MctsPlayoutEndReason, int] = {}
    interruption: SearchSignal | None = None

    while True:
        signal = control.check(include_target=True)
        if signal is not SearchSignal.CONTINUE:
            interruption = signal
            break

        tracker = RepetitionTracker.from_positions(history_positions)
        iteration = _run_iteration(root, tracker, root_side, rng, control)
        if iteration.interruption is not None:
            interruption = iteration.interruption
            break
        if iteration.outcome is None:
            raise RuntimeError("完了プレイアウトの終局理由がありません")

        score = _score_for_winner(iteration.outcome.winner, root_side)
        for node in iteration.path:
            node.visits += 1
            node.score_total += score
        completed_counts[iteration.outcome.reason] = (
            completed_counts.get(iteration.outcome.reason, 0) + 1
        )

    root_stats = _rank_root_moves(root, candidates)
    if interruption is SearchSignal.SUPPRESS:
        selected = None
    elif root_stats and root_stats[0].visits > 0:
        selected = root_stats[0].move
    else:
        selected = candidates[0]

    return MctsResult(
        selected,
        interruption,
        root_stats,
        tuple(
            (reason, completed_counts[reason])
            for reason in MctsPlayoutEndReason
            if completed_counts.get(reason, 0) > 0
        ),
    )


def _run_iteration(
    root: _Node,
    tracker: RepetitionTracker,
    root_side: Side,
    rng: random.Random,
    control: SearchControl,
) -> _IterationResult:
    """木を一枝展開し、残りをランダムプレイアウトして終局を返す。"""
    path = [root]
    node = root
    plies = 0
    outcome: _PlayoutOutcome | None = None

    while outcome is None:
        if signal := _stopped(control):
            return _IterationResult(None, signal)
        if node.terminal is not None:
            outcome = node.terminal
            break

        if node.expanded_count < len(node.moves):
            move = node.moves[node.expanded_count]
            node.expanded_count += 1
            if signal := _stopped(control):
                return _IterationResult(None, signal)
            next_position = position_after_move(node.position, move)
            if signal := _stopped(control):
                return _IterationResult(None, signal)
            repetition = tracker.add_position(next_position)
            plies += 1
            next_moves, outcome = _inspect_after_move(next_position, repetition, plies)
            if signal := _stopped(control):
                return _IterationResult(None, signal)
            child = _Node(next_position, move, next_moves, outcome)
            node.children.append(child)
            path.append(child)
            node = child
            break

        child = _select_child(node, root_side)
        if signal := _stopped(control):
            return _IterationResult(None, signal)
        repetition = tracker.add_position(child.position)
        plies += 1
        path.append(child)
        outcome = _repetition_outcome(repetition)
        if outcome is None:
            outcome = child.terminal
        node = child

    position = node.position
    moves = node.moves
    while outcome is None:
        if signal := _stopped(control):
            return _IterationResult(None, signal)
        if not moves:
            raise RuntimeError("継続中のプレイアウトに合法手がありません")
        move = rng.choice(moves)
        if signal := _stopped(control):
            return _IterationResult(None, signal)
        next_position = position_after_move(position, move)
        if signal := _stopped(control):
            return _IterationResult(None, signal)
        repetition = tracker.add_position(next_position)
        plies += 1
        moves, outcome = _inspect_after_move(next_position, repetition, plies)
        if signal := _stopped(control):
            return _IterationResult(None, signal)
        position = next_position

    return _IterationResult(outcome, None, tuple(path))


def _inspect_after_move(
    position: Position,
    repetition: RepetitionOutcome,
    plies: int,
) -> tuple[tuple[Move, ...], _PlayoutOutcome | None]:
    """反復、合法手なし、手数上限の順で仮局面を分類する。"""
    if outcome := _repetition_outcome(repetition):
        return (), outcome

    moves = legal_moves(position)
    if not moves:
        reason = (
            MctsPlayoutEndReason.CHECKMATE
            if is_in_check(position.board, position.side_to_move)
            else MctsPlayoutEndReason.NO_LEGAL_MOVE
        )
        return (), _PlayoutOutcome(reason, _opposite(position.side_to_move))

    if plies >= MAX_PLAYOUT_PLIES:
        return (), _PlayoutOutcome(MctsPlayoutEndReason.PLY_LIMIT, None)
    return moves, None


def _repetition_outcome(
    outcome: RepetitionOutcome,
) -> _PlayoutOutcome | None:
    """終局する反復判定を探索用の終局理由と勝者へ変換する。"""
    if outcome.kind is RepetitionOutcomeKind.REPETITION:
        return _PlayoutOutcome(MctsPlayoutEndReason.REPETITION, None)
    if outcome.kind is RepetitionOutcomeKind.PERPETUAL_CHECK_LOSS:
        if outcome.losing_side is None:
            raise ValueError("連続王手負けの敗者側がありません")
        return _PlayoutOutcome(
            MctsPlayoutEndReason.PERPETUAL_CHECK_LOSS,
            _opposite(outcome.losing_side),
        )
    if outcome.kind is RepetitionOutcomeKind.UNRESOLVED_DOUBLE_PERPETUAL_CHECK:
        return _PlayoutOutcome(
            MctsPlayoutEndReason.UNRESOLVED_DOUBLE_PERPETUAL_CHECK,
            None,
        )
    if outcome.losing_side is not None:
        raise ValueError("継続中の反復判定に敗者側を指定できません")
    return None


def _score_for_winner(winner: Side | None, root_side: Side) -> int:
    """根側から見た勝ち2・引き分け1・負け0の整数点を返す。"""
    if winner is None:
        return 1
    return 2 if winner is root_side else 0


def _select_child(node: _Node, root_side: Side) -> _Node:
    """UCT値が最大の子を手番側の視点から安定して選ぶ。"""
    return max(
        node.children,
        key=lambda child: _uct_score(
            child.score_total / (2 * child.visits),
            node.visits,
            child.visits,
            parent_side=node.position.side_to_move,
            root_side=root_side,
        ),
    )


def _uct_score(
    root_mean_score: float,
    parent_visits: int,
    child_visits: int,
    *,
    parent_side: Side,
    root_side: Side,
) -> float:
    """平均得点を手番視点へ直し、UCT探索加点を加える。"""
    mean_score = root_mean_score if parent_side is root_side else 1.0 - root_mean_score
    exploration = _UCT_EXPLORATION_COEFFICIENT * math.sqrt(
        2.0 * math.log(parent_visits) / child_visits
    )
    return mean_score + exploration


def _rank_root_moves(
    root: _Node,
    candidates: tuple[Move, ...],
) -> tuple[MctsRootMoveStat, ...]:
    """訪問数、平均得点、元の候補順で根統計を並べる。"""
    stats = []
    for index, move in enumerate(candidates):
        child = root.children[index] if index < len(root.children) else None
        stats.append(
            (
                index,
                MctsRootMoveStat(
                    move,
                    0 if child is None else child.visits,
                    0 if child is None else child.score_total,
                ),
            )
        )
    stats.sort(key=lambda item: (-item[1].visits, -item[1].mean_score, item[0]))
    return tuple(stat for _, stat in stats)


def _stopped(control: SearchControl) -> SearchSignal | None:
    """通常停止・応答抑制を返し、継続ならNoneにする。"""
    signal = control.check()
    return None if signal is SearchSignal.CONTINUE else signal


def _opposite(side: Side) -> Side:
    """先後を反対側へ写す。"""
    return Side.GOTE if side is Side.SENTE else Side.SENTE
