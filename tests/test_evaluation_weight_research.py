"""棋譜を使う安全度係数の調整を検証する。"""

import unittest

from kaname_shogi.evaluation_weight_research import (
    Leaf,
    choose_reply,
    pair_loss,
    update_weight,
)


class WeightResearchTest(unittest.TestCase):
    """小さな探索末尾と損失の例を手計算で検証する。"""

    def test_weighted_learning_preserves_uniform_and_counts_pairs(self):
        """局面の重みを全比較に反映し、均等条件の履歴を保つ。"""
        # why: 重みを無視する実装や、重み倍の比較組数を返す実装を検出する。
        from kaname_shogi import evaluation_weight_research as research

        favorable = ((Leaf(safety=1), Leaf()), (Leaf(safety=1), Leaf()))
        unfavorable = ((Leaf(), Leaf(safety=1)),) * 3
        uniform = research.learn_weighted(lambda _: ((favorable, 1), (unfavorable, 1)))
        self.assertEqual(uniform, research.learn(lambda _: favorable + unfavorable))
        history, reason = research.learn_weighted(
            lambda _: ((favorable, 3), (unfavorable, 1))
        )
        self.assertEqual(history, [research.Update(1, 1, 6, 6, 5)])
        self.assertEqual(reason, "unchanged")
        with self.assertRaisesRegex(ValueError, "比較組"):
            research.learn_weighted(lambda _: (((), 3),))

    def test_training_sample_retains_source_plies(self):
        """進行度に元の棋譜の着手済み手数と総手数を使う。"""
        # why: 採取した局面の番号や、着手後の手数を使う誤りを検出する。
        from types import SimpleNamespace
        from unittest.mock import patch

        from kaname_shogi import evaluation_weight_research as research
        from kaname_shogi.game_record import RecordedMove
        from kaname_shogi.model import Square
        from kaname_shogi.move import BoardMove

        start, end = Square(7, 4), Square(7, 3)
        recorded = RecordedMove(start, end, False)
        record = SimpleNamespace(
            moves=[recorded] * 91, iter_positions=lambda: iter(range(92))
        )
        moves = (BoardMove(start, end, False), BoardMove(end, start, False))
        game = research.InputGame("sample.csa", "digest", "training", record)
        with patch.object(
            research, "collect_candidates", return_value=(moves, ((Leaf(),), (Leaf(),)))
        ):
            samples = list(research.collect_samples([game], research.SampleCounts()))
        self.assertEqual((samples[0].ply, samples[0].total_plies), (20, 91))
        self.assertEqual((samples[-1].ply, samples[-1].total_plies), (90, 91))

    def test_reply_minimizes_original_side_score(self):
        """相手は元の手番の評価を最小にする応手を選ぶ。"""
        # why: 重みの変更で応手が替わり、同点では先の応手を維持する。
        first, second = Leaf(safety=6), Leaf(material=1)
        self.assertIs(choose_reply((first, second), 0), first)
        self.assertIs(choose_reply((first, second), 2), second)
        self.assertIs(choose_reply((first, Leaf()), 0), first)

    def test_terminal_loss_precedes_material(self):
        """相手は指し手側を詰ませる応手を通常点に優先する。"""
        # why: 通常評価で大差があっても詰みの区分を優先する。
        mate = Leaf(terminal=(-1, 0))
        self.assertIs(choose_reply((Leaf(material=-100), mate), 1), mate)

    def test_loss_requires_one_point_margin(self):
        """同点、逆転、目標達成で損失が変わる。"""
        # why: 同点を無損失にする誤りや不足分の符号の誤りを検出する。
        recorded = Leaf(safety=3)
        self.assertEqual(pair_loss(recorded, Leaf(safety=3), 1), 1)
        self.assertEqual(pair_loss(recorded, Leaf(safety=5), 1), 3)
        self.assertEqual(pair_loss(recorded, Leaf(safety=2), 1), 0)

    def test_weight_ties_and_aggregation(self):
        """合計損失の同点は現係数か最小係数で決める。"""
        # why: 第一組だけを見ると係数0を候補に残してしまう。
        zero, safe = Leaf(), Leaf(safety=1)
        pairs = ((zero, zero), (safe, zero))
        self.assertEqual(update_weight(pairs, 3), (3, 1))
        self.assertEqual(update_weight(pairs, 0), (1, 1))
        self.assertEqual(update_weight(pairs, 9), (1, 1))

    def test_empty_training_is_rejected(self):
        """比較組がない場合に係数を選ばない。"""
        # why: 入力不足を損失0の成功として報告する誤りを検出する。
        with self.assertRaisesRegex(ValueError, "比較組"):
            update_weight((), 1)

    def test_training_pairs_exclude_entire_terminal_position(self):
        """終局となる枝が一つでもあれば、その局面を学習から除く。"""
        # why: 最善応手以外の終局が係数の変更で混入することを防ぐ。
        from kaname_shogi.evaluation_weight_research import training_pairs

        a, b = (Leaf(safety=1),), (Leaf(),)
        self.assertEqual(training_pairs((a, b), 0, 1), ((a[0], b[0]),))
        self.assertEqual(training_pairs((a, (*b, Leaf(terminal=(1, 0)))), 0, 1), ())

    def test_learning_stops_on_unchanged_cycle_or_limit(self):
        """更新を反映した末尾選択と三つの停止条件を確認する。"""
        # why: 係数を更新するたびに応手を選び直し、再訪の先で続行しない。
        from unittest.mock import Mock, patch

        from kaname_shogi.evaluation_weight_research import learn

        scenarios = (
            ((1,), "unchanged", (1,)),
            ((2, 1), "revisited", (1, 2)),
            ((2, 3, 4, 5, 6), "limit", (1, 2, 3, 4, 5)),
        )
        for sequence, reason, evaluated in scenarios:
            with self.subTest(reason=reason):
                pairs = Mock(return_value=((Leaf(), Leaf()),))
                with patch(
                    "kaname_shogi.evaluation_weight_research._update_weight",
                    side_effect=[(weight, [1] * 9) for weight in sequence],
                ):
                    history, actual_reason = learn(pairs)
                self.assertEqual(actual_reason, reason)
                self.assertEqual(tuple(step.updated for step in history), sequence)
                self.assertEqual(
                    tuple(call.args[0] for call in pairs.call_args_list), evaluated
                )

    def test_two_ply_matches_existing_search_for_both_sides(self):
        """先後それぞれで候補別の値を既存の全幅探索と照合する。"""
        # why: 元の手番の視点、手順序、探索深さのずれを実局面で検出する。
        from dataclasses import replace

        from kaname_shogi.evaluation_weight_research import collect_candidates
        from kaname_shogi.material_king_safety import (
            KingSafetyWeights,
            evaluate_material_king_safety,
        )
        from kaname_shogi.model import create_initial_position
        from kaname_shogi.search.minimax import search
        from kaname_shogi.search.shogi import make_operations

        position = create_initial_position()
        for _ in range(2):
            perspective = position.side_to_move
            operations = make_operations(perspective)
            operations = replace(
                operations,
                evaluate=lambda leaf, side=perspective: (
                    0,
                    evaluate_material_king_safety(
                        leaf, side, weights=KingSafetyWeights(safety=2)
                    ),
                ),
            )
            reference = search(position, 2, operations)
            moves, candidates = collect_candidates(position)
            scores = tuple(choose_reply(branch, 2).score(2) for branch in candidates)
            self.assertEqual(
                tuple(zip(moves, scores, strict=True)), reference.root_scores
            )
            position = operations.advance(position, reference.move)

    def test_non_mate_terminal_preserves_existing_score(self):
        """詰み以外の終局でも既存の終局値を維持する。"""
        # why: 係数の更新で終局値を通常の静的評価へ変えてしまう誤りを検出する。
        self.assertEqual(Leaf(terminal=(0, -2)).score(8), (0, -2))


class ResearchInputTest(unittest.TestCase):
    """棋譜の入口と選択・最終評価の集計を検証する。"""

    def test_manifest_validates_count_split_and_duplicates(self):
        """名前順の分割、元データのハッシュ、重複を確認する。"""
        # why: ファイルの列挙順や別名コピーで用途が変わる誤りを検出する。
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from unittest.mock import patch

        from kaname_shogi.evaluation_weight_research import load_games

        with TemporaryDirectory() as directory:
            source = Path(directory)
            with self.assertRaisesRegex(ValueError, "96"):
                load_games(source)
            for index in reversed(range(96)):
                (source / f"{index:02}.csa").write_text(str(index), encoding="utf-8")

            def game(text):
                if text == "invalid":
                    raise ValueError("不正手")
                return SimpleNamespace(record=SimpleNamespace(moves=(text,)))

            with patch(
                "kaname_shogi.evaluation_weight_research.read_game", side_effect=game
            ):
                games = load_games(source)
                self.assertEqual(len(games), 96)
                for at, group in (
                    (0, "training"),
                    (47, "training"),
                    (48, "selection"),
                    (71, "selection"),
                    (72, "final"),
                    (95, "final"),
                ):
                    self.assertEqual(games[at].name, f"{at:02}.csa")
                    self.assertEqual(games[at].group, group)
                self.assertEqual(games[0].sha256, sha256(b"0").hexdigest())
                (source / "95.csa").write_text("0", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "重複"):
                    load_games(source)
                (source / "95.csa").write_text("invalid", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "95.csa: 不正手"):
                    load_games(source)

    def test_samples_are_before_21_and_91_and_convert_moves(self):
        """棋譜の手数を着手前局面に対応づけ、駒打ちと成りを保つ。"""
        # why: 一手ずれや棋譜データ型と合法手の不一致を検出する。
        from types import SimpleNamespace

        from kaname_shogi.evaluation_weight_research import sampled_moves
        from kaname_shogi.game_record import RecordedDrop, RecordedMove
        from kaname_shogi.model import BasicPieceType, Square
        from kaname_shogi.move import BoardMove, DropMove

        start, end = Square(7, 4), Square(7, 3)
        move = RecordedMove(start, end, True)
        drop = RecordedDrop(BasicPieceType.PAWN, end)
        moves = [move] * 91
        moves[90] = drop
        record = SimpleNamespace(moves=moves, iter_positions=lambda: iter(range(92)))
        samples = list(sampled_moves(record))
        self.assertEqual([position for position, _ in samples], list(range(20, 91, 10)))
        self.assertEqual(samples[0][1], BoardMove(start, end, True))
        self.assertEqual(samples[-1][1], DropMove(BasicPieceType.PAWN, end))

    def test_selection_and_paired_final_comparison(self):
        """候補選択の同点処理と最終評価の両方向の差を確認する。"""
        # why: 最終評価で候補を選び直したり同じ着手を両側一致に誤算したりしない。
        from kaname_shogi.evaluation_weight_research import Update, summarize

        zero, safe = (Leaf(),), (Leaf(safety=1),)
        always_matches = ((safe, zero), 0)
        branches = ((Leaf(material=1),), (Leaf(safety=7),))
        loses_match = (branches, 0)
        changes_to_match = (branches, 1)
        history = [Update(1, 2, 2, 1, 2)]
        output = summarize(history, [loses_match], [loses_match])
        self.assertEqual(output["weight"], 1)
        output = summarize(
            history,
            [(((Leaf(material=1),), (Leaf(safety=7),)), 1)],
            [loses_match, always_matches, changes_to_match],
        )
        self.assertEqual(output["weight"], 2)
        self.assertEqual(output["final"]["baseline_only"], 1)
        self.assertEqual(output["final"]["selected_only"], 1)
        self.assertEqual(output["final"]["positions"], 3)
        self.assertEqual(
            summarize(
                [*history, Update(2, 3, 2, 0, 2)],
                [changes_to_match],
                [always_matches],
            )["weight"],
            2,
        )
        with self.assertRaisesRegex(ValueError, "候補選択"):
            summarize(history, [], [always_matches])
        with self.assertRaisesRegex(ValueError, "最終評価"):
            summarize(history, [always_matches], [])

    def test_cli_failure_does_not_write_json(self):
        """棋譜96件がそろわない場合は非ゼロ終了する。"""
        # why: 入力不足で標準出力に部分的な集計を出さないことを実入口で確認する。
        import subprocess
        import sys
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "kaname_shogi.evaluation_weight_research",
                    directory,
                ],
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("96件", result.stderr)

    def test_sample_uses_replayed_positions_and_excludes_forced_move(self):
        """再生した着手と局面を探索へ渡し、一択の局面を除く。"""
        # why: 抽出・棋譜着手の照合・分母からの除外が同じ局面に作用することを確かめる。
        from unittest.mock import patch

        from kaname_shogi.evaluation_weight_research import (
            InputGame,
            SampleCounts,
            collect_examples,
            sampled_moves,
        )
        from kaname_shogi.win_curves import read_game

        body = (
            "+7776FU\n-3334FU\n"
            + ("+2838HI\n-8272HI\n+3828HI\n-7282HI\n" * 4)
            + "+2838HI\n-8272HI\n+3828HI\n"
        )
        record = read_game("PI\n+\n" + body).record
        [(position, move)] = sampled_moves(record)
        self.assertEqual(position.side_to_move, record.position_at(20).side_to_move)
        self.assertEqual(
            position.board.piece_at(move.source),
            record.position_at(20).board.piece_at(move.source),
        )
        counts = SampleCounts()
        game = InputGame("test.csa", "digest", "training", record)
        with patch(
            "kaname_shogi.evaluation_weight_research.collect_candidates",
            return_value=((move,), ((Leaf(),),)),
        ):
            self.assertEqual(list(collect_examples([game], counts)), [])
        self.assertEqual(
            (counts.missing_ply, counts.single_move, counts.usable), (7, 1, 0)
        )

    def test_experiment_uses_distinct_groups_in_order(self):
        """係数更新、候補選択、最終評価を別の対局で実行する。"""
        # why: 区分の混入や、最終評価を使った係数選択を検出する。
        from pathlib import Path
        from types import SimpleNamespace
        from unittest.mock import patch

        from kaname_shogi.evaluation_weight_research import InputGame, run

        games = [
            InputGame(group, "digest", group, SimpleNamespace(moves=range(21)))
            for group in ("training", "selection", "final")
        ]
        # 学習と候補選択では2以上を支持し、最終評価では1の方だけが一致する。
        branches = ((Leaf(material=1),), (Leaf(safety=7),))
        answers = [(branches, index) for index in (1, 1, 0)]
        samples = [
            (game.name, answer) for game, answer in zip(games, answers, strict=True)
        ]
        moves = ("first", "second")

        def sample(record):
            index = next(
                index for index, game in enumerate(games) if game.record is record
            )
            name, (_, expected) = samples[index]
            yield 20, name, moves[expected]

        module = "kaname_shogi.evaluation_weight_research"
        with (
            patch(f"{module}.load_games", return_value=games),
            patch(f"{module}._sampled_moves_with_ply", side_effect=sample),
            patch(
                f"{module}.collect_candidates", return_value=(moves, branches)
            ) as search,
        ):
            result = run(Path("unused"))
        self.assertEqual(
            [call.args[0] for call in search.call_args_list],
            ["training", "selection", "final"],
        )
        self.assertEqual(result["updates"][0]["pairs"], 1)
        self.assertEqual(result["weight"], 2)
        self.assertEqual(result["final"]["baseline_only"], 1)
        self.assertEqual(result["final"]["selected_matches"], 0)
