"""MCTSの一手選択、仮対局、実戦履歴の契約を検証する。"""

import importlib
import random
import unittest
from unittest.mock import patch

from kaname_shogi.game_record import GameRecord
from kaname_shogi.model import Side
from kaname_shogi.movegen import legal_moves
from kaname_shogi.repetition import (
    RepetitionOutcome,
    RepetitionOutcomeKind,
)
from kaname_shogi.search_control import SearchControl, SearchSignal
from kaname_shogi.sfen import parse_sfen
from kaname_shogi.time_management import SearchBudget
from kaname_shogi.usi_move import parse_usi_move

try:
    mcts = importlib.import_module("kaname_shogi.search.mcts")
except ModuleNotFoundError as error:
    if error.name != "kaname_shogi.search.mcts":
        raise
    mcts = None


KINGS = "8k/9/9/9/9/9/9/9/K8 b - 1"
MATE = "3pkp3/3p1p3/4RG3/9/9/9/9/9/K8 b - 1"


class StopOnChoice:
    """プレイアウトで最初に選ぶ合法手を返し、直後に探索を止める。"""

    def __init__(self, control):
        self.control = control
        self.calls = 0

    def choice(self, candidates):
        self.calls += 1
        self.control.request_stop()
        return candidates[0]


class StopAfterRandomChoices:
    """固定seedの合法手列を返し、指定回数の選択後に探索を止める。"""

    def __init__(self, control, seed, stop_at):
        self.control = control
        self.random = random.Random(seed)
        self.stop_at = stop_at
        self.calls = 0

    def choice(self, candidates):
        self.calls += 1
        if self.calls == self.stop_at:
            self.control.request_stop()
        return self.random.choice(candidates)


class ScriptedThenStopChoices:
    """指定した合法手列の後、次の選択で探索を止める乱数境界。"""

    def __init__(self, control, moves):
        self.control = control
        self.moves = iter(moves)

    def choice(self, candidates):
        move = next(self.moves, None)
        if move is None:
            self.control.request_stop()
            return candidates[0]
        if move not in candidates:
            raise AssertionError(f"期待した手が合法候補にありません: {move}")
        return move


class StopBeforeSecondIteration(SearchControl):
    """最初の完了試行の後、次の木探索を始める前に止める。"""

    def __init__(self):
        super().__init__(None, 0, now_ns=lambda: 0)
        self.iteration_boundaries = 0

    def check(self, *, include_target=False, protect_first_legal=False):
        if include_target:
            self.iteration_boundaries += 1
            if self.iteration_boundaries == 2:
                self.request_stop()
        return super().check(
            include_target=include_target,
            protect_first_legal=protect_first_legal,
        )


class MctsTests(unittest.TestCase):
    def _require_implementation(self):
        """未実装APIを読み込み例外ではなく機能不足として失敗させる。"""
        self.assertIsNotNone(mcts, "MCTS探索モジュールが未実装です")
        self.assertTrue(callable(getattr(mcts, "search_mcts", None)))

    @staticmethod
    def _ordinary_record(cycles):
        """安全な玉と先手飛車の通常循環を棋譜へ適用する。"""
        position = parse_sfen("4k4/9/9/9/9/9/9/9/K4R3 b - 1").position
        record = GameRecord(position)
        cycle = (
            parse_usi_move("4i4h"),
            parse_usi_move("5a6a"),
            parse_usi_move("4h4i"),
            parse_usi_move("6a5a"),
        )
        for _ in range(cycles):
            for move in cycle:
                record.apply_move(move.source, move.destination)
        return record, cycle

    @staticmethod
    def _checking_record(cycles):
        """先手飛車が王手を続ける合法循環を棋譜へ適用する。"""
        position = parse_sfen("4k4/9/9/9/9/9/9/9/K4R3 b - 1").position
        record = GameRecord(position)
        cycle = (
            parse_usi_move("4i5i"),
            parse_usi_move("5a4a"),
            parse_usi_move("5i4i"),
            parse_usi_move("4a5a"),
        )
        for _ in range(cycles):
            for move in cycle:
                record.apply_move(move.source, move.destination)
        return record, cycle

    @staticmethod
    def _end_count(result, reason):
        """指定終局理由の完了プレイアウト数を返す。"""
        return dict(result.completed_playouts).get(reason, 0)

    def test_returns_first_legal_move_when_stopped_before_playout(self):
        """探索前に期限切れなら候補順先頭の合法手を返す。

        予備手を確保する前の停止確認で、合法手があるのに応答を失う誤りを検出する。
        """
        # why: 時間切れでも最初に見つけた合法手は応答へ使える必要があるため。
        self._require_implementation()
        record = GameRecord(parse_sfen(KINGS).position)
        candidates = legal_moves(record.current_position)
        control = SearchControl(SearchBudget(0, 0), 0, now_ns=lambda: 0)

        result = mcts.search_mcts(record, candidates, StopOnChoice(control), control)

        self.assertEqual(result.move, candidates[0])
        self.assertEqual(result.interruption, SearchSignal.STOP)
        self.assertEqual(
            tuple(stat.visits for stat in result.root_stats), (0,) * len(candidates)
        )
        self.assertEqual(tuple(stat.move for stat in result.root_stats), candidates)

    def test_suppresses_fallback_when_response_is_suppressed(self):
        """応答抑制では合法予備手も外部へ返さない。

        通常停止の予備手をSUPPRESSでも返し、要求後に応答してしまう誤りを検出する。
        """
        # why: 呼出し側が無応答を要求したときは完了統計より応答抑制を優先するため。
        self._require_implementation()
        record = GameRecord(parse_sfen(KINGS).position)
        candidates = legal_moves(record.current_position)
        control = SearchControl(None, 0, now_ns=lambda: 0)
        control.request_stop(suppress_response=True)

        result = mcts.search_mcts(record, candidates, random.Random(0), control)

        self.assertIsNone(result.move)
        self.assertEqual(result.interruption, SearchSignal.SUPPRESS)
        self.assertEqual(tuple(stat.move for stat in result.root_stats), candidates)

    def test_returns_no_move_when_root_has_no_candidates(self):
        """合法手がない根では予備手を作らず、探索を行わない。

        終局局面で空候補を抽選して例外にしたり、手を捏造したりする誤りを検出する。
        """
        # why: 根に合法手がないときはMCTSの探索対象が存在しないため。
        self._require_implementation()
        record = GameRecord(parse_sfen("9/9/9/9/9/9/9/9/9 b - 1").position)
        control = SearchControl(None, 0, now_ns=lambda: 0)

        result = mcts.search_mcts(record, (), StopOnChoice(control), control)

        self.assertIsNone(result.move)
        self.assertEqual(result.root_stats, ())
        self.assertEqual(result.completed_playouts, ())

    def test_records_repetition_from_actual_game_history(self):
        """実戦履歴を仮着手へつなぎ、5回目の通常千日手を引き分けにする。

        探索開始時に履歴を捨てると、枝内だけでは未到達の5回目を見逃す。
        """
        # why: 仮対局の履歴は開始前の実戦棋譜から連続して判定する必要があるため。
        self._require_implementation()
        record, cycle = self._ordinary_record(3)
        candidates = legal_moves(record.current_position)
        repeated_move = cycle[0]
        other_move = next(move for move in candidates if move != repeated_move)
        control = SearchControl(None, 0, now_ns=lambda: 0)
        rng = ScriptedThenStopChoices(control, cycle[1:])
        before = record.to_payload()

        result = mcts.search_mcts(record, (repeated_move, other_move), rng, control)

        self.assertEqual(
            self._end_count(result, mcts.MctsPlayoutEndReason.REPETITION), 1
        )
        self.assertEqual(result.root_stats[0].move, repeated_move)
        self.assertEqual(result.root_stats[0].score_total, 1)
        self.assertEqual(result.root_stats[0].visits, 1)
        self.assertEqual(record.to_payload(), before)

    def test_inverts_reward_for_opponent_turn(self):
        """連続王手で相手が勝つ仮対局を根側の敗北0点として逆伝播する。

        結果を直前の着手側の勝ちとして加算すると、探索木の相手番で勝敗が逆転する。
        """
        # why: 終局者の側ではなく、対局の根側から見た勝敗を更新値にするため。
        self._require_implementation()
        record, cycle = self._checking_record(2)
        candidates = legal_moves(record.current_position)
        checking_move = cycle[0]
        other_move = next(move for move in candidates if move != checking_move)
        control = SearchControl(None, 0, now_ns=lambda: 0)

        result = mcts.search_mcts(
            record,
            (checking_move, other_move),
            ScriptedThenStopChoices(control, cycle[1:]),
            control,
        )

        self.assertEqual(
            self._end_count(result, mcts.MctsPlayoutEndReason.PERPETUAL_CHECK_LOSS),
            1,
        )
        self.assertEqual(result.root_stats[0].move, checking_move)
        self.assertEqual(result.root_stats[0].score_total, 0)

    def test_discards_incomplete_playout_on_stop(self):
        """プレイアウト中の停止で訪問数と得点を増やさない。

        最後に選ばれた手を完了結果と誤認して逆伝播する誤りを検出する。
        """
        # why: 未完了試行を統計へ加えると、時計停止の位置で結果が変わるため。
        self._require_implementation()
        record = GameRecord(parse_sfen(KINGS).position)
        candidates = legal_moves(record.current_position)
        control = SearchControl(None, 0, now_ns=lambda: 0)
        rng = StopOnChoice(control)

        result = mcts.search_mcts(record, candidates[:1], rng, control)

        self.assertEqual(result.interruption, SearchSignal.STOP)
        self.assertEqual(result.move, candidates[0])
        self.assertEqual(result.root_stats[0].visits, 0)
        self.assertEqual(result.root_stats[0].score_total, 0)
        self.assertEqual(result.completed_playouts, ())

    def test_discards_expansion_terminal_when_deadline_expires_during_inspection(self):
        """展開直後の詰み調査中に期限へ達した試行を統計へ加えない。

        合法手生成の最中に期限が切れても、終局結果を完了試行と誤認する経路を検出する。
        """
        # why: 期限後に確定した終局を根候補の勝率へ混ぜないため。
        self._require_implementation()
        record = GameRecord(parse_sfen(MATE).position)
        mate_move = parse_usi_move("5c5b")
        now = [0]
        control = SearchControl(SearchBudget(1, 1), 0, now_ns=lambda: now[0])
        original_legal_moves = legal_moves

        def inspect_after_deadline(position):
            moves = original_legal_moves(position)
            now[0] = 1_000_000
            return moves

        with patch.object(mcts, "legal_moves", side_effect=inspect_after_deadline):
            result = mcts.search_mcts(record, (mate_move,), random.Random(0), control)

        self.assertEqual(result.interruption, SearchSignal.STOP)
        self.assertEqual(result.root_stats[0].visits, 0)
        self.assertEqual(result.root_stats[0].score_total, 0)
        self.assertEqual(result.completed_playouts, ())

    def test_discards_playout_terminal_when_deadline_expires_during_inspection(self):
        """プレイアウト中の終局判定が期限後なら試行を統計へ加えない。

        展開後のランダム着手で終局を検出した場合も期限を再確認する契約を検証する。
        """
        # why: 探索木の展開・プレイアウトの双方で期限前の結果だけを逆伝播するため。
        self._require_implementation()
        record = GameRecord(parse_sfen(KINGS).position)
        candidates = legal_moves(record.current_position)
        now = [0]
        control = SearchControl(SearchBudget(1, 1), 0, now_ns=lambda: now[0])
        original_inspect = mcts._inspect_after_move
        inspect_calls = 0

        def inspect_then_expire(position, repetition, plies):
            nonlocal inspect_calls
            inspect_calls += 1
            if inspect_calls == 1:
                return original_inspect(position, repetition, plies)
            now[0] = 1_000_000
            return (), mcts._PlayoutOutcome(
                mcts.MctsPlayoutEndReason.NO_LEGAL_MOVE,
                Side.SENTE,
            )

        with patch.object(mcts, "_inspect_after_move", side_effect=inspect_then_expire):
            result = mcts.search_mcts(record, candidates[:1], random.Random(0), control)

        self.assertEqual(inspect_calls, 2)
        self.assertEqual(result.interruption, SearchSignal.STOP)
        self.assertEqual(result.root_stats[0].visits, 0)
        self.assertEqual(result.root_stats[0].score_total, 0)
        self.assertEqual(result.completed_playouts, ())

    def test_uses_fixed_playout_limit_and_records_half_point(self):
        """固定seedの非終局仮対局を256手で0.5点の打ち切りとして数える。

        上限後の手を実引き分け・勝敗へ混ぜたり、256手より早く切る誤りを検出する。
        """
        # why: 完了試行数と実際の引き分けを別々に集計する条件を守るため。
        self._require_implementation()
        start = parse_sfen(
            "lnsgkgsnl/1r5b1/p1ppppppp/9/9/9/P1PPPPPPP/1B5R1/LNSGKGSNL b - 1"
        ).position
        record = GameRecord(start)
        candidates = legal_moves(start)
        control = SearchControl(None, 0, now_ns=lambda: 0)
        rng = StopAfterRandomChoices(control, seed=0, stop_at=256)

        result = mcts.search_mcts(record, candidates[:2], rng, control)

        self.assertEqual(rng.calls, 256)
        self.assertEqual(
            self._end_count(result, mcts.MctsPlayoutEndReason.PLY_LIMIT), 1
        )
        self.assertEqual(result.root_stats[0].visits, 1)
        self.assertEqual(result.root_stats[0].score_total, 1)

    def test_checkmate_after_playout_limit_takes_precedence(self):
        """上限と同時に詰みが成立したら、0.5点ではなく詰み勝ちを記録する。

        手数上限の判定を終局判定より先に行うと、確定した勝敗を引き分け扱いにする。
        """
        # why: 仮対局の最後に確定した将棋終局は手数上限より優先するため。
        self._require_implementation()
        record = GameRecord(parse_sfen(MATE).position)
        mate_move = parse_usi_move("5c5b")
        other_move = next(
            move for move in legal_moves(record.current_position) if move != mate_move
        )
        control = StopBeforeSecondIteration()

        with patch.object(mcts, "MAX_PLAYOUT_PLIES", 1):
            result = mcts.search_mcts(
                record,
                (mate_move, other_move),
                random.Random(0),
                control,
            )

        self.assertEqual(
            self._end_count(result, mcts.MctsPlayoutEndReason.CHECKMATE), 1
        )
        self.assertEqual(
            self._end_count(result, mcts.MctsPlayoutEndReason.PLY_LIMIT), 0
        )
        self.assertEqual(result.root_stats[0].score_total, 2)

    def test_records_unresolved_double_perpetual_check_as_draw(self):
        """双方連続王手を勝者なしの0.5点として扱う。

        未裁定結果へ一方の勝者を推測して、MCTSの平均成績を歪める誤りを検出する。
        """
        # why: 比較対局と同じく、双方連続王手の結果から勝者を補わないため。
        self._require_implementation()
        outcome = mcts._repetition_outcome(
            RepetitionOutcome(RepetitionOutcomeKind.UNRESOLVED_DOUBLE_PERPETUAL_CHECK)
        )

        self.assertEqual(
            outcome.reason,
            mcts.MctsPlayoutEndReason.UNRESOLVED_DOUBLE_PERPETUAL_CHECK,
        )
        self.assertIsNone(outcome.winner)
        self.assertEqual(mcts._score_for_winner(outcome.winner, Side.SENTE), 1)

    def test_uct_uses_opponent_view_of_root_average(self):
        """相手番では根側平均を反転し、相手にとっての好結果を優先する。

        UCT値へ根側の平均だけを使うと、相手が不利な結果を選ぶ誤りを検出する。
        """
        # why: 木の各ノードではその局面の手番側から枝の価値を比較するため。
        self._require_implementation()
        root_turn = mcts._uct_score(
            0.25,
            8,
            4,
            parent_side=Side.SENTE,
            root_side=Side.SENTE,
        )
        opponent_turn = mcts._uct_score(
            0.25,
            8,
            4,
            parent_side=Side.GOTE,
            root_side=Side.SENTE,
        )

        self.assertAlmostEqual(opponent_turn - root_turn, 0.5)

    def test_ranks_root_stats_by_visits_mean_then_candidate_order(self):
        """訪問数、平均得点、候補順の優先順位で根統計を並べる。

        平均得点を訪問数より優先したり、同じ値の候補順を不安定にする誤りを検出する。
        """
        # why: 次段の静止探索が同じ基準で上位二手を選べるようにするため。
        self._require_implementation()
        position = parse_sfen(
            "lnsgkgsnl/1r5b1/p1ppppppp/9/9/9/P1PPPPPPP/1B5R1/LNSGKGSNL b - 1"
        ).position
        candidates = legal_moves(position)[:4]
        root = mcts._Node(position, None, candidates)
        root.children = [
            mcts._Node(position, move, (), visits=visits, score_total=score_total)
            for move, visits, score_total in zip(
                candidates,
                (5, 5, 7, 5),
                (4, 8, 0, 8),
                strict=True,
            )
        ]

        stats = mcts._rank_root_moves(root, candidates)

        self.assertEqual(
            tuple(stat.move for stat in stats),
            (candidates[2], candidates[1], candidates[3], candidates[0]),
        )


if __name__ == "__main__":
    unittest.main()
