"""A2+Fマージン500候補対Fast対局判定の実行入口。

条件は
docs/plans/2026-12-25-a2f-margin500-judgment-predeclaration.md
の事前宣言どおりで、本スクリプトに定数として固定する。
選別20局は接続・完局・記録・カウンタ確認のみで強さの証拠にしない。
本判定は最大160局、20局ごとのSPRT判定で早期終了する。
結果を見てから条件を変えない。未判定・棄却では条件を変えた
再判定、追加のマージン調整、案2/案3への自動移行はしない。

開始条件（Mac競合なし、AC電源、caffeinate -i、herdr内）は
宣言どおり運用側で満たすこと。本スクリプト自体は対局条件の
固定と判定だけを担う。
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kaname_shogi.cli_clock import CliClockSettings
from kaname_shogi.lv1_verification import (
    SPRT_BOUNDARY,
    run_card,
    score_rate,
    sprt_llr,
)
from kaname_shogi.movegen import MoveSelectionPolicy as Policy

OUTPUT_DIR = Path("data/a2f-margin500-judgment")
CANDIDATE = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F_MARGIN500
OPPONENT = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST
WORKERS = 8

SCREENING_PAIRS = 10
SCREENING_GAMES = SCREENING_PAIRS * 2
SCREENING_SEED_BASE = 2026123800
SCREENING_CLOCK = CliClockSettings(initial_time_ms=0, byoyomi_ms=5_000)

MAIN_PAIRS = 80
MAIN_GAMES = MAIN_PAIRS * 2
MAIN_SEED_BASE = 2026123900
MAIN_BATCH_PAIRS = 10
MAIN_CLOCK = CliClockSettings(initial_time_ms=60_000, byoyomi_ms=10_000)


def final_decision(*, wins: int, draws: int, losses: int, cap_reached: bool) -> str:
    """事前宣言の基準で本判定の最終判定を返す読み取り操作。

    引数: wins/draws/lossesは候補（A2+Fマージン500）視点の勝敗数。
    cap_reachedは上限160局に到達したかどうか。
    戻り値: "adopt-a2f-margin500-bundle"（SPRT上側境界到達かつ
    勝ち越し、または上限到達時点で得点率55%以上）、
    "reject-a2f-margin500"（SPRT下側境界到達、または上限到達時点で
    得点率50%以下）、"undecided-a2f-margin500"（上限到達時点で
    50%超55%未満）、"continue"（境界未到達で上限にも達していない）。
    副作用: なし。
    前提: 通過してもヌルムーブ剪定単独の成功とは呼ばず、
    A2+Fマージン500束ね全体の成果とする。未判定・棄却では
    条件を変えた再判定を行わない。
    """
    rate = score_rate(wins=wins, draws=draws, losses=losses)
    llr = sprt_llr(wins=wins, draws=draws, losses=losses)
    if rate > 0.5 and llr >= SPRT_BOUNDARY:
        return "adopt-a2f-margin500-bundle"
    if llr <= -SPRT_BOUNDARY:
        return "reject-a2f-margin500"
    if cap_reached:
        if rate >= 0.55:
            return "adopt-a2f-margin500-bundle"
        if rate <= 0.5:
            return "reject-a2f-margin500"
        return "undecided-a2f-margin500"
    return "continue"


def screening_counter_summary(path: Path) -> dict[str, object]:
    """選別記録の候補カウンタ合計を返す読み取り操作。

    引数: pathは選別JSONL。
    戻り値: F適用合計、NMP試行合計、深さ3反復・残り深さ2試行、
    残り深さ2試行の境界超過最小値、境界超過300以上500未満で
    見送った件数を含む辞書。副作用: なし。
    前提: 配線漏れ再発防止として、候補が実際に発火し、
    禁止したはずの試行が0であることを本判定前の機械的条件にする。
    """
    f_total = 0
    nmp_total = 0
    iter3_rem2 = 0
    min_excess: int | None = None
    suppressed = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        f_total += int(row.get("candidate_f_applications") or 0)
        attempts = row.get("candidate_nmp_attempts") or {}
        if isinstance(attempts, dict):
            for key, counts in attempts.items():
                if not isinstance(counts, dict):
                    continue
                value = int(counts.get("attempts") or 0)
                nmp_total += value
                if str(key).startswith("iter3_") and str(key).endswith("_rem2"):
                    iter3_rem2 += value
        excess = row.get("candidate_nmp_remaining_two_min_excess")
        if excess is not None:
            excess_value = int(excess)
            if min_excess is None or excess_value < min_excess:
                min_excess = excess_value
        suppressed += int(
            row.get("candidate_nmp_remaining_two_suppressed_300_499") or 0
        )
    return {
        "f_applications": f_total,
        "nmp_attempts": nmp_total,
        "iter3_rem2_attempts": iter3_rem2,
        "remaining_two_min_excess": min_excess,
        "remaining_two_suppressed_300_499": suppressed,
    }


def screening_stop_reason(summary: dict[str, object], path: Path) -> str | None:
    """宣言の選別停止条件に当たる理由を返す読み取り操作。

    引数: summaryは選別要約、pathは選別JSONL。
    戻り値: 停止理由の文字列。通過ならNone。副作用: なし。
    前提: 選別は強さの証拠にしないが、得点率30%以下、
    無効局2局以上、カウンタ異常、候補未発火では本判定へ進まない。
    """
    if int(str(summary["games"])) < SCREENING_GAMES:
        return "screening-incomplete"
    if int(str(summary["invalid"])) >= 2:
        return "screening-invalid"
    rate = score_rate(
        wins=int(str(summary["wins"])),
        draws=int(str(summary["draws"])),
        losses=int(str(summary["losses"])),
    )
    if rate <= 0.30:
        return "screening-low-score"
    counters = screening_counter_summary(path)
    min_excess = counters["remaining_two_min_excess"]
    if (
        int(str(counters["f_applications"])) <= 0
        or int(str(counters["nmp_attempts"])) <= 0
        or int(str(counters["iter3_rem2_attempts"])) != 0
        or min_excess is None
        or int(str(min_excess)) < 500
    ):
        return "screening-counter-anomaly"
    return None


def _write_state(
    *,
    status: str,
    summaries: dict[str, object],
    final: str | None,
) -> None:
    """進捗状態をstate.jsonへ保存する操作（中断再開と進捗確認用）。"""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    state = {
        "status": status,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "summaries": summaries,
        "final_decision": final,
    }
    (OUTPUT_DIR / "state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def main() -> int:
    """選別から本判定までを宣言どおりに実行し、要約を表示する操作。

    戻り値: 本判定完了なら0、選別停止・無効局・未完了による
    停止なら2。
    副作用: 対局を実行し、結果をdata/a2f-margin500-judgment/へ保存する。
    前提: 開始条件（Mac競合なし、AC電源、caffeinate -i、herdr内）を
    満たしてから実行する。再開時は既存JSONLを検証して続きから対局する。
    選別の勝敗で本判定の条件を変えない。
    """
    summaries: dict[str, object] = {"screening": None, "main": None}
    _write_state(status="screening-running", summaries=summaries, final=None)
    screening = run_card(
        card_name="screening-a2f-margin500-vs-fast",
        candidate_policy=CANDIDATE,
        opponent_policy=OPPONENT,
        pairs=SCREENING_PAIRS,
        seed_base=SCREENING_SEED_BASE,
        output_path=OUTPUT_DIR / "screening.jsonl",
        workers=WORKERS,
        batch_pairs=SCREENING_PAIRS,
        early_stop=False,
        clock_settings=SCREENING_CLOCK,
    )
    summaries["screening"] = screening
    print(json.dumps(screening, ensure_ascii=False), flush=True)

    stop_reason = screening_stop_reason(screening, OUTPUT_DIR / "screening.jsonl")
    counters = screening_counter_summary(OUTPUT_DIR / "screening.jsonl")
    summaries["screening"] = {
        **screening,
        "counters": counters,
        "decision": stop_reason or "screening-confirmed",
    }
    if stop_reason is not None:
        _write_state(status=stop_reason, summaries=summaries, final=None)
        print(f"選別停止条件（{stop_reason}）のため本判定へ進まず報告する", flush=True)
        return 2

    _write_state(status="main-running", summaries=summaries, final=None)
    main_summary = run_card(
        card_name="main-a2f-margin500-vs-fast",
        candidate_policy=CANDIDATE,
        opponent_policy=OPPONENT,
        pairs=MAIN_PAIRS,
        seed_base=MAIN_SEED_BASE,
        output_path=OUTPUT_DIR / "main.jsonl",
        workers=WORKERS,
        batch_pairs=MAIN_BATCH_PAIRS,
        early_stop=True,
        clock_settings=MAIN_CLOCK,
    )
    summaries["main"] = main_summary
    print(json.dumps(main_summary, ensure_ascii=False), flush=True)

    games = int(str(main_summary["games"]))
    invalid = int(str(main_summary["invalid"]))
    if invalid >= 1 and invalid > games * 0.05:
        summaries["main"] = {**main_summary, "decision": None}
        _write_state(status="main-invalid", summaries=summaries, final=None)
        print("本判定で無効局が確定済み局数の5%を超えたため止めて報告する", flush=True)
        return 2

    final = final_decision(
        wins=int(str(main_summary["wins"])),
        draws=int(str(main_summary["draws"])),
        losses=int(str(main_summary["losses"])),
        cap_reached=games >= MAIN_GAMES,
    )
    if final == "continue":
        summaries["main"] = {**main_summary, "decision": None}
        _write_state(status="main-incomplete", summaries=summaries, final=None)
        print("本判定が境界にも上限にも到達していないため結論を確定しない", flush=True)
        return 2
    summaries["main"] = {**main_summary, "decision": final}
    _write_state(status="main-completed", summaries=summaries, final=final)
    print(f"本判定が完了した。最終判定: {final}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
