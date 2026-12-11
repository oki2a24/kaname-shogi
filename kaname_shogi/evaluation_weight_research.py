"""棋譜から玉周辺安全度の係数を調整する開発用実験。"""

import argparse
import json
from collections.abc import Callable, Iterable, Iterator
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

from .evaluation import material_balance
from .game_record import GameRecord, RecordedMove
from .king_safety import king_safety_balance
from .model import Position
from .move import BoardMove, DropMove, Move
from .search.shogi import make_operations
from .win_curves import read_game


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
    updated, losses = _update_weight(((pairs, 1),), current)
    return updated, losses[updated]


type Candidates = tuple[tuple[Leaf, ...], ...]
type Pairs = tuple[tuple[Leaf, Leaf], ...]
type WeightedPairs = tuple[tuple[Pairs, int], ...]


def _update_weight(groups: WeightedPairs, current: int) -> tuple[int, list[int]]:
    if not any(pairs for pairs, _ in groups):
        raise ValueError("学習に使える比較組がありません")
    losses = [
        sum(
            multiplier * sum(pair_loss(a, b, weight) for a, b in pairs)
            for pairs, multiplier in groups
        )
        for weight in range(9)
    ]
    updated = min(range(9), key=lambda value: (losses[value], value != current, value))
    return updated, losses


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
    return learn_weighted(lambda weight: ((get_pairs(weight), 1),))


def learn_weighted(
    get_groups: Callable[[int], WeightedPairs],
) -> tuple[list[Update], str]:
    """各局面の比較組と正の重みを受け取り、係数更新履歴と停止理由を返す。"""
    weight = 1
    visited = {weight}
    history = []
    for _ in range(5):
        groups = get_groups(weight)
        updated, losses = _update_weight(groups, weight)
        pairs = sum(len(group) for group, _ in groups)
        history.append(Update(weight, updated, losses[weight], losses[updated], pairs))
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


_SAMPLE_PLIES = tuple(range(20, 91, 10))


@dataclass(frozen=True)
class InputGame:
    """入力ファイルの識別情報、区分、および合法再生済みの着手列を持つ。"""

    name: str
    sha256: str
    group: str
    record: GameRecord


def load_games(directory: Path) -> tuple[InputGame, ...]:
    """平手CSA96件を合法再生し、重複がなければ名前順で区分を付ける。"""
    paths = sorted(directory.glob("*.csa"))
    if len(paths) != 96:
        raise ValueError(f"平手CSA棋譜が96件必要です（検出: {len(paths)}件）")
    groups = ("training",) * 48 + ("selection",) * 24 + ("final",) * 24
    seen = {}
    games = []
    for path, group in zip(paths, groups, strict=True):
        try:
            raw = path.read_bytes()
            record = read_game(raw.decode("utf-8-sig")).record
        except (OSError, ValueError) as exc:
            raise ValueError(f"{path.name}: {exc}") from exc
        if record.moves in seen:
            raise ValueError(
                f"指し手列が重複しています: {seen[record.moves]}, {path.name}"
            )
        seen[record.moves] = path.name
        games.append(InputGame(path.name, sha256(raw).hexdigest(), group, record))
    return tuple(games)


def sampled_moves(record: GameRecord) -> Iterator[tuple[Position, Move]]:
    """棋譜に存在する21〜91手目のうち10手間隔で、着手前局面と手を返す。"""
    for _, position, move in _sampled_moves_with_ply(record):
        yield position, move


def _sampled_moves_with_ply(record: GameRecord) -> Iterator[tuple[int, Position, Move]]:
    for index, (position, move) in enumerate(
        zip(record.iter_positions(), record.moves, strict=False)
    ):
        if index not in _SAMPLE_PLIES:
            continue
        if isinstance(move, RecordedMove):
            yield (
                index,
                position,
                BoardMove(move.source, move.destination, move.promote),
            )
        else:
            yield index, position, DropMove(move.piece_type, move.destination)


type Example = tuple[Candidates, int]


@dataclass(frozen=True)
class TrainingSample:
    """比較用の末尾局面と棋譜手の添字、着手済み手数と棋譜全体の着手数を持つ。"""

    example: Example
    ply: int
    total_plies: int


@dataclass
class SampleCounts:
    """区分内の採取対象と、採取後に除外した局面の件数を持つ。"""

    missing_ply: int = 0
    single_move: int = 0
    training_terminal: int = 0
    usable: int = 0


def collect_examples(
    games: Iterable[InputGame], counts: SampleCounts
) -> Iterator[Example]:
    """区分の局面を順に探索し、除外理由をcountsに加算する。"""
    for sample in collect_samples(games, counts):
        yield sample.example


def collect_samples(
    games: Iterable[InputGame], counts: SampleCounts
) -> Iterator[TrainingSample]:
    """採取した比較局面と進行度の材料を返し、採取・除外件数を加算する。"""
    for game in games:
        counts.missing_ply += sum(
            index >= len(game.record.moves) for index in _SAMPLE_PLIES
        )
        for ply, position, recorded in _sampled_moves_with_ply(game.record):
            moves, candidates = collect_candidates(position)
            if recorded not in moves:
                raise ValueError(f"{game.name}: 棋譜の手が合法手にありません")
            if len(moves) == 1:
                counts.single_move += 1
                continue
            if game.group == "training" and any(
                leaf.terminal is not None for branch in candidates for leaf in branch
            ):
                counts.training_terminal += 1
                continue
            counts.usable += 1
            yield TrainingSample(
                (candidates, moves.index(recorded)), ply, len(game.record.moves)
            )


def _best_index(candidates: Candidates, weight: int) -> int:
    return max(
        range(len(candidates)),
        key=lambda index: choose_reply(candidates[index], weight).score(weight),
    )


def choose_research_move(position: Position, weight: int) -> Move | None:
    """研究Bと同じ深さ2の評価で合法手を選び、候補がなければNoneを返す。

    元局面を変更しない。係数は安全度に適用し、同点は合法手順の先頭を選ぶ。
    """
    moves, candidates = collect_candidates(position)
    return moves[_best_index(candidates, weight)] if moves else None


def _matches(example: Example, weight: int) -> bool:
    candidates, recorded = example
    return _best_index(candidates, weight) == recorded


def summarize(
    history: list[Update], selection: list[Example], final: Iterable[Example]
) -> dict:
    """候補選択の一致数で係数を決め、その後に最終評価を一度走査する。"""
    if not selection:
        raise ValueError("候補選択の有効局面がありません")
    weights = sorted({1, *(update.updated for update in history)})
    matches = {
        weight: sum(_matches(example, weight) for example in selection)
        for weight in weights
    }
    weight = min(weights, key=lambda value: (-matches[value], value != 1, value))
    positions = baseline = selected = baseline_only = selected_only = 0
    for example in final:
        before = _matches(example, 1)
        after = before if weight == 1 else _matches(example, weight)
        positions += 1
        baseline += before
        selected += after
        baseline_only += before and not after
        selected_only += after and not before
    if not positions:
        raise ValueError("最終評価の有効局面がありません")
    return {
        "weight": weight,
        "selection": {"positions": len(selection), "matches": matches},
        "final": {
            "positions": positions,
            "baseline_matches": baseline,
            "selected_matches": selected,
            "baseline_rate": baseline / positions,
            "selected_rate": selected / positions,
            "rate_difference": (selected - baseline) / positions,
            "baseline_only": baseline_only,
            "selected_only": selected_only,
        },
    }


def run(directory: Path) -> dict:
    """事前固定の区分で学習から最終評価まで進め、結果を返す。"""
    games = load_games(directory)
    counts = {group: SampleCounts() for group in ("training", "selection", "final")}

    def examples(group: str) -> Iterator[Example]:
        return collect_examples(
            (game for game in games if game.group == group), counts[group]
        )

    training = list(examples("training"))

    def get_pairs(weight: int) -> Pairs:
        return tuple(
            pair
            for candidates, recorded in training
            for pair in training_pairs(candidates, recorded, weight)
        )

    history, reason = learn(get_pairs)
    result = summarize(history, list(examples("selection")), examples("final"))
    result["settings"] = {"depth": 2, "baseline_weight": 1, "material_weight": 10}
    result["inputs"] = [
        {"name": game.name, "sha256": game.sha256, "group": game.group}
        for game in games
    ]
    result["counts"] = {group: asdict(count) for group, count in counts.items()}
    result["updates"] = [asdict(update) for update in history]
    result["stop_reason"] = reason
    return result


def main() -> None:
    """棋譜のディレクトリを受け、成功時だけJSONを標準出力へ書く。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="平手CSA棋譜96件のディレクトリ")
    args = parser.parse_args()
    try:
        result = run(args.directory)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
