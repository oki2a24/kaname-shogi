"""探索診断で使う任意計数データ。"""

from dataclasses import dataclass, field


@dataclass
class SearchCounters:
    """通常探索の調査入口と静止探索の呼出しを分けて数える可変データ。

    normal_nodesは通常探索が将棋用inspect操作へ入った回数。初期予備手準備と
    静止探索内部の調査は含めない。quiescence_callsは中断を含む静止探索関数への
    有効な呼出し回数。両者を合算して異なる局面数とはみなさない。
    nmp_attemptsはヌルムーブ剪定の試行を
    (反復深さ, 最大側か, 残り深さ) ごとに試行・成功・失敗で数える。
    f_applicationsは前回反復の応手を根直下で先頭へ移した回数。
    nmp_remaining_two_min_excessは残り深さ2試行の境界超過最小値、
    nmp_remaining_two_suppressed_300_499は境界超過300以上500未満で
    剪定を見送った回数（マージン500の発火証拠）。
    いずれも数えるだけで探索結果を変えない。
    """

    normal_nodes: int = 0
    quiescence_calls: int = 0
    nmp_attempts: dict[tuple[int, bool, int], dict[str, int]] = field(
        default_factory=dict
    )
    f_applications: int = 0
    nmp_remaining_two_min_excess: int | None = None
    nmp_remaining_two_suppressed_300_499: int = 0

    def record_nmp(
        self, iteration_depth: int, maximizing: bool, remaining: int, success: bool
    ) -> None:
        """ヌルムーブ剪定の試行1件を記録する操作。

        引数: iteration_depthは反復深さ、maximizingは試行局面が
        最大側か、remainingは残り深さ、successは剪定が成立したか。
        副作用: nmp_attemptsの該当区分を1増やす。探索結果は変えない。
        """
        counts = self.nmp_attempts.setdefault(
            (iteration_depth, maximizing, remaining),
            {"attempts": 0, "success": 0, "fail": 0},
        )
        counts["attempts"] += 1
        counts["success" if success else "fail"] += 1

    def record_nmp_remaining_two_excess(self, excess: int) -> None:
        """残り深さ2試行の境界超過を記録する操作。

        引数: excessは静的評価が境界を越えた量（0以上）。
        副作用: 最小値を更新する。探索結果は変えない。
        """
        if (
            self.nmp_remaining_two_min_excess is None
            or excess < self.nmp_remaining_two_min_excess
        ):
            self.nmp_remaining_two_min_excess = excess

    def record_nmp_remaining_two_suppressed(self) -> None:
        """境界超過300以上500未満で見送った残り深さ2剪定を数える操作。

        副作用: 見送り回数を1増やす。探索結果は変えない。
        """
        self.nmp_remaining_two_suppressed_300_499 += 1

    def to_record(self) -> dict[str, object]:
        """対局記録へ出す形の辞書を返す読み取り操作。

        戻り値: nmp_attemptsを
        "iter<反復深さ>_<own|opp>_rem<残り深さ>" キーの辞書にし、
        f_applicationsを添えた辞書。ownは最大側（探索開始側）、
        oppは相手側を表す。
        """
        return {
            "nmp_attempts": {
                f"iter{iteration}_{'own' if maximizing else 'opp'}_rem{remaining}": (
                    dict(counts)
                )
                for (iteration, maximizing, remaining), counts in sorted(
                    self.nmp_attempts.items()
                )
            },
            "f_applications": self.f_applications,
            "nmp_remaining_two_min_excess": self.nmp_remaining_two_min_excess,
            "nmp_remaining_two_suppressed_300_499": (
                self.nmp_remaining_two_suppressed_300_499
            ),
        }
