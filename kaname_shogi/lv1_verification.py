"""Lv1取り込み段階4「検証」の対局実行と判定計算。

「Lv1」とは、別プロジェクト shogi-ai-muse
(https://github.com/oki2a24/shogi-ai-muse)（Rust製将棋エンジンと
強さ実験の別リポジトリ）の最弱レベル「Lv1」の手作り評価のことである。
検証条件は docs/plans/2026-12-13-lv1-verification-predeclaration.md に
事前宣言として固定してある。本モジュールはその条件どおりに
先後交換ペアのCVC対局を実行し、SPRTの考え方で早期終了を判定する。
"""

from __future__ import annotations

import json
import math
import os
import random
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from .cli import GameMode, run_game
from .cli_clock import CliClockSettings
from .model import Side
from .movegen import MoveSelectionPolicy

# SPRTの仮説。帰無仮説は真の得点率50%、対立仮説は57.5%。
# 境界ln(19)は誤り率5%水準（alpha=beta=0.05）の近似である。
SPRT_P0 = 0.5
SPRT_P1 = 0.575
SPRT_BOUNDARY = math.log(19)

CLOCK_SETTINGS = CliClockSettings(initial_time_ms=60_000, byoyomi_ms=10_000)
OPENING_RANDOM_PLIES = 8
WORKERS = 4
# 完了として受け付ける終局理由。これ以外（未裁定・抑制・中断）は
# 無効局として記録し、勝敗集計へ入れない（事前宣言の追記参照）。
COMPLETED_REASONS = frozenset(
    {"checkmate", "timeout", "repetition", "perpetual_check_loss", "resign"}
)


def score_rate(*, wins: int, draws: int, losses: int) -> float:
    """得点率を返す読み取り操作。引き分けは0.5勝として数える。

    引数: wins/draws/lossesは候補側視点の勝ち・引き分け・負け数。
    戻り値: 0.0〜1.0の得点率。0局のときは0.0。
    副作用: なし。
    """
    games = wins + draws + losses
    if games == 0:
        return 0.0
    return (wins + 0.5 * draws) / games


def sprt_llr(*, wins: int, draws: int, losses: int) -> float:
    """SPRTの対数尤度比（LLR）を返す読み取り操作。

    引数: wins/draws/lossesは候補側視点の勝ち・引き分け・負け数。
    戻り値: 対立仮説57.5%対帰無仮説50%のLLR。引き分けは0.5勝・0.5敗
    として数える近似を使う。
    副作用: なし。
    設計理由: 引き分け率を別に推定せず、事前宣言した単純な形で
    早期終了の証拠ラインを判定するため。
    """
    effective_wins = wins + 0.5 * draws
    effective_losses = losses + 0.5 * draws
    return effective_wins * math.log(SPRT_P1 / SPRT_P0) + effective_losses * math.log(
        (1 - SPRT_P1) / (1 - SPRT_P0)
    )


def adoption_decision(*, wins: int, draws: int, losses: int, cap_reached: bool) -> str:
    """事前宣言の採用基準で判定を返す読み取り操作。

    引数: wins/draws/lossesは候補側視点の勝敗数。cap_reachedは
    上限局数に到達したかどうか。
    戻り値: "adopt"（採用）・"reject"（不採用）・"continue"（継続）。
    副作用: なし。
    前提: 条件は事前宣言文書の採用基準どおり。証拠ライン到達かつ
    勝ち越し、または上限到達時点で得点率55%以上なら採用。
    下側境界到達、または上限到達時点で55%未満なら不採用。
    """
    rate = score_rate(wins=wins, draws=draws, losses=losses)
    llr = sprt_llr(wins=wins, draws=draws, losses=losses)
    if rate > 0.5 and llr >= SPRT_BOUNDARY:
        return "adopt"
    if llr <= -SPRT_BOUNDARY:
        return "reject"
    if cap_reached:
        return "adopt" if rate >= 0.55 else "reject"
    return "continue"


def classify_outcome(end_event: dict[str, object], candidate_side: Side) -> str:
    """終局イベントを候補視点の結果へ変換する読み取り操作。

    引数: end_eventはgame_endイベント、candidate_sideは候補側の先後。
    戻り値: "win"・"draw"・"loss"・"invalid"（未裁定・中断・欠落）。
    副作用: なし。
    設計理由: 勝者なしを無条件に引き分けと数えると未裁定局が
    集計へ混入するため、完了状態と既知の終局理由だけを受け付ける。
    """
    if end_event.get("status") != "completed":
        return "invalid"
    if end_event.get("reason") not in COMPLETED_REASONS:
        return "invalid"
    winner = end_event.get("winner")
    if winner is None:
        return "draw"
    return "win" if winner == candidate_side.name.lower() else "loss"


def _play_one_game(task: dict[str, object]) -> dict[str, object]:
    """一局のCVC対局を実行して結果辞書を返す操作（並列実行の単位）。

    引数: taskはgame_id・seed・候補側の先後・両方式名を持つ辞書。
    戻り値: 勝者・終局理由・手数・所要秒・完了深さ要約を含む結果辞書。
    例外時は outcome="error" の辞書を返し、バッチ全体を止めない。
    副作用: 対局を実行する。ファイルへは書かない。
    """
    candidate_side = Side.SENTE if task["candidate_side"] == "sente" else Side.GOTE
    opponent_side = Side.GOTE if candidate_side is Side.SENTE else Side.SENTE
    events: list[dict[str, object]] = []
    started = time.monotonic()
    try:
        run_game(
            input_fn=lambda: "resign",
            output_fn=lambda _text: None,
            rng=random.Random(int(str(task["seed"]))),
            mode=GameMode.COMPUTER_VS_COMPUTER,
            move_selection_policies={
                candidate_side: MoveSelectionPolicy[str(task["candidate_policy"])],
                opponent_side: MoveSelectionPolicy[str(task["opponent_policy"])],
            },
            clock_settings=CliClockSettings(
                initial_time_ms=int(
                    str(task.get("initial_time_ms", CLOCK_SETTINGS.initial_time_ms))
                ),
                byoyomi_ms=int(str(task.get("byoyomi_ms", CLOCK_SETTINGS.byoyomi_ms))),
            ),
            event_sink=events.append,
            opening_random_plies=OPENING_RANDOM_PLIES,
        )
    except Exception as error:
        return {
            **task,
            "outcome": "error",
            "winner": None,
            "reason": f"{type(error).__name__}: {error}",
            "plies": None,
            "elapsed_seconds": round(time.monotonic() - started, 3),
        }
    end = next((e for e in reversed(events) if e.get("event") == "game_end"), {})
    candidate_turns = [
        e
        for e in events
        if e.get("event") == "turn_result"
        and e.get("policy") == str(task["candidate_policy"])
        and e.get("applied")
    ]
    opponent_turns = [
        e
        for e in events
        if e.get("event") == "turn_result"
        and e.get("policy") == str(task["opponent_policy"])
        and e.get("applied")
    ]

    def depth4_first_candidate_moves(turns: list[dict[str, object]]) -> int:
        # 深さ4第1候補到達: 深さ4完了、または完了深さ3で部分採用
        # （深さ4反復で第1候補を評価し終えたが完了できなかった手）。
        return sum(
            1
            for e in turns
            if e.get("completed_depth") == 4
            or (
                e.get("completed_depth") == 3
                and e.get("move_source") == "evaluated_partial"
            )
        )

    opponent_depth_counts: dict[str, int] = {}
    for e in opponent_turns:
        depth_key = (
            "none" if e.get("completed_depth") is None else str(e["completed_depth"])
        )
        opponent_depth_counts[depth_key] = opponent_depth_counts.get(depth_key, 0) + 1
    depths = [
        int(str(e["completed_depth"]))
        for e in candidate_turns
        if e.get("completed_depth") is not None
    ]
    move_sources: dict[str, int] = {}
    depth_counts: dict[str, int] = {}
    for e in candidate_turns:
        source = str(e.get("move_source"))
        move_sources[source] = move_sources.get(source, 0) + 1
        depth_key = (
            "none" if e.get("completed_depth") is None else str(e["completed_depth"])
        )
        depth_counts[depth_key] = depth_counts.get(depth_key, 0) + 1
    return {
        **task,
        "outcome": classify_outcome(end, candidate_side),
        "winner": end.get("winner"),
        "reason": end.get("reason"),
        "status": end.get("status"),
        "plies": end.get("ply"),
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "completed_depth_mean": (
            round(sum(depths) / len(depths), 3) if depths else None
        ),
        "completed_depth_max": max(depths) if depths else None,
        "candidate_moves": len(candidate_turns),
        "candidate_move_sources": move_sources,
        "candidate_completed_depths": depth_counts,
        "opponent_moves": len(opponent_turns),
        "opponent_completed_depths": opponent_depth_counts,
        "candidate_leaf_checks": sum(
            int(str(e.get("leaf_checks") or 0)) for e in candidate_turns
        ),
        "candidate_leaf_terminals": sum(
            int(str(e.get("leaf_terminals") or 0)) for e in candidate_turns
        ),
        "opponent_leaf_checks": sum(
            int(str(e.get("leaf_checks") or 0)) for e in opponent_turns
        ),
        "candidate_depth4_first_candidate_moves": depth4_first_candidate_moves(
            candidate_turns
        ),
        "opponent_depth4_first_candidate_moves": depth4_first_candidate_moves(
            opponent_turns
        ),
    }


def _expected_tasks(
    card_name: str,
    candidate_policy: MoveSelectionPolicy,
    opponent_policy: MoveSelectionPolicy,
    pairs: int,
    seed_base: int,
    clock_settings: CliClockSettings = CLOCK_SETTINGS,
) -> list[dict[str, object]]:
    """カードの全予定局を組順に返す読み取り操作。"""
    tasks: list[dict[str, object]] = []
    for pair_index in range(pairs):
        for candidate_side in ("sente", "gote"):
            tasks.append(
                {
                    "game_id": f"{card_name}-pair{pair_index}-{candidate_side}",
                    "card": card_name,
                    "pair_index": pair_index,
                    "seed": seed_base + pair_index,
                    "candidate_side": candidate_side,
                    "candidate_policy": candidate_policy.name,
                    "opponent_policy": opponent_policy.name,
                    "initial_time_ms": clock_settings.initial_time_ms,
                    "byoyomi_ms": clock_settings.byoyomi_ms,
                }
            )
    return tasks


def _load_done(
    output_path: Path, expected: list[dict[str, object]]
) -> dict[str, dict[str, object]]:
    """保存済み結果を検証して読み込む操作。

    引数: output_pathは結果JSON Lines、expectedは予定局一覧。
    戻り値: game_idから結果辞書への対応。
    例外: 条件不一致・重複・破損（末尾の不完全行を除く）でValueError。
    副作用: なし。末尾の不完全行は書込中断として無視し、その局は
    未完了として再対局される。
    """
    done: dict[str, dict[str, object]] = {}
    if not output_path.exists():
        return done
    expected_by_id = {str(t["game_id"]): t for t in expected}
    lines = output_path.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            if index == len(lines) - 1:
                break
            raise ValueError(f"結果ファイルの{index + 1}行目が破損しています") from None
        game_id = str(record.get("game_id"))
        if game_id in done:
            raise ValueError(f"結果が重複しています: {game_id}")
        task = expected_by_id.get(game_id)
        if task is None:
            raise ValueError(f"予定にない結果が混入しています: {game_id}")
        for key in (
            "card",
            "pair_index",
            "seed",
            "candidate_side",
            "candidate_policy",
            "opponent_policy",
            "initial_time_ms",
            "byoyomi_ms",
        ):
            if record.get(key) != task[key]:
                raise ValueError(f"結果の条件が予定と一致しません: {game_id} {key}")
        if record.get("outcome") not in ("win", "draw", "loss", "invalid", "error"):
            raise ValueError(f"結果のoutcomeが不正です: {game_id}")
        done[game_id] = record
    return done


def _tally(done: dict[str, dict[str, object]]) -> tuple[int, int, int, int]:
    """完了局の勝ち・引き分け・負け・無効数を数える読み取り操作。"""
    wins = sum(1 for r in done.values() if r["outcome"] == "win")
    draws = sum(1 for r in done.values() if r["outcome"] == "draw")
    losses = sum(1 for r in done.values() if r["outcome"] == "loss")
    invalid = sum(1 for r in done.values() if r["outcome"] in ("invalid", "error"))
    return wins, draws, losses, invalid


def run_card(
    *,
    card_name: str,
    candidate_policy: MoveSelectionPolicy,
    opponent_policy: MoveSelectionPolicy,
    pairs: int,
    seed_base: int,
    output_path: Path,
    workers: int = WORKERS,
    batch_pairs: int = 10,
    early_stop: bool = False,
    clock_settings: CliClockSettings = CLOCK_SETTINGS,
) -> dict[str, object]:
    """先後交換ペアの対局カードを実行し、結果を逐次保存する操作。

    引数: card_nameは記録名、candidate_policy/opponent_policyは両方式、
    pairsは組数（局数は2倍）、seed_baseは組seedの開始値、
    output_pathは結果JSON Linesの保存先（既存分は検証して再開する）、
    workersは並列数、batch_pairsは早期終了判定の区切り組数、
    early_stopはSPRT証拠ラインで止めるかどうか。
    戻り値: 勝敗数・得点率・LLR・所要秒・判定を含む要約辞書。
    副作用: 対局を実行し、結果をoutput_pathへ追記する（fsync付き）。
    前提: 同じseedの組では先後を入れ替えた2局を行い、序盤の偏りを消す。
    再開時は組単位でバッチを再構成し、既存集計が既に証拠ラインへ
    到達していれば新規対局を始めない。
    """
    if pairs <= 0 or workers <= 0 or batch_pairs <= 0:
        raise ValueError("pairs・workers・batch_pairsは正の整数が必要です")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    expected = _expected_tasks(
        card_name,
        candidate_policy,
        opponent_policy,
        pairs,
        seed_base,
        clock_settings,
    )
    done = _load_done(output_path, expected)

    def current_decision() -> str:
        wins, draws, losses, _invalid = _tally(done)
        return adoption_decision(
            wins=wins,
            draws=draws,
            losses=losses,
            cap_reached=len(done) >= pairs * 2,
        )

    started = time.monotonic()
    decision = current_decision()
    if not (early_stop and decision != "continue"):
        with output_path.open("a", encoding="utf-8") as sink:
            for batch_start in range(0, pairs, batch_pairs):
                batch = [
                    task
                    for task in expected
                    if batch_start
                    <= int(str(task["pair_index"]))
                    < batch_start + batch_pairs
                    and str(task["game_id"]) not in done
                ]
                if batch:
                    with ProcessPoolExecutor(max_workers=workers) as pool:
                        futures = [pool.submit(_play_one_game, task) for task in batch]
                        for future in as_completed(futures):
                            record = future.result()
                            done[str(record["game_id"])] = record
                            sink.write(json.dumps(record, ensure_ascii=False) + "\n")
                            sink.flush()
                            os.fsync(sink.fileno())
                wins, draws, losses, invalid = _tally(done)
                decision = current_decision()
                print(
                    f"{card_name}: {len(done)}局 {wins}勝{draws}分{losses}敗"
                    f"（無効{invalid}） "
                    f"得点率{score_rate(wins=wins, draws=draws, losses=losses):.3f} "
                    f"LLR{sprt_llr(wins=wins, draws=draws, losses=losses):.3f} {decision}",
                    flush=True,
                )
                if early_stop and decision != "continue":
                    break

    wins, draws, losses, invalid = _tally(done)
    reasons: dict[str, int] = {}
    for record in done.values():
        reason = str(record.get("reason"))
        reasons[reason] = reasons.get(reason, 0) + 1
    return {
        "card": card_name,
        "games": len(done),
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "invalid": invalid,
        "score_rate": score_rate(wins=wins, draws=draws, losses=losses),
        "llr": sprt_llr(wins=wins, draws=draws, losses=losses),
        "decision": decision,
        "reasons": reasons,
        "elapsed_seconds": round(time.monotonic() - started, 1),
        "output_path": str(output_path),
    }
