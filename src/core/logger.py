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

"""アプリケーションロギング設定モジュール。

structlog を使用した構造化ロギングのルート設定およびコンソールUTF-8化を行います。
"""

from __future__ import annotations

import contextlib
import logging
import logging.handlers
import sys
from pathlib import Path
from typing import Any, Final

import structlog

from src.core.errors import mask_secrets
from src.core.utils import get_log_dir

DEFAULT_LOG_DIR: Final[Path] = get_log_dir()
DEFAULT_LOG_FILE: Final[Path] = DEFAULT_LOG_DIR / "app.log"
_SUPPRESSED_SOCKET_ERRORS: Final[tuple[str, ...]] = (
    "WinError 10054",
    "WinError 10022",
    "event loop self pipe",
)


class _SafeRotatingFileHandler(logging.handlers.RotatingFileHandler):
    """Windows のファイルロックによるローテーション時の PermissionError を安全に回避するハンドラ。"""

    def doRollover(self) -> None:
        with contextlib.suppress(PermissionError):
            super().doRollover()


def _mask_secrets_processor(
    _logger: Any,
    _method_name: str,
    event_dict: structlog.types.EventDict,
) -> structlog.types.EventDict:
    """構造化ログ内の文字列値から API キー等の機密情報を伏字化します。"""
    for key, value in list(event_dict.items()):
        if isinstance(value, str):
            event_dict[key] = mask_secrets(value)
    return event_dict


class _SuppressBenignSocketErrorFilter(logging.Filter):
    """Windows環境での無害な非同期ソケット切断ログを抑制するフィルタ。"""

    def filter(self, record: logging.LogRecord) -> bool:
        """抑制対象メッセージまたは例外を含まないレコードのみ通過させます。"""
        msg = record.getMessage()
        if any(pattern in msg for pattern in _SUPPRESSED_SOCKET_ERRORS):
            return False

        if record.exc_info and record.exc_info[1] is not None:
            exc = record.exc_info[1]
            if getattr(exc, "winerror", None) in (10022, 10054):
                return False
            if any(pattern in str(exc) for pattern in _SUPPRESSED_SOCKET_ERRORS):
                return False

        return True


def setup_logging(log_file: Path | None = None) -> None:
    """structlog と標準 logging を使用してコンソールおよび ./data/logs/app.log へのロギングを設定します。"""
    # WindowsコンソールでのUnicodeEncodeErrorを防ぐため、標準出力をUTF-8に強制
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        with contextlib.suppress(Exception):
            sys.stdout.reconfigure(encoding="utf-8")

    shared_processors: list[structlog.types.Processor] = [
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        _mask_secrets_processor,
    ]

    file_formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.dev.ConsoleRenderer(colors=False),
        ],
    )
    console_formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.dev.ConsoleRenderer(),
        ],
    )

    noise_filter = _SuppressBenignSocketErrorFilter()

    file_handler: logging.Handler | None = None
    target_log_file = log_file or DEFAULT_LOG_FILE
    try:
        target_log_file.parent.mkdir(parents=True, exist_ok=True)
        fh = _SafeRotatingFileHandler(
            target_log_file,
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        fh.setFormatter(file_formatter)
        fh.addFilter(noise_filter)
        file_handler = fh
    except OSError:
        file_handler = None

    console_handler: logging.StreamHandler[Any] | None = None
    if sys.stdout is not None:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(console_formatter)
        console_handler.addFilter(noise_filter)

    root_logger = logging.getLogger()
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)
        with contextlib.suppress(Exception):
            handler.close()
    root_logger.setLevel(logging.INFO)
    if file_handler is not None:
        root_logger.addHandler(file_handler)
    if console_handler is not None:
        root_logger.addHandler(console_handler)

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )
