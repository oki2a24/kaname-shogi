"""研究Cの入力準備と対局成績の集計を行う。"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from .comparison import GameEndReason, _policy_name, make_schedule
from .comparison_analysis import PairScore
from .comparison_artifact_io import decode_object
from .comparison_io import (
    _json_bytes,
    _scheduled_game_payload,
    _source_sha256,
    atomic_write_json,
    load_config,
    positions_from_bytes,
)
from .comparison_result_io import LoadedComparison, load_completed_comparison
from .comparison_resume import run_lock
from .comparison_seeds import generate_seed_plan, seed_plan_payload
from .evaluation_weight_research import (
    Example,
    InputGame,
    SampleCounts,
    WeightedPairs,
    collect_samples,
    learn_weighted,
    load_games,
    training_pairs,
)
from .game_record import GameRecord, RecordedMove
from .move import BoardMove, DropMove
from .movegen import MoveSelectionPolicy, legal_moves
from .sfen import SfenPosition, format_sfen
from .usi_move import format_usi_move

_REFERENCE_SHA256 = "4da8861ef74a599ce9c69c6e87ad88398035c3c92f5a0263ad7801a50f3edb6b"
_PROFILES = {"uniform": (1, 1, 1), "late": (1, 1, 2), "early": (2, 1, 1)}
_CANDIDATES = ("late", "early")
_PHASES = ("selection", "final")
_MANIFEST = "manifest.json"
_MAX_PLIES = 256
_WORKERS = 4


def progress_band(ply: int, total_plies: int) -> int:
    """着手済み手数から序盤、中盤、終盤を表す0〜2を返す。"""
    if total_plies <= 0 or not 0 <= ply <= total_plies:
        raise ValueError("棋譜の進行度の手数が不正です")
    if 3 * ply < total_plies:
        return 0
    return 1 if 3 * ply < 2 * total_plies else 2


def comparison_representatives(coefficients: dict[str, int]) -> dict[str, str | None]:
    """均等と同じ係数は比較を省き、異なる係数ごとに先の候補IDを返す。"""
    by_coefficient: dict[int, str | None] = {coefficients["uniform"]: None}
    return {
        name: by_coefficient.setdefault(coefficients[name], name)
        for name in _CANDIDATES
    }


def choose_profile(scores: dict[str, PairScore]) -> str | None:
    """得点率下限が50%を超える最高候補を、同点時はlate優先で返す。"""
    qualified = [
        name
        for name in _CANDIDATES
        if name in scores and scores[name].lower > Fraction(1, 2)
    ]
    return max(qualified, key=lambda name: scores[name].lower, default=None)


def _source_inputs(games: Sequence[InputGame]) -> list[dict[str, str]]:
    return [
        {"name": game.name, "sha256": game.sha256, "group": game.group}
        for game in games
    ]


def _setup_moves(record: GameRecord, ply: int) -> list[str]:
    return [
        format_usi_move(
            BoardMove(move.source, move.destination, move.promote)
            if isinstance(move, RecordedMove)
            else DropMove(move.piece_type, move.destination)
        )
        for move in record.moves[:ply]
    ]


def _starting_positions(
    games: Sequence[InputGame],
) -> tuple[dict[str, dict], dict[str, list[dict]]]:
    seen: set[str] = set()
    payloads = {}
    origins = {}
    for phase in _PHASES:
        entries = []
        phase_origins = []
        for game in (game for game in games if game.group == phase):
            for ply in range(16, min(33, len(game.record.moves)), 2):
                position = game.record.position_at(ply)
                sfen = format_sfen(SfenPosition(position, ply + 1))
                key = sfen.rsplit(" ", 1)[0]
                if key in seen or not legal_moves(position):
                    continue
                position_id = f"{phase}-{len(entries) + 1:02d}"
                entries.append(
                    {
                        "id": position_id,
                        "setup_moves": _setup_moves(game.record, ply),
                        "rationale": f"棋譜 {game.name} の{ply}手直後",
                    }
                )
                phase_origins.append(
                    {"id": position_id, "name": game.name, "ply": ply, "sfen": sfen}
                )
                seen.add(key)
                break
            else:
                raise ValueError(f"{game.name}: 重複のない開始局面がありません")
        payloads[phase] = {
            "format": "kaname-shogi-comparison-positions-v1",
            "id": f"research-c-{phase}",
            "positions": entries,
        }
        positions = positions_from_bytes(_json_bytes(payloads[phase]))
        if [position.start_sfen for position in positions] != [
            origin["sfen"] for origin in phase_origins
        ]:
            raise ValueError(f"{phase}: 開始局面の再生結果が採取時と一致しません")
        origins[phase] = phase_origins
    return payloads, origins


def _groups(
    samples: list[tuple[Example, int]], coefficient: int, weights: tuple[int, ...]
) -> WeightedPairs:
    return tuple(
        (training_pairs(candidates, recorded, coefficient), weights[band])
        for (candidates, recorded), band in samples
    )


def _profile_policy(coefficient: int) -> str:
    if type(coefficient) is not int or not 0 <= coefficient <= 8:
        raise ValueError("研究Cの安全度係数は0〜8の整数が必要です")
    return _policy_name(MoveSelectionPolicy[f"RESEARCH_C_SAFETY_{coefficient}"])


def _learn_profiles(games: Sequence[InputGame]) -> dict:
    counts = SampleCounts()
    samples = [
        (sample.example, progress_band(sample.ply, sample.total_plies))
        for sample in collect_samples(
            (game for game in games if game.group == "training"), counts
        )
    ]
    coefficients = {}
    profiles = {}
    for name, weights in _PROFILES.items():
        history, reason = learn_weighted(
            lambda weight, profile=weights: _groups(samples, weight, profile)
        )
        coefficient = history[-1].updated
        coefficients[name] = coefficient
        profiles[name] = {
            "weights": list(weights),
            "coefficient": coefficient,
            "policy": _profile_policy(coefficient),
            "stop_reason": reason,
            "updates": [asdict(update) for update in history],
        }
    by_band = [
        {
            "positions": sum(band == index for _, band in samples),
            "pairs": sum(
                len(candidates) - 1
                for (candidates, _), band in samples
                if band == index
            ),
        }
        for index in range(3)
    ]
    return {
        "profiles": profiles,
        "representatives": comparison_representatives(coefficients),
        "sample_counts": asdict(counts),
        "by_band": by_band,
    }


def _phase_files(output_dir: Path, phase: str) -> tuple[Path, Path]:
    return output_dir / f"{phase}-positions.json", output_dir / f"{phase}-seeds.json"


def _prepare_phase(output_dir: Path, phase: str, payload: dict) -> dict:
    positions_path, seeds_path = _phase_files(output_dir, phase)
    position_bytes = _json_bytes(payload)
    positions = positions_from_bytes(position_bytes)
    digest = sha256(position_bytes).hexdigest()
    seeds = generate_seed_plan(
        tuple(p.position_id for p in positions), digest, 1, "pilot"
    )
    atomic_write_json(positions_path, payload)
    atomic_write_json(seeds_path, seed_plan_payload(seeds))
    # 一局予定は方式名に依存しないので、準備時は異なる仮の方式で組み立てる。
    config = load_config(
        [
            "--baseline",
            "research-c-depth2-safety-0",
            "--candidate",
            "research-c-depth2-safety-1",
            "--positions",
            str(positions_path),
            "--seed-list",
            str(seeds_path),
            "--pairs-per-position",
            "1",
            "--max-plies",
            str(_MAX_PLIES),
            "--workers",
            str(_WORKERS),
            "--output-dir",
            str(output_dir / f"schedule-{phase}"),
        ]
    )
    return {
        "positions_sha256": digest,
        "seeds_sha256": sha256(seeds_path.read_bytes()).hexdigest(),
        "schedule": [_scheduled_game_payload(game) for game in make_schedule(config)],
    }


def prepare(directory: Path, reference: Path, output_dir: Path) -> None:
    """研究Bの入力を照合し、新規保存先に学習履歴と両段階の対局条件を確定する。"""
    reference_bytes = reference.read_bytes()
    if sha256(reference_bytes).hexdigest() != _REFERENCE_SHA256:
        raise ValueError("研究Bの参照JSONのSHA-256が一致しません")
    expected = decode_object(reference_bytes, context="研究Bの参照JSON").get("inputs")
    games = load_games(directory)
    inputs = _source_inputs(games)
    if inputs != expected:
        raise ValueError("研究Bの棋譜名・SHA-256・区分の一覧が一致しません")
    payloads, origins = _starting_positions(games)
    output_dir.mkdir()
    learned = _learn_profiles(games)
    phases = {
        phase: {
            **_prepare_phase(output_dir, phase, payloads[phase]),
            "origins": origins[phase],
        }
        for phase in _PHASES
    }
    atomic_write_json(
        output_dir / _MANIFEST,
        {
            "format": "kaname-shogi-research-c-v1",
            "reference_sha256": _REFERENCE_SHA256,
            "source_sha256": _source_sha256(Path(__file__).resolve().parent),
            "inputs": inputs,
            "settings": {
                "pairs_per_position": 1,
                "max_plies": _MAX_PLIES,
                "workers": _WORKERS,
            },
            "uniform_policy": learned["profiles"]["uniform"]["policy"],
            **learned,
            "phases": phases,
        },
    )


def _read_manifest(output_dir: Path) -> tuple[dict, str]:
    raw = (output_dir / _MANIFEST).read_bytes()
    manifest = decode_object(raw, context="研究Cのmanifest")
    if manifest.get("format") != "kaname-shogi-research-c-v1":
        raise ValueError("研究Cのmanifest形式が不正です")
    profiles = manifest["profiles"]
    if not isinstance(profiles, dict) or profiles.keys() != _PROFILES.keys():
        raise ValueError("研究Cの学習候補の集合が不正です")
    coefficients = {name: profile["coefficient"] for name, profile in profiles.items()}
    for name, profile in profiles.items():
        if profile["weights"] != list(_PROFILES[name]) or profile[
            "policy"
        ] != _profile_policy(coefficients[name]):
            raise ValueError(f"{name}: 学習の重みまたは対局方式が不正です")
    if manifest["uniform_policy"] != profiles["uniform"]["policy"]:
        raise ValueError("均等基準の対局方式が一致しません")
    if manifest["representatives"] != comparison_representatives(coefficients):
        raise ValueError("代表候補が学習後の係数に対応していません")
    if manifest["settings"] != {
        "pairs_per_position": 1,
        "max_plies": _MAX_PLIES,
        "workers": _WORKERS,
    }:
        raise ValueError("研究Cの比較条件が不正です")
    for phase in _PHASES:
        expected = manifest["phases"][phase]
        positions, seeds = _phase_files(output_dir, phase)
        if (
            sha256(positions.read_bytes()).hexdigest() != expected["positions_sha256"]
            or sha256(seeds.read_bytes()).hexdigest() != expected["seeds_sha256"]
        ):
            raise ValueError(
                f"{phase}: 保存済み局面または乱数種のSHA-256が一致しません"
            )
    return manifest, sha256(raw).hexdigest()


def _load_phase(
    output_dir: Path, manifest: dict, phase: str, name: str
) -> LoadedComparison:
    path = output_dir / (f"selection-{name}" if phase == "selection" else "final")
    run = load_completed_comparison(path)
    reference = manifest["phases"][phase]
    config = run.config
    settings = manifest["settings"]
    if (
        _policy_name(run.baseline) != manifest["uniform_policy"]
        or _policy_name(run.candidate) != manifest["profiles"][name]["policy"]
        or sha256(config.positions_json).hexdigest() != reference["positions_sha256"]
        or sha256(config.seed_list_json or b"").hexdigest() != reference["seeds_sha256"]
        or [_scheduled_game_payload(game) for game in run.schedule]
        != reference["schedule"]
        or config.pairs_per_position != settings["pairs_per_position"]
        or config.max_plies != settings["max_plies"]
        or config.workers != settings["workers"]
        or config.move_time_ms is not None
        or run.conditions["source_sha256"] != manifest["source_sha256"]
    ):
        raise ValueError(f"{path.name}: 比較条件が研究Cの予定と一致しません")
    return run


def _bounds(score: PairScore) -> dict[str, str]:
    return {"lower": str(score.lower), "upper": str(score.upper)}


def _score(run: LoadedComparison) -> tuple[PairScore, dict]:
    total = len(run.pair_scores)
    score = PairScore(
        sum((pair.lower for pair in run.pair_scores), Fraction()) / total,
        sum((pair.upper for pair in run.pair_scores), Fraction()) / total,
    )
    counts = dict.fromkeys(("win", "loss", "draw", "unresolved"), 0)
    by_side = {side: counts.copy() for side in ("sente", "gote")}
    for game in run.results:
        if game.winner_policy is not None:
            outcome = "win" if game.winner_policy is run.candidate else "loss"
        else:
            outcome = (
                "draw" if game.reason is GameEndReason.REPETITION else "unresolved"
            )
        counts[outcome] += 1
        by_side[game.schedule.candidate_side.name.lower()][outcome] += 1
    return score, {
        "games": len(run.results),
        "pairs": total,
        "outcomes": counts,
        "by_side": by_side,
        "pair_scores": [
            {"pair_number": index, **_bounds(pair)}
            for index, pair in enumerate(run.pair_scores)
        ],
        "score": _bounds(score),
        "artifacts": dict(run.artifact_hashes),
    }


def _selection(output_dir: Path, manifest: dict, digest: str) -> dict:
    representatives = manifest["representatives"]
    comparisons = {
        name: _score(_load_phase(output_dir, manifest, "selection", name))
        for name in _CANDIDATES
        if representatives[name] == name
    }
    scores = {
        name: comparisons[representative][0]
        for name, representative in representatives.items()
        if representative is not None
    }
    selected = choose_profile(scores)
    status = (
        "selected"
        if selected
        else "no_qualifying_profile"
        if scores
        else "same_coefficient"
    )
    return {
        "manifest_sha256": digest,
        "status": status,
        "selected": selected,
        "selected_policy": manifest["profiles"][selected]["policy"]
        if selected
        else None,
        "candidates": {
            name: {
                "representative": representative,
                "comparison": comparisons[representative][1]
                if representative is not None
                else None,
            }
            for name, representative in representatives.items()
        },
    }


def _save_checked(path: Path, payload: dict) -> None:
    with run_lock(path.parent):
        if path.exists():
            if decode_object(path.read_bytes(), context=path.name) != payload:
                raise ValueError(f"{path.name}: 保存済み結果が再集計と一致しません")
            return
        atomic_write_json(path, payload)


def select(output_dir: Path) -> dict:
    """選定比較を照合し、候補または対局の省略理由を保存する。"""
    manifest, digest = _read_manifest(output_dir)
    result = _selection(output_dir, manifest, digest)
    _save_checked(output_dir / "selection.json", result)
    return result


def summarize_final(output_dir: Path) -> dict:
    """選定と独立した最終比較を照合し、未裁定による得点幅を保存する。"""
    manifest, digest = _read_manifest(output_dir)
    selection = decode_object(
        (output_dir / "selection.json").read_bytes(), context="選定結果"
    )
    if selection != _selection(output_dir, manifest, digest):
        raise ValueError("選定結果が保存局の再集計と一致しません")
    selected = selection["selected"]
    final = None
    if selected is not None:
        score, final = _score(_load_phase(output_dir, manifest, "final", selected))
        half = Fraction(1, 2)
        final["decision"] = (
            "above_half"
            if score.lower > half
            else "below_half"
            if score.upper < half
            else "inconclusive"
        )
    result = {
        "manifest_sha256": digest,
        "selection_status": selection["status"],
        "selected": selected,
        "final": final,
    }
    _save_checked(output_dir / "research-summary.json", result)
    return result


def main(argv: Sequence[str] | None = None) -> None:
    """準備・選定・最終集計を実行し、検証や読込に失敗すれば終了する。"""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    preparation = commands.add_parser("prepare")
    preparation.add_argument("--directory", required=True, type=Path)
    preparation.add_argument("--reference", required=True, type=Path)
    for command in (
        preparation,
        commands.add_parser("select"),
        commands.add_parser("summarize"),
    ):
        command.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            prepare(args.directory, args.reference, args.output_dir)
            result = decode_object(
                (args.output_dir / _MANIFEST).read_bytes(), context="研究Cのmanifest"
            )
        elif args.command == "select":
            result = select(args.output_dir)
        else:
            result = summarize_final(args.output_dir)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"入力・照合エラー: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
