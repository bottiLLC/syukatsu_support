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

"""
リトライおよびエラー処理のデコレータを提供するリジリエンス（回復性）モジュール。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Coroutine
from functools import wraps
from typing import Any, TypeVar

import openai
import structlog
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

log = structlog.get_logger(__name__)

T = TypeVar("T")

_NON_RETRYABLE_RATE_LIMIT_MARKERS = (
    "insufficient_quota",
    "credit_balance_exhausted",
    "organization_usage_limit_exceeded",
    "organization_spend_limit_exceeded",
    "billing_hard_limit_reached",
)


def _is_retryable_exception(exc: BaseException) -> bool:
    """一時的な障害のみをリトライ対象として判定します。"""
    if isinstance(exc, openai.RateLimitError):
        codes: list[str] = []
        attr_code = getattr(exc, "code", None)
        if attr_code:
            codes.append(str(attr_code).lower())
        body = getattr(exc, "body", None)
        if isinstance(body, dict):
            top_code = body.get("code")
            if top_code:
                codes.append(str(top_code).lower())
            err_info = body.get("error")
            if isinstance(err_info, dict):
                nested_code = err_info.get("code")
                if nested_code:
                    codes.append(str(nested_code).lower())
        code = " ".join(codes)
        msg = str(exc).lower()
        return not any(marker in code or marker in msg for marker in _NON_RETRYABLE_RATE_LIMIT_MARKERS)

    return isinstance(
        exc,
        (
            openai.APIConnectionError,
            openai.InternalServerError,
            openai.APITimeoutError,
        ),
    )


def resilient_api_call() -> Callable[[Callable[..., Coroutine[Any, Any, T]]], Callable[..., Coroutine[Any, Any, T]]]:
    """
    OpenAI API の非同期呼び出しに対して、tenacity を使用してリトライロジックを追加し、
    structlog と統合するデコレータ。
    """

    tenacity_retry = retry(
        retry=retry_if_exception(_is_retryable_exception),
        wait=wait_random_exponential(multiplier=1, max=60),
        stop=stop_after_attempt(5),
        before_sleep=before_sleep_log(log, logging.WARNING),
        reraise=True,
    )

    def decorator(func: Callable[..., Coroutine[Any, Any, T]]) -> Callable[..., Coroutine[Any, Any, T]]:
        @wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> T:
            retrying_func = tenacity_retry(func)
            return await retrying_func(*args, **kwargs)

        return wrapper

    return decorator
