"""A2+F候補対Fast本判定の実行入口。

条件は docs/plans/2026-12-23-a2f-main-judgment-predeclaration.md の
事前宣言どおりで、本スクリプトに定数として固定する。選別20局は
接続・完局・記録の確認のみで強さの証拠にせず、得点率ゲートは
置かない。本判定は最大200局、20局ごとのSPRT判定で早期終了する。
結果を見てから条件を変えない。不通過・未判定ならLv2を区切り、
再調整・再判定はしない。

開始条件（Round 50終了、Mac競合なし、AC電源、caffeinate -i、
herdrセッション内、振り返り解析と競合しない時刻）は宣言どおり
運用側で満たすこと。本スクリプト自体は対局条件の固定と判定だけを担う。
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

OUTPUT_DIR = Path("data/a2f-main-judgment")
CANDIDATE = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F
OPPONENT = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST
WORKERS = 8

SCREENING_PAIRS = 10
SCREENING_GAMES = SCREENING_PAIRS * 2
# 宣言当初のseed（2026122301系）は過去の強さ順測定データと衝突したため、
# 開始前に未使用のseed帯へ移した（宣言追記参照）。
SCREENING_SEED_BASE = 2026123600
SCREENING_CLOCK = CliClockSettings(initial_time_ms=0, byoyomi_ms=5_000)

MAIN_PAIRS = 100
MAIN_GAMES = MAIN_PAIRS * 2
MAIN_SEED_BASE = 2026123700
MAIN_BATCH_PAIRS = 10
MAIN_CLOCK = CliClockSettings(initial_time_ms=60_000, byoyomi_ms=10_000)


def final_decision(*, wins: int, draws: int, losses: int, cap_reached: bool) -> str:
    """事前宣言の基準で本判定の最終判定を返す読み取り操作。

    引数: wins/draws/lossesは候補（A2+F）視点の勝敗数。
    cap_reachedは上限200局（または実行枠の区切り）に到達したかどうか。
    戻り値: "adopt-a2f-bundle"（SPRT上側境界到達かつ勝ち越し、
    または上限到達時点で得点率55%以上）、"reject-close-lv2"
    （SPRT下側境界到達、または上限到達時点で得点率50%以下）、
    "undecided-close-lv2"（上限到達時点で50%超55%未満）、
    "continue"（境界未到達で上限にも達していない）。
    副作用: なし。
    前提: 通過してもヌルムーブ剪定単独の成功とは呼ばず、
    A2+F束ね全体の成果とする。不通過・未判定ではLv2を区切り、
    再調整・再判定・切り分け対局は行わない。
    """
    rate = score_rate(wins=wins, draws=draws, losses=losses)
    llr = sprt_llr(wins=wins, draws=draws, losses=losses)
    if rate > 0.5 and llr >= SPRT_BOUNDARY:
        return "adopt-a2f-bundle"
    if llr <= -SPRT_BOUNDARY:
        return "reject-close-lv2"
    if cap_reached:
        if rate >= 0.55:
            return "adopt-a2f-bundle"
        if rate <= 0.5:
            return "reject-close-lv2"
        return "undecided-close-lv2"
    return "continue"


def screening_counters_active(path: Path) -> bool:
    """選別記録で候補のF適用とNMP試行が実際に起きたか返す読み取り操作。

    引数: pathは選別JSONL。戻り値: 全局合計でF適用>0かつ
    NMP試行>0ならTrue。副作用: なし。
    前提: 2026-12-23の配線漏れ（候補が動かないまま本判定へ
    進んだ）の再発防止として、両カウンタが0でないことを
    本判定へ進む機械的な条件にする。強さの判定には使わない。
    """
    f_total = 0
    nmp_total = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        f_total += int(row.get("candidate_f_applications") or 0)
        attempts = row.get("candidate_nmp_attempts") or {}
        if isinstance(attempts, dict):
            for counts in attempts.values():
                if isinstance(counts, dict):
                    nmp_total += int(counts.get("attempts") or 0)
    return f_total > 0 and nmp_total > 0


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

    戻り値: 本判定完了なら0、無効局・未完了による停止なら2。
    副作用: 対局を実行し、結果をdata/a2f-main-judgment/へ保存する。
    前提: 開始条件（Round 50終了、Mac競合なし、AC電源、
    caffeinate -i、herdr内、振り返り解析と競合しない時刻）を
    満たしてから実行する。再開時は既存JSONLを検証して続きから対局する。
    選別の勝敗で本判定の条件を変えない。
    """
    summaries: dict[str, object] = {"screening": None, "main": None}
    _write_state(status="screening-running", summaries=summaries, final=None)
    screening = run_card(
        card_name="screening-a2f-vs-fast",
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

    if int(str(screening["invalid"])) >= 1:
        summaries["screening"] = {**screening, "decision": "screening-invalid"}
        _write_state(status="screening-invalid", summaries=summaries, final=None)
        print("選別で無効局が出たため本判定へ進まず報告する", flush=True)
        return 2
    if int(str(screening["games"])) < SCREENING_GAMES:
        summaries["screening"] = {**screening, "decision": "screening-incomplete"}
        _write_state(status="screening-incomplete", summaries=summaries, final=None)
        print("選別が20局に到達していないため本判定へ進まない", flush=True)
        return 2

    if not screening_counters_active(OUTPUT_DIR / "screening.jsonl"):
        summaries["screening"] = {**screening, "decision": "screening-counter-zero"}
        _write_state(status="screening-counter-zero", summaries=summaries, final=None)
        print(
            "選別で候補のF適用またはNMP試行が0のため本判定へ進まず報告する",
            flush=True,
        )
        return 2

    # 要約内のdecisionは既存adoption_decisionの値であり選別では使わない。
    summaries["screening"] = {**screening, "decision": "screening-confirmed"}
    _write_state(status="main-running", summaries=summaries, final=None)
    main_summary = run_card(
        card_name="main-a2f-vs-fast",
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
