# Copyright (C) 2026 合同会社ぼっち (bottiLLC)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""ロギング設定モジュールの単体テスト。"""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path

import pytest
import structlog

from src.core.logger import DEFAULT_LOG_FILE, setup_logging


def test_default_log_file_is_isolated_under_data_logs() -> None:
    """デフォルトのログ出力先が ./data/logs/app.log に隔離されていることを検証します。"""
    assert DEFAULT_LOG_FILE.name == "app.log"
    assert DEFAULT_LOG_FILE.parent.name == "logs"
    assert DEFAULT_LOG_FILE.parent.parent.name == "data"


def test_setup_logging_writes_to_rotating_file_and_suppresses_benign_socket_errors(tmp_path: Path) -> None:
    """setup_logging が RotatingFileHandler を構築し、ファイル出力とノイズ抑制を行うことを検証します。"""
    log_path = tmp_path / "logs" / "app.log"
    setup_logging(log_file=log_path)

    root_logger = logging.getLogger()
    file_handlers = [h for h in root_logger.handlers if isinstance(h, logging.handlers.RotatingFileHandler)]
    assert len(file_handlers) == 1

    log = structlog.get_logger("test_logger")
    log.info("logger_initialized", status="ok")
    logging.getLogger("asyncio").error("WinError 10054 connection reset")
    logging.getLogger("asyncio").error("event loop self pipe broken")

    for handler in root_logger.handlers:
        handler.flush()

    assert log_path.exists()
    content = log_path.read_text(encoding="utf-8")
    assert "logger_initialized" in content
    assert "WinError 10054" not in content
    assert "event loop self pipe" not in content


def test_setup_logging_handles_none_stdout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """GUI EXE起動時のように sys.stdout が None でもファイルログのみ構成できることを検証します。"""
    monkeypatch.setattr("sys.stdout", None)
    log_path = tmp_path / "logs" / "gui_app.log"
    setup_logging(log_file=log_path)

    root_logger = logging.getLogger()
    stream_only = [
        h
        for h in root_logger.handlers
        if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.handlers.RotatingFileHandler)
    ]
    assert len(stream_only) == 0

    structlog.get_logger("gui_test").info("gui_started")
    for handler in root_logger.handlers:
        handler.flush()

    assert log_path.exists()
    assert "gui_started" in log_path.read_text(encoding="utf-8")


def test_setup_logging_suppresses_winerror_10022_in_exc_info(tmp_path: Path) -> None:
    """ProactorEventLoop 終了時の WinError 10022 が exc_info 経由でも抑制されることを検証します。"""
    log_path = tmp_path / "logs" / "app.log"
    setup_logging(log_file=log_path)

    asyncio_logger = logging.getLogger("asyncio")
    try:
        raise OSError("[WinError 10022] 無効な引数が提供されました。")
    except OSError as exc:
        asyncio_logger.error(
            "Exception in callback _ProactorBasePipeTransport._call_connection_lost()",
            exc_info=(type(exc), exc, exc.__traceback__),
        )

    for handler in logging.getLogger().handlers:
        handler.flush()

    content = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    assert "WinError 10022" not in content
    assert "_ProactorBasePipeTransport._call_connection_lost" not in content


def test_setup_logging_survives_file_handler_oserror_and_masks_secrets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ログファイル作成失敗時でもコンソールログと structlog が維持され、秘密情報がマスクされることを検証します。"""

    def fail_mkdir(self: Path, *args: object, **kwargs: object) -> None:
        raise PermissionError("read-only dir")

    monkeypatch.setattr(Path, "mkdir", fail_mkdir)
    setup_logging(log_file=tmp_path / "blocked" / "app.log")

    root_logger = logging.getLogger()
    assert any(isinstance(h, logging.StreamHandler) for h in root_logger.handlers)

    # Restore mkdir for normal log masking verification
    monkeypatch.undo()
    log_path = tmp_path / "mask" / "app.log"
    setup_logging(log_file=log_path)
    structlog.get_logger("mask_test").info(
        "leaked",
        detail="key=sk-proj-SECRET1234567890 auth=Bearer tok_secret_value_999",
    )
    for handler in logging.getLogger().handlers:
        handler.flush()
    log_content = log_path.read_text(encoding="utf-8")
    assert "sk-proj-SECRET1234567890" not in log_content
    assert "tok_secret_value_999" not in log_content
