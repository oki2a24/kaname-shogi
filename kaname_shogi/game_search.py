"""対局・比較で使う一手方式と四手探索方式の選択境界。"""

from dataclasses import dataclass
from random import Random

from . import movegen
from .model import Position
from .move import Move
from .search import iterative_deepening, shogi
from .search.diagnostics import SearchCounters
from .search.result import ControlledCompletion
from .search_control import SearchControl

_LEGACY_POLICIES = (
    movegen.MoveSelectionPolicy.RANDOM,
    movegen.MoveSelectionPolicy.MATERIAL,
    movegen.MoveSelectionPolicy.TWO_PLY_MATERIAL,
)
_CONTROLLED_ONE_PLY_POLICIES = (
    *_LEGACY_POLICIES,
    movegen.MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE,
    movegen.MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1,
    movegen.MoveSelectionPolicy.MATERIAL_PIECE_THREAT_VALUE_V1,
)
_ONE_PLY_POLICIES = (
    *_LEGACY_POLICIES,
    movegen.MoveSelectionPolicy.MATERIAL_ROOK_MOBILITY,
    movegen.MoveSelectionPolicy.MATERIAL_KING_SAFETY_MATERIAL_ONLY,
    movegen.MoveSelectionPolicy.MATERIAL_KING_SAFETY,
    movegen.MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE_MATERIAL_ONLY,
    movegen.MoveSelectionPolicy.MATERIAL_UNDEFENDED_PIECE,
    movegen.MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V0,
    movegen.MoveSelectionPolicy.MATERIAL_PIECE_THREAT_V1,
    movegen.MoveSelectionPolicy.MATERIAL_PIECE_THREAT_VALUE_V1,
)
_FULL_WIDTH_POLICY = movegen.MoveSelectionPolicy.FOUR_PLY_FULL_WIDTH
_ALPHA_BETA_POLICY = movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA
_LV1_POLICY = movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1
# Lv1手作り評価を使う方式と、その探索深さ上限。深さ4が段階2で接続した
# 既存方式、深さ1〜3が強さ調整の段階（段階は追加方式で旧段階を消さない）。
_LV1_DEPTHS = {
    movegen.MoveSelectionPolicy.ONE_PLY_ALPHA_BETA_LV1: 1,
    movegen.MoveSelectionPolicy.TWO_PLY_ALPHA_BETA_LV1: 2,
    movegen.MoveSelectionPolicy.THREE_PLY_ALPHA_BETA_LV1: 3,
    _LV1_POLICY: 4,
    movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED: 4,
    movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_NMP: 4,
    movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST: 4,
    movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F: 4,
    movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F_MARGIN500: 4,
}
# 手の並び替えを有効化する方式。深さ・評価はAlphaBeta4Lv1と揃え、
# 並び替えだけの効果を分けて測れるようにする。
_ORDERED_POLICIES = frozenset(
    {
        movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED,
        movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_NMP,
        movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST,
        movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F,
        movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F_MARGIN500,
    }
)
# 合法手生成の高速化2件を使わない方式。AlphaBeta4Lv1Orderedだけが
# 高速化なしの速度を保ち、Fast方式（高速化あり）との直接対局で
# 高速化だけの差を測れるようにする。他の方式は従来どおり高速化あり。
_SLOW_MOVEGEN_POLICIES = frozenset(
    {movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED}
)
# ヌルムーブ剪定（パス剪定）を有効化する方式。深さ・評価・並び替えは
# AlphaBeta4Lv1Orderedと揃え、剪定だけの効果を分けて測れるようにする。
_NMP_POLICIES = frozenset(
    {
        movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_NMP,
        movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F,
        movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F_MARGIN500,
    }
)
# A2+F候補方式。Fast基盤に、深さ3反復での残り深さ2剪定禁止（A2）と
# 前回反復の応手再利用（F）を加える。既存方式は変更しない。
_A2F_POLICY = movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F
# A2+Fマージン500候補方式。A2+Fとの差は残り深さ2マージンだけ。
_A2F_MARGIN500_POLICY = (
    movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_LV1_ORDERED_FAST_A2F_MARGIN500
)
_A2F_POLICIES = frozenset({_A2F_POLICY, _A2F_MARGIN500_POLICY})
_QUIESCENCE_DEPTHS = {
    movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q2: 2,
    movegen.MoveSelectionPolicy.FOUR_PLY_ALPHA_BETA_Q4: 4,
}


@dataclass(frozen=True)
class GameSearchResult:
    """対局応答と、計時済みの探索完了情報を組にする不変データ。

    responseは既存の移動候補と完了状態を保持する。search_completionと
    completed_depthは四手制御探索の内部終了状態・最後の完了深さ。
    used_fallbackは完了反復なしの合法予備手を使った場合にTrue。
    used_partialは中断深さで評価済みの最善手を使った場合にTrue。
    副作用なし。positionや乱数を変更しない。
    一手評価方式には探索深さ・予備手情報がないため、その三欄はNoneとする。
    """

    response: movegen.SearchResult
    search_completion: ControlledCompletion | None
    completed_depth: int | None
    used_fallback: bool | None
    used_partial: bool = False
    # 部分採用した中断反復の深さ・前回完了手からの変更有無と、
    # A2+F方式の剪定・応手再利用カウンタ（記録専用）。
    partial_depth: int | None = None
    partial_changed: bool | None = None
    search_counters: dict[str, object] | None = None


def _pruning_for(policy: movegen.MoveSelectionPolicy) -> bool:
    """新方式をpruning値へ変換し、未知値を探索開始前に拒否する。"""
    if policy == _FULL_WIDTH_POLICY:
        return False
    if policy == _ALPHA_BETA_POLICY or policy in _LV1_DEPTHS:
        return True
    raise ValueError("未知の一手選択方針です")


def choose_move(
    position: Position,
    moves: tuple[Move, ...],
    policy: movegen.MoveSelectionPolicy,
    rng: Random,
) -> Move | None:
    """選択方式に応じて、現在局面からコンピュータの一手を返す。

    引数: positionは開始局面、movesは同局面の全合法手、policyは既存三方式・
    駒得/各種評価の一手方式・四手探索方式を表す内部値、rngは一手方式の抽選に使う生成器。
    戻り値: 選択した合法手。合法手なしならNone。
    副作用: 一手方式はmovegen.choose_moveと同じ副作用を持つ。四手探索方式は
    開始側を視点とする探索を行い、rng・position・movesを変更しない。
    前提・設計理由: movesは呼出し側が生成した全合法手。比較専用V0も内部値として
    受け取るため、通常CLI/USIでの公開可否は各入口の選択表で制限する。価値合計V1は
    比較CLIと通常CLI/USIで内部policyを共有し、比較用識別文字列はUSIへ公開しない。
    四手探索は独立した将棋操作セットから深さ1→4で開始し、深さごとの反復・前回最善手を
    共通探索へ委譲する。四手探索では抽選しない。
    時間制御や応答期限は担当しない。
    """
    if policy in _ONE_PLY_POLICIES:
        return movegen.choose_move(position, moves, policy, rng)
    pruning = _pruning_for(policy)
    if not moves:
        return None
    if policy in _LV1_DEPTHS:
        operations = shogi.make_operations(
            position.side_to_move,
            evaluation="lv1",
            move_ordering=policy in _ORDERED_POLICIES,
            null_move_pruning=policy in _NMP_POLICIES,
            fast_movegen=policy not in _SLOW_MOVEGEN_POLICIES,
        )
    else:
        operations = shogi.make_operations(position.side_to_move)
    last = None
    max_depth = _LV1_DEPTHS.get(policy, 4)
    a2f_kwargs = (
        {
            "a2_null_move": True,
            "reuse_root_responses": True,
            "null_remaining_two_margin": (
                500 if policy is _A2F_MARGIN500_POLICY else 300
            ),
        }
        if policy in _A2F_POLICIES
        else {}
    )
    for record in iterative_deepening.search(
        position, max_depth, operations, pruning=pruning, **a2f_kwargs
    ):
        last = record
    if last is None:
        raise ValueError("反復探索から完了記録が返りませんでした")
    return last.result.move


def search_move_detailed(
    position: Position,
    policy: movegen.MoveSelectionPolicy,
    rng: Random,
    control: SearchControl,
) -> GameSearchResult:
    """制御付き方式から一回の探索応答と詳細を返す。

    引数: positionは開始局面、policyは既存三方式・制御付き一手10M+U枚数+V1・
    10M+U価値合計+V1方式・四手探索方式。
    q2/q4は既存最大4手反復へ末端静止探索上限2/4を接続する。
    比較専用V0は通常の時計付き入口で受け付けない。rngは既存方式用、controlは
    呼出し元が所有する一探索分の制御。
    戻り値: 既存応答と、四手探索の内部終了状態・最終完了深さ・予備手使用を持つデータ。
    一手評価方式は詳細を持たないため三欄がNone。
    副作用: 既存三方式と一手10M+U枚数+V1・10M+U価値合計+V1はmovegen.search_moveと同じ。四手探索方式は同じ
    controlで反復探索し、rngを使わない。送信・時計原点・予算生成を行わない。
    前提・設計理由: 対局層の送信責務は呼出し元に保つ。静止探索上限は通常中断応答へ
    変換しつつ詳細側に固有理由を保つ。抑制時は診断用の完了手を復活させない。
    """
    if policy in _CONTROLLED_ONE_PLY_POLICIES:
        return GameSearchResult(
            movegen.search_move(position, policy, rng, control), None, None, None
        )
    additional_depth = _QUIESCENCE_DEPTHS.get(policy)
    if additional_depth is None:
        pruning = _pruning_for(policy)
        if policy in _LV1_DEPTHS:
            operations = shogi.make_controlled_operations(
                position.side_to_move,
                evaluation="lv1",
                move_ordering=policy in _ORDERED_POLICIES,
                null_move_pruning=policy in _NMP_POLICIES,
                fast_movegen=policy not in _SLOW_MOVEGEN_POLICIES,
            )
        else:
            operations = shogi.make_controlled_operations(position.side_to_move)
    else:
        pruning = True
        operations = shogi.make_quiescence_operations(
            position.side_to_move, additional_depth
        )
    counters = SearchCounters() if policy in _A2F_POLICIES else None
    a2f_kwargs = (
        {
            "a2_null_move": True,
            "reuse_root_responses": True,
            "counters": counters,
            "null_remaining_two_margin": (
                500 if policy is _A2F_MARGIN500_POLICY else 300
            ),
        }
        if policy in _A2F_POLICIES
        else {}
    )
    result = iterative_deepening.search_controlled(
        position,
        _LV1_DEPTHS.get(policy, 4),
        operations,
        control,
        pruning=pruning,
        **a2f_kwargs,
    )
    if result.completion in (
        ControlledCompletion.COMPLETE,
        ControlledCompletion.NO_LEGAL_MOVE,
    ):
        completion = movegen.SearchCompletion.COMPLETE
    elif result.completion is ControlledCompletion.STOPPED:
        completion = movegen.SearchCompletion.INTERRUPTED
    elif result.completion is ControlledCompletion.QUIESCENCE_LIMIT:
        completion = movegen.SearchCompletion.INTERRUPTED
    elif result.completion is ControlledCompletion.SUPPRESSED:
        completion = movegen.SearchCompletion.SUPPRESSED
    else:
        raise ValueError("探索結果の終了状態が不正です")
    move = None if completion is movegen.SearchCompletion.SUPPRESSED else result.move
    response = movegen.SearchResult(completion, move)
    used_fallback = (
        result.completion
        in (ControlledCompletion.STOPPED, ControlledCompletion.QUIESCENCE_LIMIT)
        and result.last_completed is None
        and not result.used_evaluated_partial
    )
    return GameSearchResult(
        response,
        result.completion,
        None if result.last_completed is None else result.last_completed.depth,
        used_fallback,
        result.used_evaluated_partial,
        partial_depth=result.interrupted_depth,
        partial_changed=result.partial_changed,
        search_counters=None if counters is None else counters.to_record(),
    )


def search_move(
    position: Position,
    policy: movegen.MoveSelectionPolicy,
    rng: Random,
    control: SearchControl,
) -> movegen.SearchResult:
    """既存呼出し元向けに制御付き探索結果を互換形式で返す。

    引数・副作用は`search_move_detailed`と同じ。
    戻り値: 既存のmovegen.SearchResult。詳細情報が必要な対局記録は詳細入口を使う。
    静止探索上限は既存呼出し元との互換のためINTERRUPTEDへ対応する。
    一度だけ詳細入口を呼び、探索を重複実行しない境界を保つ。
    """
    return search_move_detailed(position, policy, rng, control).response
