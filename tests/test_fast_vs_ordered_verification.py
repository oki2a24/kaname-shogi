"""Fast対Ordered直接対局の実行入口が事前宣言どおりか確認するテスト。"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

SCRIPT_PATH = (
    Path(__file__).resolve().parent.parent
    / "scripts"
    / "run_fast_vs_ordered_verification.py"
)


def _load_script():
    """実行入口スクリプトをモジュールとして読み込む操作。"""
    spec = importlib.util.spec_from_file_location(
        "run_fast_vs_ordered_verification", SCRIPT_PATH
    )
    if spec is None or spec.loader is None:
        raise AssertionError(f"実行入口を読み込めません: {SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _summary(*, wins: int, draws: int, losses: int, invalid: int, games: int):
    """run_card要約の代わりになる最小の辞書を返す読み取り操作。"""
    return {
        "wins": wins,
        "draws": draws,
        "losses": losses,
        "invalid": invalid,
        "games": games,
        "decision": "adopt",
    }


class DeclaredConstantsTest(unittest.TestCase):
    def test_constants_match_predeclaration(self) -> None:
        """why: 並列数・選別ゲート・seed・時計が宣言とずれると、
        速度差そのものを測る条件が結果を見てから変わったことになる。"""
        script = _load_script()
        self.assertEqual(script.CANDIDATE.name, "FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST")
        self.assertEqual(script.OPPONENT.name, "FOUR_PLY_ALPHA_BETA_LV1_ORDERED")
        self.assertEqual(script.WORKERS, 1)
        self.assertEqual(script.SCREENING_PAIRS, 10)
        self.assertEqual(script.SCREENING_SEED_BASE, 2026123200)
        self.assertEqual(script.SCREENING_GATE, 0.30)
        self.assertEqual(script.SCREENING_BATCH_PAIRS, 1)
        self.assertEqual(script.SCREENING_CLOCK.initial_time_ms, 0)
        self.assertEqual(script.SCREENING_CLOCK.byoyomi_ms, 5_000)
        self.assertEqual(script.MAIN_PAIRS, 100)
        self.assertEqual(script.MAIN_SEED_BASE, 2026123300)
        self.assertEqual(script.MAIN_BATCH_PAIRS, 10)
        self.assertEqual(script.MAIN_CLOCK.initial_time_ms, 60_000)
        self.assertEqual(script.MAIN_CLOCK.byoyomi_ms, 10_000)
        self.assertEqual(script.ESTIMATE_FACTOR, 2.864)
        self.assertEqual(script.ESTIMATE_LIMIT_SECONDS, 28_800)
        self.assertEqual(script.OUTPUT_DIR, Path("data/fast-vs-ordered"))


class EstimateTest(unittest.TestCase):
    def test_estimate_formula(self) -> None:
        """why: 本判定見込みは宣言した式（選別合計÷20×200×2.864）で
        出し、8時間上限の判断を実測後に動かさないようにする。"""
        script = _load_script()
        # 2026-12-22玉位置キャッシュ選別1158.1秒なら、本判定実測
        # 33163.9秒とほぼ同じ見込みになる（係数2.864は丸めた値）。
        self.assertAlmostEqual(
            script.estimate_main_seconds(1158.1), 33167.984, delta=0.01
        )
        self.assertEqual(script.estimate_main_seconds(0), 0.0)
        with self.assertRaises(ValueError):
            script.estimate_main_seconds(-1)

    def test_screening_elapsed_total_comes_from_jsonl(self) -> None:
        """why: 選別を再開した回のsummaryのelapsedはその回の壁時間
        だけなので、見込みはJSONL各局のelapsed_seconds合計から出す。"""
        script = _load_script()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "screening.jsonl"
            path.write_text(
                '{"elapsed_seconds": 10.5}\n'
                '{"elapsed_seconds": 20}\n'
                '{"elapsed_seconds": 999',
                encoding="utf-8",
            )
            self.assertEqual(script.screening_elapsed_total(path), 30.5)
            path.write_text('{"outcome": "win"}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                script.screening_elapsed_total(path)


class FinalDecisionTest(unittest.TestCase):
    def test_boundary_and_cap_undecided(self) -> None:
        """why: 200局で境界未到達なら得点率55%以上でも未判定として
        現在の配置を維持し、既存adoption_decisionの上限55%基準を
        この対局へ持ち込まない。"""
        script = _load_script()
        self.assertEqual(
            script.final_decision(wins=90, draws=0, losses=10, cap_reached=False),
            "fast-superior",
        )
        self.assertEqual(
            script.final_decision(wins=10, draws=0, losses=90, cap_reached=False),
            "inspect-before-placement-change",
        )
        self.assertEqual(
            script.final_decision(wins=110, draws=0, losses=90, cap_reached=True),
            "undecided-keep-placement",
        )
        self.assertEqual(
            script.final_decision(wins=100, draws=0, losses=100, cap_reached=True),
            "undecided-keep-placement",
        )
        self.assertEqual(
            script.final_decision(wins=12, draws=0, losses=8, cap_reached=False),
            "continue",
        )


class MainFlowTest(unittest.TestCase):
    def _run_main(self, script, tmp: str, summaries):
        """run_cardを差し替えてmainを実行し、終了コードと状態を返す操作。"""
        script.OUTPUT_DIR = Path(tmp)
        script.run_card = Mock(side_effect=summaries)
        with contextlib.redirect_stdout(io.StringIO()):
            code = script.main()
        state = json.loads((Path(tmp) / "state.json").read_text(encoding="utf-8"))
        return code, state

    def test_screening_stopped_at_gate(self) -> None:
        """why: 選別得点率30%以下では本判定へ進まず、終了コード2と
        状態で選別停止だと分かるようにする。"""
        script = _load_script()
        with tempfile.TemporaryDirectory() as tmp:
            code, state = self._run_main(
                script,
                tmp,
                [_summary(wins=2, draws=0, losses=18, invalid=0, games=20)],
            )
            self.assertEqual(code, 2)
            self.assertEqual(state["status"], "screening-stopped")
            self.assertEqual(
                state["summaries"]["screening"]["decision"], "screening-stopped"
            )
            self.assertEqual(script.run_card.call_count, 1)
            kwargs = script.run_card.call_args.kwargs
            self.assertEqual(kwargs["workers"], 1)
            self.assertEqual(kwargs["batch_pairs"], 1)
            self.assertEqual(kwargs["early_stop"], True)
            self.assertEqual(kwargs["seed_base"], 2026123200)
            self.assertEqual(kwargs["pairs"], 10)

    def test_screening_invalid_stops_even_if_rate_high(self) -> None:
        """why: 選別で無効局が1件でも出たら、得点率にかかわらず
        本判定へ進まず報告できる状態で止める。"""
        script = _load_script()
        with tempfile.TemporaryDirectory() as tmp:
            code, state = self._run_main(
                script,
                tmp,
                [_summary(wins=19, draws=0, losses=0, invalid=1, games=20)],
            )
            self.assertEqual(code, 2)
            self.assertEqual(state["status"], "screening-invalid")
            self.assertEqual(script.run_card.call_count, 1)

    def test_estimate_exceeded_stops_before_main(self) -> None:
        """why: 選別実測からの本判定見込みが8時間を超えたら、
        本判定を自動開始せず本人の判断待ちで止める。"""
        script = _load_script()
        with tempfile.TemporaryDirectory() as tmp:
            lines = "".join('{"elapsed_seconds": 100}\n' for _ in range(20))
            (Path(tmp) / "screening.jsonl").write_text(lines, encoding="utf-8")
            code, state = self._run_main(
                script,
                tmp,
                [_summary(wins=10, draws=0, losses=10, invalid=0, games=20)],
            )
            self.assertEqual(code, 3)
            self.assertEqual(state["status"], "estimate-exceeded")
            self.assertGreater(state["estimate"]["estimated_main_seconds"], 28_800)
            self.assertEqual(script.run_card.call_count, 1)

    def test_main_already_started_skips_estimate_gate_and_undecided(self) -> None:
        """why: 本判定が既に開始済みの再開では見込みゲートで止めず、
        200局境界未到達は未判定として完了扱いにする。"""
        script = _load_script()
        with tempfile.TemporaryDirectory() as tmp:
            lines = "".join('{"elapsed_seconds": 100}\n' for _ in range(20))
            (Path(tmp) / "screening.jsonl").write_text(lines, encoding="utf-8")
            (Path(tmp) / "main.jsonl").write_text("{}\n", encoding="utf-8")
            code, state = self._run_main(
                script,
                tmp,
                [
                    _summary(wins=10, draws=0, losses=10, invalid=0, games=20),
                    _summary(wins=100, draws=0, losses=100, invalid=0, games=200),
                ],
            )
            self.assertEqual(code, 0)
            self.assertEqual(state["status"], "main-completed")
            self.assertEqual(state["final_decision"], "undecided-keep-placement")
            self.assertEqual(
                state["summaries"]["screening"]["decision"], "screening-passed"
            )
            self.assertEqual(
                state["summaries"]["main"]["decision"],
                "undecided-keep-placement",
            )
            self.assertEqual(state["estimate"]["estimate_gate_applied"], False)
            kwargs = script.run_card.call_args.kwargs
            self.assertEqual(kwargs["workers"], 1)
            self.assertEqual(kwargs["batch_pairs"], 10)
            self.assertEqual(kwargs["early_stop"], True)
            self.assertEqual(kwargs["seed_base"], 2026123300)
            self.assertEqual(kwargs["pairs"], 100)

    def test_main_invalid_does_not_fix_conclusion(self) -> None:
        """why: 本判定で無効局が出たら結論を確定せず、無効として
        報告できる状態と終了コード2で止める。"""
        script = _load_script()
        with tempfile.TemporaryDirectory() as tmp:
            lines = "".join('{"elapsed_seconds": 1}\n' for _ in range(20))
            (Path(tmp) / "screening.jsonl").write_text(lines, encoding="utf-8")
            code, state = self._run_main(
                script,
                tmp,
                [
                    _summary(wins=10, draws=0, losses=10, invalid=0, games=20),
                    _summary(wins=60, draws=0, losses=39, invalid=1, games=100),
                ],
            )
            self.assertEqual(code, 2)
            self.assertEqual(state["status"], "main-invalid")
            self.assertIsNone(state["final_decision"])
            self.assertIsNone(state["summaries"]["main"]["decision"])


if __name__ == "__main__":
    unittest.main()
