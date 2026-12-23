"""AlphaBeta4Lv1OrderedFast対AlphaBeta4Lv1Ordered直接対局の実行入口。

条件は docs/plans/2026-12-22-fast-vs-ordered-verification-predeclaration.md
の事前宣言どおりで、本スクリプトに定数として固定する。選別20局を
実行し、通過した場合だけ本判定見込みを出してから最大200局の
本判定へ進む。選別停止・無効局・見込み超過では自動で先へ進まない。
結果を見てから条件を変えない。

開始条件（NMP診断とRound 50時間測定の終了、Mac競合なし、AC電源、
caffeinate -i、herdrセッション内）は宣言どおり運用側で満たすこと。
本スクリプト自体は対局条件の固定と判定だけを担う。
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

OUTPUT_DIR = Path("data/fast-vs-ordered")
CANDIDATE = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST
OPPONENT = Policy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED
# 速度そのものが測る対象なので、並列によるCPU競合で読み切れない
# 手を増やさないよう並列数は1に固定する（承認済み）。
WORKERS = 1

SCREENING_PAIRS = 10
SCREENING_GAMES = SCREENING_PAIRS * 2
SCREENING_SEED_BASE = 2026123200
# 選別得点率がこの値以下なら本判定へ進まない（承認済み）。
SCREENING_GATE = 0.30
SCREENING_BATCH_PAIRS = 1
SCREENING_CLOCK = CliClockSettings(initial_time_ms=0, byoyomi_ms=5_000)

MAIN_PAIRS = 100
MAIN_GAMES = MAIN_PAIRS * 2
MAIN_SEED_BASE = 2026123300
MAIN_BATCH_PAIRS = 10
MAIN_CLOCK = CliClockSettings(initial_time_ms=60_000, byoyomi_ms=10_000)

# 本判定見込みの係数。2026-12-22玉位置キャッシュ選別（20局1158.1秒）と
# 本判定（200局33163.9秒）の1局当たり壁時間比である。
ESTIMATE_FACTOR = 2.864
# 見込みがこの秒数（8時間）を超えたら本判定へ進まず判断待ちにする。
ESTIMATE_LIMIT_SECONDS = 28_800


def estimate_main_seconds(screening_elapsed_total_seconds: float) -> float:
    """選別実測から本判定の見込み秒数を返す読み取り操作。

    引数: screening_elapsed_total_secondsは選別20局の
    elapsed_seconds合計。
    戻り値: 合計÷20×200×2.864で計算した見込み秒数。
    例外: 合計が負ならValueError。
    副作用: なし。
    設計理由: 式と係数を宣言どおり固定し、選別結果を見てから
    見込みの出し方を変えないため。
    """
    if screening_elapsed_total_seconds < 0:
        raise ValueError("選別の所要秒合計は負にできません")
    return (
        screening_elapsed_total_seconds / SCREENING_GAMES * MAIN_GAMES * ESTIMATE_FACTOR
    )


def screening_elapsed_total(screening_path: Path) -> float:
    """選別JSONL各局のelapsed_seconds合計を返す読み取り操作。

    引数: screening_pathは選別結果JSON Linesの保存先。
    戻り値: 各局のelapsed_secondsの合計。
    例外: elapsed_secondsのない記録や破損行（末尾の不完全行を除く）
    があればValueError。ファイルがなければFileNotFoundError。
    副作用: なし。
    設計理由: 選別再開時のsummaryのelapsedは再開した回の壁時間
    だけであり既存分を含まないため、見込みはJSONL各局の合計から
    出す。末尾の不完全行は書込中断として無視する（run_cardの
    再開読み込みと同じ扱い）。
    """
    lines = screening_path.read_text(encoding="utf-8").splitlines()
    total = 0.0
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            if index == len(lines) - 1:
                break
            raise ValueError(
                f"選別結果ファイルの{index + 1}行目が破損しています"
            ) from None
        if "elapsed_seconds" not in record:
            raise ValueError("選別結果にelapsed_secondsがありません")
        total += float(record["elapsed_seconds"])
    return total


def final_decision(*, wins: int, draws: int, losses: int, cap_reached: bool) -> str:
    """事前宣言の基準で本判定の最終判定を返す読み取り操作。

    引数: wins/draws/lossesは候補（Fast）視点の勝敗数。
    cap_reachedは上限200局に到達したかどうか。
    戻り値: "fast-superior"（上側境界到達かつ勝ち越し）、
    "inspect-before-placement-change"（下側境界到達。配置変更前に
    配線・時間管理を点検する）、"undecided-keep-placement"
    （200局で境界未到達の未判定。現在の配置を維持する）、
    "continue"（境界未到達で上限にも達していない）。
    副作用: なし。
    前提: 既存adoption_decisionの「上限到達時点で得点率55%以上なら
    採用」という基準はこの対局では使わない。200局で境界へ
    到達しなければ、得点率55%以上でも未判定とする。
    """
    rate = score_rate(wins=wins, draws=draws, losses=losses)
    llr = sprt_llr(wins=wins, draws=draws, losses=losses)
    if rate > 0.5 and llr >= SPRT_BOUNDARY:
        return "fast-superior"
    if llr <= -SPRT_BOUNDARY:
        return "inspect-before-placement-change"
    if cap_reached:
        return "undecided-keep-placement"
    return "continue"


def _has_records(path: Path) -> bool:
    """JSON Linesに記録が1件以上あるかを返す読み取り操作。"""
    if not path.exists():
        return False
    return any(line.strip() for line in path.read_text(encoding="utf-8").splitlines())


def _write_state(
    *,
    status: str,
    summaries: dict[str, object],
    estimate: dict[str, object] | None,
    final: str | None,
) -> None:
    """進捗状態をstate.jsonへ保存する操作（中断再開と進捗確認用）。

    状態・選別と本判定の要約・本判定見込み・最終判定を保存し、
    選別停止・無効・見込み超過・本判定完了を区別できるようにする。
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    state = {
        "status": status,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "summaries": summaries,
        "estimate": estimate,
        "final_decision": final,
    }
    (OUTPUT_DIR / "state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def main() -> int:
    """選別から本判定までを宣言どおりに実行し、要約を表示する操作。

    戻り値: 本判定完了なら0、選別停止または無効局による停止なら2、
    本判定見込みが8時間を超えて本人の判断待ちなら3。
    副作用: 対局を実行し、結果をdata/fast-vs-ordered/へ保存する。
    前提: 開始条件（NMP診断とRound 50時間測定の終了、Mac競合なし、
    AC電源、caffeinate -i、herdrセッション内）を満たしてから実行する。
    再開時は既存JSONLを検証して続きから対局する。本判定が既に
    開始済みなら見込みゲートで止めない。
    """
    summaries: dict[str, object] = {"screening": None, "main": None}
    _write_state(
        status="screening-running", summaries=summaries, estimate=None, final=None
    )
    screening = run_card(
        card_name="screening-fast-vs-ordered",
        candidate_policy=CANDIDATE,
        opponent_policy=OPPONENT,
        pairs=SCREENING_PAIRS,
        seed_base=SCREENING_SEED_BASE,
        output_path=OUTPUT_DIR / "screening.jsonl",
        workers=WORKERS,
        batch_pairs=SCREENING_BATCH_PAIRS,
        early_stop=True,
        clock_settings=SCREENING_CLOCK,
    )
    summaries["screening"] = screening
    print(json.dumps(screening, ensure_ascii=False), flush=True)

    if int(str(screening["invalid"])) >= 1:
        summaries["screening"] = {**screening, "decision": "screening-invalid"}
        _write_state(
            status="screening-invalid", summaries=summaries, estimate=None, final=None
        )
        print("選別で無効局が出たため本判定へ進まず報告する", flush=True)
        return 2
    if int(str(screening["games"])) < SCREENING_GAMES:
        summaries["screening"] = {**screening, "decision": "screening-incomplete"}
        _write_state(
            status="screening-incomplete",
            summaries=summaries,
            estimate=None,
            final=None,
        )
        print("選別が20局に到達していないため本判定へ進まない", flush=True)
        return 2
    rate = score_rate(
        wins=int(str(screening["wins"])),
        draws=int(str(screening["draws"])),
        losses=int(str(screening["losses"])),
    )
    if rate <= SCREENING_GATE:
        summaries["screening"] = {**screening, "decision": "screening-stopped"}
        _write_state(
            status="screening-stopped", summaries=summaries, estimate=None, final=None
        )
        print(f"選別の得点率{rate:.3f}が30%以下のため本判定へ進まない", flush=True)
        return 2

    # 要約内のdecisionは既存adoption_decision（上限55%基準を含む）の
    # 値でありこの対局では使わないため、宣言基準の結果で置き換える。
    summaries["screening"] = {**screening, "decision": "screening-passed"}
    # 見込みはsummaryのelapsedではなくJSONL各局の合計から出す。
    # 選別再開時のsummaryは再開した回の壁時間だけを含むためである。
    elapsed_total = screening_elapsed_total(OUTPUT_DIR / "screening.jsonl")
    estimated = estimate_main_seconds(elapsed_total)
    main_started = _has_records(OUTPUT_DIR / "main.jsonl")
    estimate: dict[str, object] = {
        "screening_elapsed_total_seconds": round(elapsed_total, 3),
        "estimated_main_seconds": round(estimated, 3),
        "limit_seconds": ESTIMATE_LIMIT_SECONDS,
        "factor": ESTIMATE_FACTOR,
        "exceeded": estimated > ESTIMATE_LIMIT_SECONDS,
        "estimate_gate_applied": not main_started,
    }
    if estimated > ESTIMATE_LIMIT_SECONDS and not main_started:
        _write_state(
            status="estimate-exceeded",
            summaries=summaries,
            estimate=estimate,
            final=None,
        )
        print(
            f"本判定見込み{estimated:.1f}秒が8時間（{ESTIMATE_LIMIT_SECONDS}秒）"
            "を超えたため本判定へ進まず本人の判断待ちとする",
            flush=True,
        )
        return 3

    _write_state(
        status="main-running", summaries=summaries, estimate=estimate, final=None
    )
    main_summary = run_card(
        card_name="main-fast-vs-ordered",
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

    if int(str(main_summary["invalid"])) >= 1:
        summaries["main"] = {**main_summary, "decision": None}
        _write_state(
            status="main-invalid", summaries=summaries, estimate=estimate, final=None
        )
        print("本判定で無効局が出たため結論を確定せず報告する", flush=True)
        return 2

    final = final_decision(
        wins=int(str(main_summary["wins"])),
        draws=int(str(main_summary["draws"])),
        losses=int(str(main_summary["losses"])),
        cap_reached=int(str(main_summary["games"])) >= MAIN_GAMES,
    )
    if final == "continue":
        summaries["main"] = {**main_summary, "decision": None}
        _write_state(
            status="main-incomplete", summaries=summaries, estimate=estimate, final=None
        )
        print("本判定が境界にも上限にも到達していないため結論を確定しない", flush=True)
        return 2
    summaries["main"] = {**main_summary, "decision": final}
    _write_state(
        status="main-completed", summaries=summaries, estimate=estimate, final=final
    )
    print(f"本判定が完了した。最終判定: {final}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
