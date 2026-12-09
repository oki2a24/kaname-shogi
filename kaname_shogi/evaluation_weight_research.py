"""棋譜から玉周辺安全度の係数を調整する開発用実験。"""

from collections.abc import Callable
from dataclasses import dataclass

from .evaluation import material_balance
from .king_safety import king_safety_balance
from .model import Position
from .move import Move
from .search.shogi import make_operations


@dataclass(frozen=True)
class Leaf:
    """元の手番視点で測った、比較末尾の通常特徴と終局値を持つ。"""

    material: int = 0
    safety: int = 0
    terminal: tuple[int, int] | None = None

    def score(self, weight: int) -> tuple[int, int]:
        """安全度係数を適用し、終局の勝敗区分と通常点を返す。"""
        if self.terminal is not None:
            return self.terminal
        return 0, 10 * self.material + weight * self.safety


def choose_reply(leaves: tuple[Leaf, ...], weight: int) -> Leaf:
    """候補手の応手を、元の手番に不利な順で選ぶ。"""
    return min(leaves, key=lambda leaf: leaf.score(weight))


def pair_loss(recorded: Leaf, other: Leaf, weight: int) -> int:
    """棋譜の手が別の手に対して1点リードするまでの不足分を返す。"""
    return max(0, 1 - recorded.score(weight)[1] + other.score(weight)[1])


def update_weight(
    pairs: tuple[tuple[Leaf, Leaf], ...], current: int
) -> tuple[int, int]:
    """固定末尾の合計損失を最小にする係数と損失を返す。"""
    if not pairs:
        raise ValueError("学習に使える比較組がありません")
    losses = [sum(pair_loss(a, b, weight) for a, b in pairs) for weight in range(9)]
    weight = min(range(9), key=lambda value: (losses[value], value != current, value))
    return weight, losses[weight]


type Candidates = tuple[tuple[Leaf, ...], ...]
type Pairs = tuple[tuple[Leaf, Leaf], ...]


def training_pairs(candidates: Candidates, recorded: int, weight: int) -> Pairs:
    """棋譜手と他の手の末尾を組にする。終局を含む局面は空にする。"""
    if any(leaf.terminal is not None for replies in candidates for leaf in replies):
        return ()
    selected = tuple(choose_reply(replies, weight) for replies in candidates)
    return tuple(
        (selected[recorded], other)
        for index, other in enumerate(selected)
        if index != recorded
    )


@dataclass(frozen=True)
class Update:
    """探索時と更新後の係数、固定末尾での損失と比較組数を持つ。"""

    weight: int
    updated: int
    loss_before: int
    loss_after: int
    pairs: int


def learn(get_pairs: Callable[[int], Pairs]) -> tuple[list[Update], str]:
    """係数1から開始し、係数と停止理由を含む更新履歴を返す。"""
    weight = 1
    visited = {weight}
    history = []
    for _ in range(5):
        pairs = get_pairs(weight)
        updated, loss = update_weight(pairs, weight)
        loss_before = sum(pair_loss(a, b, weight) for a, b in pairs)
        history.append(Update(weight, updated, loss_before, loss, len(pairs)))
        if updated == weight:
            return history, "unchanged"
        if updated in visited:
            return history, "revisited"
        visited.add(updated)
        weight = updated
    return history, "limit"


def collect_candidates(position: Position) -> tuple[tuple[Move, ...], Candidates]:
    """元局面を変えず、各合法手の応手の評価材料を既存の手順で返す。"""
    perspective = position.side_to_move
    operations = make_operations(perspective)

    def measure(node: Position, terminal: tuple[int, int] | None) -> Leaf:
        if terminal is not None:
            return Leaf(terminal=terminal)
        return Leaf(
            material_balance(node, perspective),
            king_safety_balance(node, perspective),
        )

    moves = operations.inspect(position).moves
    candidates = []
    for move in moves:
        child = operations.advance(position, move)
        inspected = operations.inspect(child)
        if inspected.terminal_score is not None:
            candidates.append((measure(child, inspected.terminal_score),))
            continue
        leaves = []
        for reply in inspected.moves:
            node = operations.advance(child, reply)
            terminal = operations.inspect(node).terminal_score
            leaves.append(measure(node, terminal))
        candidates.append(tuple(leaves))
    return moves, tuple(candidates)
