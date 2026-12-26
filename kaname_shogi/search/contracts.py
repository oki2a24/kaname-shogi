"""局面の種類に依存しない探索操作の契約。"""

from collections.abc import Callable
from dataclasses import dataclass

from ..search_control import SearchControl
from .result import QuiescenceLimit, Score, SearchInterrupted


@dataclass(frozen=True)
class NodeInspection[M]:
    """順序付き手・最大側か否か・終端評価を表す調査結果データ。

    継続時は手がありterminal_scoreはNone。終端時は手が空で評価がある。
    葉専用調査（inspect_leaf）だけは例外で、合法手がある場合も手一覧を
    省いて空にし、terminal_scoreはNoneとする。葉では手一覧を使わない。
    終端評価は静的評価より優先される。局面や手を変更しない。
    """

    moves: tuple[M, ...]
    maximizing: bool
    terminal_score: Score | None


@dataclass(frozen=True)
class SearchOperations[N, M]:
    """局面調査・独立した次局面作成・静的評価の操作を束ねるデータ。

    inspectは副作用なく同じ手順序を返す。advanceは元局面と他枝を変えず、
    evaluateは探索を行わない。各操作の例外は探索からそのまま伝える。
    """

    inspect: Callable[[N], NodeInspection[M]]
    advance: Callable[[N, M], N]
    evaluate: Callable[[N], Score]
    # 葉（残り深さ0、根でない）専用の調査。合法手の有無と終端評価だけを
    # 確定すればよく、movesは全合法手でなくてよい。Noneならinspectを使う。
    inspect_leaf: Callable[[N], NodeInspection[M]] | None = None


@dataclass(frozen=True)
class PreparedRoot[M]:
    """準備完了のデータ。moveは生成順の最初の合法手、Noneは手なし確定。

    入力を変更せず、手の合法性はprepare操作の前提とする。副作用はない。
    """

    move: M | None


@dataclass(frozen=True)
class AdvancedNode[N]:
    """正常適用した次局面のデータ。nodeは元局面・他枝から独立させる。

    入力自体の深い凍結はしない。独立性はadvance操作が担保する。副作用なし。
    """

    node: N


@dataclass(frozen=True)
class ControlledSearchOperations[N, M]:
    """準備・調査・遷移・評価の操作を束ねる不変データ。

    prepareは最初の手確保/手なし確定まで通常停止を保護し、抑制だけ中断する。
    inspect/advanceは目標を適用せず保護もしない。同一の制御を毎回明示して渡す。
    evaluateは開始側視点のScoreを返す。search_leafは終端判定後の通常深さ0でだけ
    呼ばれ、Score・SearchInterrupted・QuiescenceLimitを返す。Noneならevaluateを使う。
    操作は元局面を変えず故障を例外で伝える。データ構築自体に副作用はない。
    Noneを手の値としては使わない。
    """

    prepare: Callable[[N, SearchControl], PreparedRoot[M] | SearchInterrupted]
    inspect: Callable[[N, SearchControl], NodeInspection[M] | SearchInterrupted]
    advance: Callable[[N, M, SearchControl], AdvancedNode[N] | SearchInterrupted]
    evaluate: Callable[[N], Score]
    search_leaf: (
        Callable[
            [N, NodeInspection[M], Score | None, Score | None, SearchControl],
            Score | SearchInterrupted | QuiescenceLimit,
        ]
        | None
    ) = None
    # 葉（残り深さ0、根でない、search_leafなし）専用の調査。
    # 合法手の有無と終端評価だけを確定すればよく、movesは全合法手で
    # なくてよい。Noneならinspectを使う。
    inspect_leaf: (
        Callable[[N, SearchControl], NodeInspection[M] | SearchInterrupted] | None
    ) = None
