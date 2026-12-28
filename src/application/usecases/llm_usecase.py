"""LLM分析の実行とストリーミング管理を担当するユースケースモジュール。

OpenAI API client を利用してストリーミング分析の実行制御およびキャンセルイベント管理を行います。
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncGenerator
from typing import Any

import structlog

from src.infrastructure.openai_client import OpenAIClient
from src.models import (
    ResponseRequestPayload,
    RetrievedResponse,
    StreamError,
    StreamResponseCreated,
    StreamResult,
    StreamStatusNotice,
)

log = structlog.get_logger()


async def _iter_with_cancel(
    stream: AsyncGenerator[StreamResult], cancel_event: asyncio.Event | None
) -> AsyncGenerator[StreamResult]:
    """cancel_event 発火時にイベント待機を即座に打ち切りつつストリームを走査します。"""
    if cancel_event is None:
        async for event in stream:
            yield event
        return

    while True:
        if cancel_event.is_set():
            break
        next_task: asyncio.Task[StreamResult] = asyncio.create_task(stream.__anext__())
        cancel_task: asyncio.Task[bool] = asyncio.create_task(cancel_event.wait())
        try:
            done, pending = await asyncio.wait(
                {next_task, cancel_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)

            if cancel_task in done and next_task not in done:
                break
            try:
                event = next_task.result()
            except StopAsyncIteration:
                break
            if cancel_event.is_set():
                if isinstance(event, StreamResponseCreated):
                    yield event
                break
            yield event
        finally:
            pending_cleanup: list[asyncio.Task[Any]] = []
            if not next_task.done():
                next_task.cancel()
                pending_cleanup.append(next_task)
            if not cancel_task.done():
                cancel_task.cancel()
                pending_cleanup.append(cancel_task)
            if pending_cleanup:
                with contextlib.suppress(Exception):
                    await asyncio.shield(asyncio.gather(*pending_cleanup, return_exceptions=True))


class LLMUseCase:
    """LLMに関するビジネスロジックを実行するユースケースクラス。"""

    def __init__(self, client: OpenAIClient) -> None:
        """LLMUseCase を初期化します。

        Args:
            client: OpenAI インフラストラクチャクライアント
        """
        self.client = client

    async def execute_analysis_stream(
        self, payload: ResponseRequestPayload, cancel_event: asyncio.Event | None = None
    ) -> AsyncGenerator[StreamResult]:
        """ストリーミング分析を実行し、イベントを逐次 yield します。

        Args:
            payload: リクエスト情報
            cancel_event: ユーザーによる処理中断検知用イベント

        Yields:
            StreamResult: テキスト差分・状態通知・エラーイベント
        """
        try:
            start_msg = f"\n[AI ({payload.model})] analyzing...\n（数分から10分程度の時間を要する場合があります。）\n\n"
            yield StreamStatusNotice(message=start_msg)

            stream = self.client.stream_analysis(payload)
            try:
                async for event in _iter_with_cancel(stream, cancel_event):
                    yield event
            finally:
                with contextlib.suppress(Exception):
                    await asyncio.shield(stream.aclose())

        except Exception as e:
            log.exception("LLM stream failed", error=str(e))
            yield StreamError(message=str(e))

    async def retrieve_response(self, response_id: str) -> RetrievedResponse:
        """サーバー保存済みのレスポンスを無課金で再取得します。"""
        return await self.client.retrieve_response(response_id)

    async def resume_response_stream(
        self,
        response_id: str,
        *,
        starting_after: int | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncGenerator[StreamResult]:
        """既存のバックグラウンドレスポンスストリームを無課金で再開します。"""
        try:
            stream = self.client.resume_response_stream(response_id, starting_after=starting_after)
            try:
                async for event in _iter_with_cancel(stream, cancel_event):
                    yield event
            finally:
                with contextlib.suppress(Exception):
                    await asyncio.shield(stream.aclose())
        except Exception as e:
            log.exception("LLM resume stream failed", error=str(e))
            yield StreamError(message=str(e))
