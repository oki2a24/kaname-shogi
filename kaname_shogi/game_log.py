"""通常対局の分析イベントをJSON Lines形式で保存する。"""

import hashlib
import json
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

_FORMAT_VERSION = "kaname-shogi-game-log-v1"
_GIT_TIMEOUT_SECONDS = 2


class GameLogError(OSError):
    """対局ログ保存操作で発生した入出力エラー。"""

    def __init__(self, operation: str, error: BaseException):
        self.operation = operation
        super().__init__(f"対局ログの{operation}に失敗しました: {error}")


class GameLog:
    """一局分のJSON Linesログを排他的に作成・保存する操作。

    引数:
        path: 新規作成するUTF-8 JSON Linesファイルの保存先Path。
    戻り値:
        なし。ファイルハンドルを所有する保存操作を生成する。
    副作用:
        生成時に`x`モードでファイルを作る。既存ファイルは変更しない。
        `write`は一イベントを一行で書き、毎回flushする。`close`は保存先を閉じる。
    例外:
        GameLogError: 作成・符号化・書込・flush・closeが失敗した場合。
    前提条件・設計理由:
        一局一ファイルとし、前回ログの混入や上書きを避ける。OS障害への永続保証はしない。
    """

    def __init__(self, path: Path):
        if not isinstance(path, Path):
            raise TypeError("pathはPathが必要です")
        self.path = path
        try:
            self._stream = path.open("x", encoding="utf-8", newline="\n")
        except OSError as error:
            raise GameLogError("新規ファイル作成", error) from error

    def write(self, event: Mapping[str, object]) -> None:
        """形式版を付けて一イベントを一行で保存し、flushする。

        引数: eventはJSONに変換可能なイベント辞書。
        戻り値: None。
        副作用: ログファイルへ一行を書き、ファイルのflushを呼ぶ。
        例外: GameLogErrorは元のJSON変換・write・flush例外をcauseに持つ。
        計測後に呼び、書込時間を探索消費へ混ぜない。
        """
        if not isinstance(event, Mapping):
            raise TypeError("eventはMappingが必要です")
        value = dict(event)
        value["format"] = _FORMAT_VERSION
        try:
            line = json.dumps(
                value, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            )
            written = self._stream.write(line + "\n")
            if written != len(line) + 1:
                raise OSError("イベント行を完全に書けませんでした")
            self._stream.flush()
        except (OSError, TypeError, ValueError) as error:
            raise GameLogError("イベント保存", error) from error

    def close(self) -> None:
        """ログファイルを閉じ、失敗を保存故障として返す。"""
        try:
            self._stream.close()
        except OSError as error:
            raise GameLogError("ファイル終了", error) from error

    def __enter__(self) -> GameLog:
        return self

    def __exit__(self, exc_type, exc, traceback) -> bool:
        if exc is None:
            self.close()
        else:
            try:
                self.close()
            except GameLogError as close_error:
                exc.add_note(str(close_error))
        return False


def collect_provenance() -> dict[str, object]:
    """Python版と取得可能なGit由来を返す。取得故障は理由付きNoneにする。

    引数なし。戻り値は`python_version`、`git_head`、
    `tracked_worktree_dirty`、`tracked_diff_sha256`、`collection_errors`を持つ辞書。
    Git情報が取れない項目はNone、失敗理由はcollection_errorsへ記録する。
    副作用は最大2秒timeoutのgitコマンド3回。未追跡ファイルの一覧は取得しない。
    diff本文はメモリ内でSHA-256化して破棄し、返却データに含めない。
    前提・設計理由: 来歴の欠落で対局開始を拒否せず、分析に必要なコード識別だけを残す。
    """
    project_root = Path(__file__).resolve().parents[1]
    errors: dict[str, str] = {}

    def run_git(name: str, arguments: tuple[str, ...]) -> bytes | None:
        try:
            completed = subprocess.run(
                ("git", *arguments),
                cwd=project_root,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=_GIT_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            errors[name] = "timeout"
            return None
        except OSError as error:
            errors[name] = type(error).__name__
            return None
        if completed.returncode != 0:
            errors[name] = f"exit_{completed.returncode}"
            return None
        return completed.stdout

    head_data = run_git("git_head", ("rev-parse", "HEAD"))
    status_data = run_git(
        "tracked_worktree_dirty", ("status", "--porcelain", "--untracked-files=no")
    )
    diff_data = run_git("tracked_diff_sha256", ("diff", "--binary", "HEAD", "--"))
    return {
        "python_version": sys.version.split()[0],
        "git_head": None if head_data is None else head_data.decode("utf-8").strip(),
        "tracked_worktree_dirty": None if status_data is None else bool(status_data),
        "tracked_diff_sha256": (
            None if diff_data is None else hashlib.sha256(diff_data).hexdigest()
        ),
        "collection_errors": errors,
    }
