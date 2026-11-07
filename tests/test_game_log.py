"""対局分析ログの保存契約を検証する。"""

import hashlib
import io
import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from kaname_shogi.game_log import GameLog, GameLogError, collect_provenance


class _FailingStream(io.StringIO):
    """選んだ保存操作でOSErrorを返すテスト用stream。"""

    failure: str | None = None

    def write(self, value: str) -> int:
        if self.failure == "write":
            raise OSError("write failed")
        return super().write(value)

    def flush(self) -> None:
        if self.failure == "flush":
            raise OSError("flush failed")
        super().flush()

    def close(self) -> None:
        if self.failure == "close":
            raise OSError("close failed")
        super().close()


class GameLogTests(unittest.TestCase):
    def test_writes_utf8_json_lines_in_order_and_flushes_each_event(self):
        """Unicodeイベントを一行ずつ順序通り保存して毎回flushする。

        複数イベントを一行へ連結する誤り、ASCII escapeだけで出す誤り、
        途中イベントのflushを忘れる誤りを検出する。
        """
        with TemporaryDirectory() as directory:
            path = Path(directory) / "game.jsonl"
            try:
                log = GameLog(path)
                log.write({"event": "game_start", "text": "先手"})
                log.write({"event": "game_end", "text": "投了"})
                log.close()
            except NotImplementedError as error:
                self.fail(f"JSON Lines保存操作が未実装です: {error}")

            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)
            self.assertEqual(
                [json.loads(line) for line in lines],
                [
                    {
                        "format": "kaname-shogi-game-log-v1",
                        "event": "game_start",
                        "text": "先手",
                    },
                    {
                        "format": "kaname-shogi-game-log-v1",
                        "event": "game_end",
                        "text": "投了",
                    },
                ],
            )
            self.assertIn("先手", lines[0])

    def test_existing_log_is_preserved(self):
        """既存ログがあれば開けず、既存のバイト列を保つ。

        追記モード・切り詰めモードで既存データを変更する誤りを検出する。
        """
        with TemporaryDirectory() as directory:
            path = Path(directory) / "existing.jsonl"
            path.write_bytes(b"original\n")

            with self.assertRaises(GameLogError):
                GameLog(path)

            self.assertEqual(path.read_bytes(), b"original\n")

    def test_write_failure_keeps_cause(self):
        """書込故障をGameLogErrorとして伝え、元のOSErrorをcauseに保つ。

        I/O故障を握り潰して完全なログのように続行する誤りを検出する。
        """
        stream = _FailingStream()
        stream.failure = "write"
        with patch.object(Path, "open", return_value=stream):
            log = GameLog(Path("ignored.jsonl"))
        with self.assertRaises(GameLogError) as caught:
            log.write({"event": "turn_start"})
        self.assertIsInstance(caught.exception.__cause__, OSError)

    def test_flush_and_close_failures_are_reported(self):
        """flushとcloseの故障を成功扱いせず呼出し側へ返す。

        書込自体だけ検査してバッファ転送・終端故障を隠す誤りを検出する。
        """
        stream = _FailingStream()
        with patch.object(Path, "open", return_value=stream):
            log = GameLog(Path("ignored.jsonl"))
        stream.failure = "flush"
        with self.assertRaises(GameLogError) as caught_flush:
            log.write({"event": "turn_start"})
        self.assertIsInstance(caught_flush.exception.__cause__, OSError)

        stream.failure = "close"
        with self.assertRaises(GameLogError) as caught_close:
            log.close()
        self.assertIsInstance(caught_close.exception.__cause__, OSError)
        stream.failure = None
        stream.close()

    def test_collects_revision_and_only_hashes_tracked_diff(self):
        """来歴はHEAD・追跡状態・diffハッシュだけを返しdiff本文を残さない。

        ローカル差分の内容やuntracked成果物を、分析ログへ保存する誤りを検出する。
        """
        diff = b"sensitive tracked diff"
        responses = (
            subprocess.CompletedProcess([], 0, b"abc123\n", b""),
            subprocess.CompletedProcess([], 0, b" M file.py\n", b""),
            subprocess.CompletedProcess([], 0, diff, b""),
        )
        with (
            patch("kaname_shogi.game_log.subprocess.run", side_effect=responses) as run,
            patch("kaname_shogi.game_log.sys.version", "3.15.test"),
        ):
            provenance = collect_provenance()

        self.assertEqual(provenance["python_version"], "3.15.test")
        self.assertEqual(provenance["git_head"], "abc123")
        self.assertTrue(provenance["tracked_worktree_dirty"])
        self.assertEqual(
            provenance["tracked_diff_sha256"], hashlib.sha256(diff).hexdigest()
        )
        self.assertNotIn(diff.decode(), repr(provenance))
        self.assertEqual(run.call_count, 3)
        status_args = run.call_args_list[1].args[0]
        self.assertEqual(status_args[-1], "--untracked-files=no")
        commands = [" ".join(item.args[0]) for item in run.call_args_list]
        self.assertNotIn("ls-files", " ".join(commands))

    def test_unavailable_git_and_timeouts_are_marked_unknown(self):
        """Git不存在・timeoutでは失敗理由を残し来歴値をunknownにする。

        Gitなしで対局開始を故障扱いにする、または存在しないHEADを作る誤りを検出する。
        """
        with (
            patch(
                "kaname_shogi.game_log.subprocess.run",
                side_effect=FileNotFoundError("git missing"),
            ) as missing_git,
            patch("kaname_shogi.game_log.sys.version", "3.15.test"),
        ):
            unavailable = collect_provenance()
        self.assertEqual(unavailable["python_version"], "3.15.test")
        self.assertIsNone(unavailable["git_head"])
        self.assertIsNone(unavailable["tracked_worktree_dirty"])
        self.assertIsNone(unavailable["tracked_diff_sha256"])
        self.assertEqual(len(unavailable["collection_errors"]), 3)
        self.assertEqual(missing_git.call_count, 3)

        with patch(
            "kaname_shogi.game_log.subprocess.run",
            side_effect=subprocess.TimeoutExpired("git", 2),
        ):
            timed_out = collect_provenance()
        self.assertIsNone(timed_out["git_head"])
        self.assertIn("timeout", repr(timed_out["collection_errors"]))


if __name__ == "__main__":
    unittest.main()
