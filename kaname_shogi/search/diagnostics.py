"""探索診断で使う任意計数データ。"""

from dataclasses import dataclass


@dataclass
class SearchCounters:
    """通常探索の調査入口と静止探索の呼出しを分けて数える可変データ。

    normal_nodesは通常探索が将棋用inspect操作へ入った回数。初期予備手準備と
    静止探索内部の調査は含めない。quiescence_callsは中断を含む静止探索関数への
    有効な呼出し回数。両者を合算して異なる局面数とはみなさない。
    leaf_checksは葉で合法手の有無だけを調べた回数、leaf_terminalsはそのうち
    合法手なし（終端）と判定した回数。候補の発火証拠として使う。
    """

    normal_nodes: int = 0
    quiescence_calls: int = 0
    leaf_checks: int = 0
    leaf_terminals: int = 0
