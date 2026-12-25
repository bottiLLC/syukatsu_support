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

"""OpenAI API インフラストラクチャクライアント。

AsyncOpenAI を用いた Responses API および RAG (File/VectorStore) 管理の
実際の通信ロジックをカプセル化します。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any, Final

import structlog
from openai import AsyncOpenAI, NotFoundError, OpenAIError
from openai.types import FileObject, FilePurpose
from openai.types.vector_store import VectorStore
from pydantic import ValidationError

from src.core.errors import translate_api_error
from src.core.resilience import resilient_api_call
from src.models import (
    ResponseRequestPayload,
    RetrievedResponse,
    StreamError,
    StreamIncomplete,
    StreamResponseCreated,
    StreamResult,
    StreamStatusNotice,
    StreamTextDelta,
    StreamUsage,
)

log = structlog.get_logger()

MAX_STREAM_RESUME_ATTEMPTS: Final[int] = 3
STREAM_RESUME_BACKOFF_SECONDS: Final[float] = 1.5
_TERMINAL_EVENT_TYPES: Final[frozenset[str]] = frozenset(
    {"response.completed", "response.failed", "response.incomplete", "response.cancelled", "error"}
)


def _get_field(obj: Any, key: str) -> Any:
    """オブジェクト属性または辞書キーから値を安全に取得します。"""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _get_int_field(obj: Any, key: str) -> int:
    """オブジェクト属性または辞書キーから整数値を安全に取得します。"""
    val = _get_field(obj, key)
    if val is None:
        return 0
    return int(val)


def _extract_usage(response_obj: Any) -> StreamUsage | None:
    """Response オブジェクトから StreamUsage を抽出します。"""
    if not response_obj:
        return None
    usage_obj = _get_field(response_obj, "usage")
    if not usage_obj:
        return None

    input_tokens = _get_int_field(usage_obj, "input_tokens")
    output_tokens = _get_int_field(usage_obj, "output_tokens")
    total_tokens = _get_int_field(usage_obj, "total_tokens")

    input_details = _get_field(usage_obj, "input_tokens_details")
    cached_tokens = _get_int_field(input_details, "cached_tokens")
    cache_write_tokens = _get_int_field(input_details, "cache_write_tokens")

    write_details = _get_field(input_details, "cache_write_tokens_details")
    cache_write_30m_tokens = _get_int_field(write_details, "ttl_30m_tokens")
    cache_write_12h_tokens = _get_int_field(write_details, "ttl_12h_tokens")

    if cache_write_tokens > 0 and cache_write_30m_tokens == 0 and cache_write_12h_tokens == 0:
        cache_write_30m_tokens = cache_write_tokens
    elif cache_write_tokens == 0 and (cache_write_30m_tokens + cache_write_12h_tokens) > 0:
        cache_write_tokens = cache_write_30m_tokens + cache_write_12h_tokens

    return StreamUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        cached_tokens=cached_tokens,
        cache_write_tokens=cache_write_tokens,
        cache_write_30m_tokens=cache_write_30m_tokens,
        cache_write_12h_tokens=cache_write_12h_tokens,
    )


def _extract_output_text(response_obj: Any) -> str:
    """Response オブジェクトから出力テキストを安全に抽出します。"""
    if response_obj is None:
        return ""
    direct = getattr(response_obj, "output_text", None)
    if isinstance(direct, str) and direct:
        return direct
    if isinstance(response_obj, dict):
        dict_text = response_obj.get("output_text")
        if isinstance(dict_text, str) and dict_text:
            return dict_text

    chunks: list[str] = []
    output_items = _get_field(response_obj, "output") or []
    for item in output_items:
        content_parts = _get_field(item, "content") or []
        for part in content_parts:
            part_type = _get_field(part, "type")
            if part_type in ("output_text", "text"):
                text = _get_field(part, "text")
                if isinstance(text, str):
                    chunks.append(text)
    return "".join(chunks)


class OpenAIClient:
    """OpenAI の非同期クライアントをラップし、Responses API と RAG の機能を提供します。"""

    def __init__(self, api_key: str) -> None:
        """OpenAIClient を初期化します。

        Args:
            api_key: OpenAI API キー文字列
        """
        self.api_key = api_key

    def _get_client(self) -> AsyncOpenAI:
        """非同期 OpenAI クライアントインスタンスを生成して返します。"""
        return AsyncOpenAI(api_key=self.api_key)

    # --- Responses API ---

    async def stream_analysis(self, payload: ResponseRequestPayload) -> AsyncGenerator[StreamResult]:
        """リクエストペイロードに基づいて非同期ストリーミング分析を実行します。

        Args:
            payload: Responses API に送信する検証済みリクエストペイロード

        Yields:
            StreamResult: テキスト差分、トークン使用量、またはエラーイベント
        """
        try:
            request_params = payload.model_dump(exclude_none=True, by_alias=True)
            prompt_cache_options = request_params.pop("prompt_cache_options", None)
            if prompt_cache_options is not None:
                extra_body = dict(request_params.get("extra_body") or {})
                extra_body["prompt_cache_options"] = prompt_cache_options
                request_params["extra_body"] = extra_body
            log.info("Starting async stream analysis", model=payload.model)

            async for result in self._execute_stream(request_params):
                yield result

        except Exception as e:
            log.exception("Unexpected error in stream_analysis", error=str(e))
            yield StreamError(message=f"\n[Unexpected Error] 予期せぬエラーが発生しました: {e}")

    @resilient_api_call()
    async def _create_stream(self, client: AsyncOpenAI, request_params: dict[str, Any]) -> Any:
        """OpenAI Responses API ストリームを作成します。"""
        return await client.responses.create(**request_params)

    @resilient_api_call()
    async def _retrieve_raw_response(self, client: AsyncOpenAI, response_id: str) -> Any:
        """OpenAI Responses API から保存済みレスポンスを取得します（追加トークン課金なし）。"""
        return await client.responses.retrieve(response_id)

    @resilient_api_call()
    async def _resume_stream(self, client: AsyncOpenAI, response_id: str, starting_after: int | None = None) -> Any:
        """OpenAI Responses API のバックグラウンドストリームを再開します（追加トークン課金なし）。"""
        if starting_after is not None:
            return await client.responses.retrieve(response_id, stream=True, starting_after=starting_after)
        return await client.responses.retrieve(response_id, stream=True)

    async def _consume_stream(
        self,
        stream: Any,
        *,
        state: dict[str, Any],
    ) -> AsyncGenerator[StreamResult]:
        """ストリームを走査し、イベント変換とカーソル位置・終了状態追跡を行います。"""
        async for event in stream:
            event_type = getattr(event, "type", None)
            if event_type and event_type != "keepalive":
                seq = getattr(event, "sequence_number", None)
                if isinstance(seq, int):
                    state["last_seq"] = seq
            if event_type == "response.created":
                response_obj = getattr(event, "response", None)
                if response_obj and hasattr(response_obj, "id"):
                    state["response_id"] = response_obj.id
            if event_type in _TERMINAL_EVENT_TYPES:
                state["terminal_seen"] = True

            result = self._process_event(event)
            if result:
                yield result

    async def _execute_stream(self, request_params: dict[str, Any]) -> AsyncGenerator[StreamResult]:
        """ストリームイベントを受信・処理し、バックグラウンド時は中断箇所から自動復旧します。"""
        state: dict[str, Any] = {
            "response_id": None,
            "last_seq": None,
            "terminal_seen": False,
        }
        is_background = bool(request_params.get("background", False))

        try:
            async with self._get_client() as client:
                stream = await self._create_stream(client, request_params)
                try:
                    async for result in self._consume_stream(stream, state=state):
                        yield result
                except (OpenAIError, Exception) as stream_err:
                    if is_background and state["response_id"] is not None and not state["terminal_seen"]:
                        log.warning(
                            "Background stream interrupted; attempting zero-cost resume",
                            response_id=state["response_id"],
                            last_seq=state["last_seq"],
                            error=str(stream_err),
                        )
                    else:
                        raise

                if is_background and state["response_id"] is not None and not state["terminal_seen"]:
                    response_id: str = state["response_id"]
                    for attempt in range(1, MAX_STREAM_RESUME_ATTEMPTS + 1):
                        yield StreamStatusNotice(
                            message=(
                                "\n[通信復旧] ストリーム接続が中断されたため、"
                                f"続きを追加課金なしで再接続しています ({attempt}/{MAX_STREAM_RESUME_ATTEMPTS})...\n"
                            )
                        )
                        await asyncio.sleep(STREAM_RESUME_BACKOFF_SECONDS * attempt)
                        try:
                            resumed = await self._resume_stream(
                                client,
                                response_id,
                                starting_after=state["last_seq"],
                            )
                            async for result in self._consume_stream(resumed, state=state):
                                yield result
                            if state["terminal_seen"]:
                                break
                        except Exception as resume_err:
                            log.warning(
                                "Stream resume attempt failed",
                                response_id=response_id,
                                attempt=attempt,
                                last_seq=state["last_seq"],
                                error=str(resume_err),
                            )
                    if not state["terminal_seen"]:
                        yield StreamStatusNotice(
                            message=(
                                "\n[通信中断] 受信が完了しませんでした。"
                                "「再読み込み 🔄」ボタンから追加課金なしで最新の結果を取得できます。\n"
                            )
                        )

        except OpenAIError as e:
            msg = translate_api_error(e)
            yield StreamError(message=f"\n{msg}")
        except ValidationError as e:
            yield StreamError(message=f"\n【バリデーションエラー】 リクエスト形式が不正です: {e}")
        except Exception as e:
            msg = translate_api_error(e)
            yield StreamError(message=f"\n{msg}")

    async def retrieve_response(self, response_id: str) -> RetrievedResponse:
        """サーバー保存済みのレスポンスを無課金で再取得します。"""
        async with self._get_client() as client:
            raw = await self._retrieve_raw_response(client, response_id)
        status = str(_get_field(raw, "status") or "unknown")
        output_text = _extract_output_text(raw)
        usage = _extract_usage(raw)
        incomplete_details = _get_field(raw, "incomplete_details")
        raw_reason = _get_field(incomplete_details, "reason")
        incomplete_reason = str(raw_reason) if raw_reason else None
        err_obj = _get_field(raw, "error")
        err_msg_raw = _get_field(err_obj, "message")
        error_message = str(err_msg_raw) if err_msg_raw else (str(err_obj) if err_obj else None)
        return RetrievedResponse(
            response_id=str(_get_field(raw, "id") or response_id),
            status=status,
            output_text=output_text,
            usage=usage,
            incomplete_reason=incomplete_reason,
            error_message=error_message,
        )

    async def resume_response_stream(
        self, response_id: str, starting_after: int | None = None
    ) -> AsyncGenerator[StreamResult]:
        """既存のバックグラウンドレスポンスストリームを無課金で再開します。"""
        state: dict[str, Any] = {
            "response_id": response_id,
            "last_seq": starting_after,
            "terminal_seen": False,
        }
        try:
            async with self._get_client() as client:
                stream = await self._resume_stream(client, response_id, starting_after=starting_after)
                async for result in self._consume_stream(stream, state=state):
                    yield result
        except OpenAIError as e:
            msg = translate_api_error(e)
            yield StreamError(message=f"\n{msg}")
        except ValidationError as e:
            yield StreamError(message=f"\n【バリデーションエラー】 リクエスト形式が不正です: {e}")
        except Exception as e:
            msg = translate_api_error(e)
            yield StreamError(message=f"\n{msg}")

    async def cancel_response(self, response_id: str) -> str | None:
        """実行中のバックグラウンドレスポンスをキャンセルします（冪等）。"""
        try:
            async with self._get_client() as client:
                res = await client.responses.cancel(response_id)
                return str(getattr(res, "status", ""))
        except OpenAIError as e:
            log.warning("Failed to cancel background response", response_id=response_id, error=str(e))
            return None
        except Exception as e:
            log.warning("Unexpected error cancelling response", response_id=response_id, error=str(e))
            return None

    def _process_event(self, event: Any) -> StreamResult | None:
        """ストリームイベントを適切なドメインモデルに変換します。"""
        event_type = getattr(event, "type", None)
        if not event_type:
            return None

        if event_type == "response.output_text.delta":
            delta_content = getattr(event, "delta", None)
            return StreamTextDelta(delta=delta_content) if delta_content else None

        if event_type == "response.reasoning_text.delta":
            return None

        if event_type == "response.created":
            response_obj = getattr(event, "response", None)
            if response_obj and hasattr(response_obj, "id"):
                return StreamResponseCreated(response_id=response_obj.id)

        elif event_type == "response.completed":
            response_obj = getattr(event, "response", None)
            return _extract_usage(response_obj)

        elif event_type == "response.incomplete":
            response_obj = getattr(event, "response", None)
            incomplete_details = _get_field(response_obj, "incomplete_details")
            reason = _get_field(incomplete_details, "reason")
            return StreamIncomplete(reason=str(reason) if reason else None)

        elif event_type == "response.failed":
            response_obj = getattr(event, "response", None)
            err_obj = _get_field(response_obj, "error")
            msg = _get_field(err_obj, "message") or str(err_obj or "Response generation failed")
            return StreamError(message=f"\n{translate_api_error(Exception(str(msg)))}")

        elif event_type == "error":
            error_obj = getattr(event, "error", None)
            top_msg = getattr(event, "message", None)
            top_code = getattr(event, "code", None)
            if top_msg is not None:
                msg = str(top_msg)
            elif error_obj is not None:
                msg = str(getattr(error_obj, "message", error_obj))
            else:
                msg = "Unknown stream error"
            err_code = top_code if top_code is not None else getattr(error_obj, "code", None)
            err_exc = Exception(msg)
            if err_code:
                err_exc.code = str(err_code)  # type: ignore[attr-defined]
            translated = translate_api_error(err_exc)
            return StreamError(message=f"\n{translated}")

        return None

    # --- RAG: Vector Stores ---

    @resilient_api_call()
    async def _list_vector_stores_raw(self, limit: int = 20) -> list[VectorStore]:
        """リトライ対象となる Vector Store 一覧取得の実処理。"""
        async with self._get_client() as client:
            res = await client.vector_stores.list(limit=limit)
            return list(res.data)

    async def list_vector_stores(self, limit: int = 20) -> list[VectorStore]:
        """Vector Store の一覧を取得します。"""
        try:
            return await self._list_vector_stores_raw(limit=limit)
        except Exception as e:
            log.error("Failed to list vector stores", error=str(e))
            return []

    @resilient_api_call()
    async def create_vector_store(self, name: str) -> VectorStore:
        """新規 Vector Store を作成します。"""
        async with self._get_client() as client:
            return await client.vector_stores.create(name=name)

    @resilient_api_call()
    async def update_vector_store(self, vector_store_id: str, name: str) -> Any:
        """Vector Store の名称を更新します。"""
        async with self._get_client() as client:
            return await client.vector_stores.update(vector_store_id=vector_store_id, name=name)

    @resilient_api_call()
    async def delete_vector_store(self, vector_store_id: str) -> bool:
        """Vector Store を削除します。"""
        async with self._get_client() as client:
            res = await client.vector_stores.delete(vector_store_id=vector_store_id)
            return bool(res.deleted)

    @resilient_api_call()
    async def list_files_in_store(self, vector_store_id: str) -> list[Any]:
        """指定した Vector Store 内のファイル一覧を取得します。"""
        try:
            async with self._get_client() as client:
                res = await client.vector_stores.files.list(vector_store_id=vector_store_id)
                return list(res.data)
        except NotFoundError:
            return []

    @resilient_api_call()
    async def delete_file_from_store(self, vector_store_id: str, file_id: str) -> bool:
        """Vector Store からファイルを登録解除します。"""
        async with self._get_client() as client:
            res = await client.vector_stores.files.delete(vector_store_id=vector_store_id, file_id=file_id)
            return bool(res.deleted)

    # --- RAG: Files ---

    @resilient_api_call()
    async def upload_file(self, file_path: str, purpose: FilePurpose = "assistants") -> FileObject:
        """ローカルファイルを OpenAI Storage にアップロードします。"""
        path_obj = Path(file_path)
        if not path_obj.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        async with self._get_client() as client:
            with path_obj.open("rb") as f:
                res = await client.files.create(file=f, purpose=purpose)
            return res

    @resilient_api_call()
    async def delete_file(self, file_id: str) -> bool:
        """OpenAI Storage 上の物理ファイルを削除します。"""
        async with self._get_client() as client:
            res = await client.files.delete(file_id=file_id)
            return bool(res.deleted)

    @resilient_api_call()
    async def create_file_batch(self, vector_store_id: str, file_ids: list[str]) -> Any:
        """Vector Store に複数ファイルを一括登録（バッチインデックス）します。"""
        async with self._get_client() as client:
            return await client.vector_stores.file_batches.create(vector_store_id=vector_store_id, file_ids=file_ids)

    async def poll_batch_status(
        self, vector_store_id: str, batch_id: str, interval: float = 2.0, max_retries: int = 60
    ) -> str:
        """ファイルバッチのインデックス完了状態をポーリングします。"""
        for _ in range(max_retries):
            try:
                async with self._get_client() as client:
                    batch = await client.vector_stores.file_batches.retrieve(
                        vector_store_id=vector_store_id, batch_id=batch_id
                    )
                    if batch.status in ["completed", "failed", "cancelled"]:
                        return str(batch.status)
                await asyncio.sleep(interval)
            except Exception:
                await asyncio.sleep(interval)
        return "timed_out"
