"""平手CSA棋譜から既存の玉周辺安全度と棋譜上の勝率の関係を調べる。"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from .evaluation import material_balance
from .game_record import GameRecord
from .king_safety import king_safety_balance
from .model import (
    BasicPieceType,
    PieceType,
    Position,
    Side,
    Square,
    create_initial_position,
)

_CSA_PIECES = {
    "OU": PieceType.KING,
    "HI": PieceType.ROOK,
    "KA": PieceType.BISHOP,
    "KI": PieceType.GOLD,
    "GI": PieceType.SILVER,
    "KE": PieceType.KNIGHT,
    "KY": PieceType.LANCE,
    "FU": PieceType.PAWN,
    "TO": PieceType.PRO_PAWN,
    "NY": PieceType.PRO_LANCE,
    "NK": PieceType.PRO_KNIGHT,
    "NG": PieceType.PRO_SILVER,
    "UM": PieceType.HORSE,
    "RY": PieceType.DRAGON,
}
_MOVE = re.compile(r"([+-])([0-9]{2})([1-9]{2})([A-Z]{2})")
_STANDARD_SETUP = (
    "P1-KY-KE-GI-KI-OU-KI-GI-KE-KY",
    "P2 * -HI *  *  *  *  * -KA *",
    "P3-FU-FU-FU-FU-FU-FU-FU-FU-FU",
    "P4 *  *  *  *  *  *  *  *  *",
    "P5 *  *  *  *  *  *  *  *  *",
    "P6 *  *  *  *  *  *  *  *  *",
    "P7+FU+FU+FU+FU+FU+FU+FU+FU+FU",
    "P8 * +KA *  *  *  *  * +HI *",
    "P9+KY+KE+GI+KI+OU+KI+GI+KE+KY",
)


@dataclass(frozen=True)
class Game:
    """再生済み棋譜と結果を保持する。結果は sente、gote、draw、unknown のいずれか。"""

    record: GameRecord
    result: str


def _square(coordinates: str) -> Square:
    return Square(int(coordinates[0]), int(coordinates[1]))


def _apply_csa_move(record: GameRecord, line: str) -> None:
    move = _MOVE.fullmatch(line)
    if move is None:
        raise ValueError("未対応のCSA指し手表記です")
    sign, origin, target, code = move.groups()
    position = record.current_position
    expected_sign = "+" if position.side_to_move == Side.SENTE else "-"
    piece_type = _CSA_PIECES.get(code)
    if sign != expected_sign or piece_type is None:
        raise ValueError("CSA指し手の手番または駒種が不正です")
    destination = _square(target)
    if origin == "00":
        if (
            piece_type.name not in BasicPieceType.__members__
            or piece_type == PieceType.KING
        ):
            raise ValueError("CSA駒打ちの駒種が不正です")
        record.apply_drop(BasicPieceType[piece_type.name], destination)
        return
    source = _square(origin)
    moving = position.board.piece_at(source)
    record.apply_move(
        source,
        destination,
        promote=moving is not None and moving.piece_type != piece_type,
    )
    moved = record.current_position.board.piece_at(destination)
    if moved is None or moved.piece_type != piece_type:
        raise ValueError("CSA指し手の着手後の駒種が一致しません")


def read_game(text: str) -> Game:
    """平手・先手開始の単一CSA棋譜を合法手で再生し、結果を返す。

    入力はPIまたは標準の9行盤面を含むCSA本文。投了側は再生後の手番で決め、
    千日手・持将棋・引き分けの終局記号は引き分け、その他の終局や結果の欠落は
    不明とする。非対応の配置や
    不正手はValueError。I/Oは行わず、合法性は既存対局記録へ委ねる。
    """
    record = GameRecord(create_initial_position())
    setup = []
    started = False
    terminal = None
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if (
            not line
            or line.startswith(("'", "$", "N+", "N-", "V"))
            or re.fullmatch(r"T[0-9]+", line)
        ):
            continue
        try:
            if terminal is not None:
                raise ValueError("終局後に対局データがあります")
            if not started:
                if line.startswith("P"):
                    setup.append(line)
                elif line == "+" and tuple(setup) in (("PI",), _STANDARD_SETUP):
                    started = True
                else:
                    raise ValueError("平手・先手開始のCSA棋譜が必要です")
            elif line.startswith("%"):
                terminal = line
            else:
                _apply_csa_move(record, line)
        except ValueError as exc:
            raise ValueError(f"CSA {number}行目: {exc}") from exc
    if not started:
        raise ValueError("平手・先手開始のCSA棋譜が必要です")
    if terminal == "%TORYO":
        result = (
            "gote" if record.current_position.side_to_move == Side.SENTE else "sente"
        )
    elif terminal in ("%SENNICHITE", "%JISHOGI", "%HIKIWAKE"):
        result = "draw"
    else:
        result = "unknown"
    return Game(record, result)


def score_position(position: Position) -> tuple[int, int]:
    """局面を変更せず、先手視点の駒得点と安全度差の組を返す。

    駒得は10倍し、安全度差は両玉の危険マス数を使う既存評価に委ねる。
    """
    return 10 * material_balance(position, Side.SENTE), king_safety_balance(
        position, Side.SENTE
    )


@dataclass
class _Count:
    sente: int = 0
    gote: int = 0
    games: int = 0

    def as_dict(self) -> dict:
        return {
            "sente": self.sente,
            "gote": self.gote,
            "games": self.games,
            "win_rate": self.sente / (self.sente + self.gote),
        }


def summarize(
    games: Iterable[tuple[str, Iterable[tuple[int, int]]]],
    *,
    width: int,
    min_games: int,
) -> dict:
    """一対局ずつ、結果と各局面の駒得点・安全度差を受け取って勝率を集計する。

    幅と最小対局数は正の整数。中心が幅の整数倍の半開区間を使い、同じ帯と群で
    一局を一度だけ対局数に加える。正負両群が双方の評価方式で最小対局数を
    満たす帯だけを比較する。戻り値はJSON化できる辞書で、外部I/Oは行わない。
    """
    if width < 1 or min_games < 1:
        raise ValueError("帯幅と最小対局数は正の整数にしてください")
    outcomes = dict.fromkeys(("sente", "gote", "draw", "unknown"), 0)
    counts: dict[str, dict[tuple[int, str], _Count]] = {"material": {}, "safety": {}}
    for result, scores in games:
        if result not in outcomes:
            raise ValueError(f"不明な対局結果: {result}")
        outcomes[result] += 1
        if result in ("draw", "unknown"):
            continue
        for_game = {method: set() for method in counts}
        for material, safety in scores:
            group = "positive" if safety > 0 else "negative" if safety < 0 else None
            for method, score in (
                ("material", material),
                ("safety", material + safety),
            ):
                center = ((score + width // 2) // width) * width
                groups = ("all", group) if group is not None else ("all",)
                for name in groups:
                    key = (center, name)
                    count = counts[method].setdefault(key, _Count())
                    count.sente += result == "sente"
                    count.gote += result == "gote"
                    for_game[method].add(key)
        for method, keys in for_game.items():
            for key in keys:
                counts[method][key].games += 1
    curves: dict[str, dict[int, dict]] = {}
    gaps: dict[str, dict[int, float]] = {}
    for method, bands in counts.items():
        curve: dict[int, dict] = {}
        for (center, name), count in sorted(bands.items()):
            curve.setdefault(center, {})[name] = count.as_dict()
        curves[method] = curve
        gaps[method] = {}
        for center, groups in curve.items():
            positive = groups.get("positive")
            negative = groups.get("negative")
            if (
                positive
                and negative
                and min(positive["games"], negative["games"]) >= min_games
            ):
                gaps[method][center] = abs(positive["win_rate"] - negative["win_rate"])
    comparison = [
        {
            "center": center,
            "material_gap": gaps["material"][center],
            "safety_gap": gaps["safety"][center],
        }
        for center in sorted(gaps["material"].keys() & gaps["safety"].keys())
    ]
    return {
        "width": width,
        "min_games": min_games,
        "outcomes": outcomes,
        "curves": curves,
        "comparison": comparison,
    }


def _load_games(paths: list[Path]) -> Iterator[tuple[str, Iterator[tuple[int, int]]]]:
    for path in paths:
        try:
            game = read_game(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"{path}: {exc}") from exc
        yield (
            game.result,
            (score_position(position) for position in game.record.iter_positions()),
        )


def main() -> None:
    """CSAファイル・帯幅・最小対局数を引数から読み、集計JSONを標準出力へ書く。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--width", required=True, type=int, help="評価値帯の幅")
    parser.add_argument(
        "--min-games", required=True, type=int, help="群と帯ごとの最小対局数"
    )
    parser.add_argument("files", type=Path, nargs="+", help="一局ずつ保存されたCSA棋譜")
    args = parser.parse_args()
    paths = [path.resolve() for path in args.files]
    if len(paths) != len(set(paths)):
        parser.error("同じ棋譜ファイルは一度だけ指定してください")
    try:
        report = summarize(
            _load_games(paths), width=args.width, min_games=args.min_games
        )
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
