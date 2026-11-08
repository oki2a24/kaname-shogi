"""python3 -m kaname_shogiで実行するCLIの入口。"""

import argparse
import random
import sys
from pathlib import Path

from .cli import (
    GameMode,
    _format_move_selection_policy_name,
    choose_clock_settings,
    choose_game_mode,
    choose_move_selection_policy,
    run_game,
)
from .game_log import GameLog, GameLogError, collect_provenance
from .model import Side
from .time_management import load_time_management_config


def _make_parser() -> argparse.ArgumentParser:
    """通常対局の任意分析ログ保存先を解析するCLI引数操作。"""
    parser = argparse.ArgumentParser(description="kaname-shogi 通常対局")
    parser.add_argument(
        "--game-log",
        type=Path,
        help="CVC一局のJSON Lines分析ログを新規作成する保存先",
    )
    parser.add_argument(
        "--opening-seed",
        type=int,
        help="CVCの共通8手序盤を再現するseed（--game-log必須）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """対局形式と必要な一手選択方針を選び、CLI対局を始める。

    引数:
        argv: CLIオプション。Noneはsys.argv[1:]としてargparseが読む。

    戻り値:
        正常に対局を終了した場合のプロセス終了コード0。

    副作用:
        対局形式を選び、コンピュータが参加する場合は方針・時計を選び、時間予算設定を
        一度読み込んでrun_gameへ渡す。設定読込のValueError/OSErrorはstderrへ診断して
        終了コード1を返す。引数不正はargparseの2。EOFまたはCtrl-Cでは終了メッセージを表示する。

    対局形式と一手選択方針の責務を分け、選んだ方針を対局開始後に切り替えない。
    --opening-seed指定時はログ付きCVCに限定し、先後両側がRANDOMで指す8手序盤を
    固定seedとともにrun_gameとgame_startへ渡す。
    人間対人間にはコンピュータ設定とJSON読込が不要なため行わない。設定読込の失敗を
    実行時の探索・時計故障と混同しないよう、読込操作だけを狭い例外境界で扱う。
    """
    arguments = _make_parser().parse_args(argv)
    try:
        mode = choose_game_mode()
        if (
            arguments.opening_seed is not None
            and mode is not GameMode.COMPUTER_VS_COMPUTER
        ):
            print(
                "--opening-seedはコンピュータ同士の対局でのみ使えます。",
                file=sys.stderr,
            )
            return 1
        if arguments.opening_seed is not None and arguments.game_log is None:
            print("--opening-seedには--game-logが必要です。", file=sys.stderr)
            return 1
        if arguments.game_log is not None and mode is not GameMode.COMPUTER_VS_COMPUTER:
            print("--game-logはコンピュータ同士の対局でのみ使えます。", file=sys.stderr)
            return 1
        if mode == GameMode.HUMAN_VS_HUMAN:
            run_game(mode=mode)
        else:
            if mode == GameMode.HUMAN_VS_COMPUTER:
                move_selection_policies = {
                    Side.GOTE: choose_move_selection_policy(side=Side.GOTE)
                }
            else:
                move_selection_policies = {
                    Side.SENTE: choose_move_selection_policy(side=Side.SENTE),
                    Side.GOTE: choose_move_selection_policy(side=Side.GOTE),
                }
            clock_settings = choose_clock_settings()
            try:
                time_config = load_time_management_config()
            except (ValueError, OSError) as error:
                print("時間設定を読み込めませんでした: " + str(error), file=sys.stderr)
                return 1
            if mode == GameMode.HUMAN_VS_COMPUTER:
                print(
                    "選択方針：先手=人間、後手="
                    + _format_move_selection_policy_name(
                        move_selection_policies[Side.GOTE]
                    )
                )
            else:
                print(
                    "選択方針：先手="
                    + _format_move_selection_policy_name(
                        move_selection_policies[Side.SENTE]
                    )
                    + "、後手="
                    + _format_move_selection_policy_name(
                        move_selection_policies[Side.GOTE]
                    )
                )
            run_arguments = {
                "mode": mode,
                "move_selection_policies": move_selection_policies,
                "clock_settings": clock_settings,
                "time_config": time_config,
            }
            if arguments.opening_seed is not None:
                run_arguments.update(
                    {
                        "rng": random.Random(arguments.opening_seed),
                        "opening_random_plies": 8,
                    }
                )
            if arguments.game_log is None:
                run_game(**run_arguments)
            else:
                metadata = {
                    "policies": {
                        side.name.lower(): policy.name
                        for side, policy in move_selection_policies.items()
                    },
                    "provenance": collect_provenance(),
                }
                if arguments.opening_seed is not None:
                    metadata.update(
                        {
                            "opening_seed": arguments.opening_seed,
                            "opening_random_plies": 8,
                        }
                    )
                try:
                    with GameLog(arguments.game_log) as game_log:
                        run_game(
                            **run_arguments,
                            event_sink=game_log.write,
                            log_metadata=metadata,
                        )
                except GameLogError as error:
                    print(str(error), file=sys.stderr)
                    return 1
    except EOFError, KeyboardInterrupt:
        print("入力を終了しました。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
