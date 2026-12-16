"""固定シードのランダム自己対局から、プロパティテスト用の局面列を作る。

局面生成は自前の合法手生成を使うため、手生成ルール自体の正しさは
ここでは検証できない。内部整合性の不変条件を、具体例では現れない
局面の組合せへ一般化するための補助である。
"""

import random
from dataclasses import dataclass
from functools import cache

from kaname_shogi.model import Position
from kaname_shogi.movegen import legal_moves, position_after_move
from kaname_shogi.sfen import SfenPosition, format_sfen, parse_sfen

START_SFEN = "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1"
SEEDS = (1, 2, 3, 4)
MAX_PLY = 120
SAMPLE_INTERVAL = 4
# seed順の標本手数。先手・後手と持ち駒あり・なしを混ぜる。
ORDERING_SAMPLE_PLIES = (31, 40, 40, 41)


@dataclass(frozen=True)
class RandomGamePosition:
    """ランダム自己対局の途中局面と、その再現に必要な情報を表すデータ。

    seedとplyで失敗を再現でき、positionは検証対象の局面である。
    このデータ自体は局面を変更しない。
    """

    seed: int
    ply: int
    position: Position

    @property
    def sfen(self) -> str:
        """手数をply+1として、この局面のSFEN文字列を返す。"""
        return format_sfen(SfenPosition(self.position, self.ply + 1))

    def describe(self) -> str:
        """失敗メッセージ用にseed・ply・SFENを一つの文字列で返す。"""
        return f"seed={self.seed} ply={self.ply} sfen={self.sfen}"


@cache
def random_game(seed: int) -> tuple[RandomGamePosition, ...]:
    """固定シードのランダム自己対局を初期局面から最大手数まで生成する。

    引数:
        seed: 乱数の種。同じseedでは同じ局面列を返す。

    戻り値:
        初期局面（ply=0）を含む局面列。合法手がなくなればそこで終える。

    生成した局面は呼び出し側で変更しない前提で共有する。合法手生成と
    遷移は既存規則へ委譲し、ここでは一手を乱数で選ぶだけである。
    """
    rng = random.Random(seed)
    position = parse_sfen(START_SFEN).position
    positions = []
    for ply in range(MAX_PLY + 1):
        positions.append(RandomGamePosition(seed, ply, position))
        moves = legal_moves(position)
        if ply == MAX_PLY or not moves:
            break
        position = position_after_move(position, rng.choice(moves))
    return tuple(positions)


def all_positions() -> tuple[RandomGamePosition, ...]:
    """全seedのランダム自己対局の全局面をseed順に返す。"""
    return tuple(position for seed in SEEDS for position in random_game(seed))


def sampled_positions() -> tuple[RandomGamePosition, ...]:
    """合法手健全性の標本として、一定間隔ごとの局面を返す。"""
    # seedで標本開始位置をずらし、先手局面だけに偏らないようにする。
    return tuple(
        position
        for position in all_positions()
        if (position.ply + position.seed) % SAMPLE_INTERVAL == 0
    )


def ordering_sample_positions() -> tuple[RandomGamePosition, ...]:
    """並び替え不変性の標本として、各seedの一定手数目の局面を返す。

    深さ2探索の所要時間を実測し、全体の時間予算を大きく超えない
    手数目を選んだ。先手・後手と持ち駒あり・なしの局面を混ぜる。
    将来の並び替え実装では、逆転ラッパーを実際の並び替え関数へ
    差し替えて同じ標本を使う。制御付き操作側だけに並び替えが入る
    場合は、この標本をその経路でも試す必要がある。
    """
    samples = []
    for seed, ply in zip(SEEDS, ORDERING_SAMPLE_PLIES, strict=True):
        game = random_game(seed)
        if ply >= len(game):
            raise AssertionError(
                f"seed={seed} ply={ply} の標本局面が生成範囲外です"
                f"（生成局面数={len(game)}）"
            )
        samples.append(game[ply])
    return tuple(samples)
