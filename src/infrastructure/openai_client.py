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
from openai import APIConnectionError, APITimeoutError, AsyncOpenAI, NotFoundError, OpenAIError
from openai.types import FileObject, FilePurpose
from openai.types.vector_store import VectorStore
from pydantic import ValidationError

from src.core.errors import translate_api_error
from src.core.resilience import _is_retryable_exception, resilient_api_call
from src.models import (
    ResponseRequestPayload,
    RetrievedResponse,
    StreamCancelled,
    StreamError,
    StreamIncomplete,
    StreamResponseCreated,
    StreamResult,
    StreamTextDelta,
    StreamUsage,
)

log = structlog.get_logger()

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
        """非同期 OpenAI クライアントインスタンスを生成して返します（SDK暗黙リトライを完全無効化）。"""
        return AsyncOpenAI(api_key=self.api_key, max_retries=0)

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

    async def _create_stream(self, client: AsyncOpenAI, request_params: dict[str, Any]) -> Any:
        """OpenAI Responses API ストリームを作成します（二重課金防止のため自動リトライ禁止）。"""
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
        """ストリームイベントを受信・処理します（自動課金再送は一切行わず、切断時は案内して終了します）。"""
        state: dict[str, Any] = {
            "response_id": None,
            "last_seq": None,
            "terminal_seen": False,
        }

        try:
            async with self._get_client() as client:
                stream = await self._create_stream(client, request_params)
                async for result in self._consume_stream(stream, state=state):
                    yield result
                if state["response_id"] is not None and not state["terminal_seen"]:
                    yield StreamError(
                        message="\n通信が切断されました。追加課金なしで結果を取得するには『再読み込み 🔄』を押してください。\n"
                    )
        except ValidationError as e:
            yield StreamError(message=f"\n【バリデーションエラー】 リクエスト形式が不正です: {e}")
        except Exception as e:
            if state["response_id"] is not None and not state["terminal_seen"]:
                log.warning(
                    "Stream interrupted after response creation; prompting zero-cost reload",
                    response_id=state["response_id"],
                    last_seq=state["last_seq"],
                    error=str(e),
                )
                yield StreamError(
                    message="\n通信が切断されました。追加課金なしで結果を取得するには『再読み込み 🔄』を押してください。\n"
                )
            else:
                msg = translate_api_error(e)
                if isinstance(
                    e, (APIConnectionError, APITimeoutError, ConnectionError, TimeoutError, OSError)
                ) or not isinstance(e, OpenAIError):
                    yield StreamError(
                        message=f"\n通信が切断されました。二重課金を防ぐため自動再試行は行いません。\n{msg}"
                    )
                else:
                    yield StreamError(message=f"\n{msg}\n（二重課金を防ぐため自動再試行は行いません。）")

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
                if not state["terminal_seen"]:
                    yield StreamError(
                        message="\n通信が切断されました。追加課金なしで結果を取得するには『再読み込み 🔄』を押してください。\n"
                    )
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
            return _extract_usage(response_obj) or StreamUsage()

        elif event_type == "response.incomplete":
            response_obj = getattr(event, "response", None)
            incomplete_details = _get_field(response_obj, "incomplete_details")
            reason = _get_field(incomplete_details, "reason")
            usage = _extract_usage(response_obj)
            return StreamIncomplete(reason=str(reason) if reason else None, usage=usage)

        elif event_type == "response.cancelled":
            return StreamCancelled(reason="cancelled")

        elif event_type == "response.failed":
            response_obj = getattr(event, "response", None)
            err_obj = _get_field(response_obj, "error")
            msg = _get_field(err_obj, "message") or str(err_obj or "Response generation failed")
            err_code = _get_field(err_obj, "code")
            err_exc = Exception(str(msg))
            if err_code:
                err_exc.code = str(err_code)  # type: ignore[attr-defined]
            return StreamError(message=f"\n{translate_api_error(err_exc)}", is_terminal_failure=True)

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
            return StreamError(message=f"\n{translated}", is_terminal_failure=True)

        return None

    # --- RAG: Vector Stores ---

    @resilient_api_call()
    async def _list_vector_stores_raw(self, limit: int = 100) -> list[VectorStore]:
        """リトライ対象となる Vector Store 一覧取得の実処理（全ページ走査）。"""
        async with self._get_client() as client:
            res = await client.vector_stores.list(limit=limit)
            if hasattr(res, "__aiter__"):
                return [item async for item in res]
            return list(res.data)

    async def list_vector_stores(self, limit: int = 100) -> list[VectorStore]:
        """Vector Store の一覧を取得します（通信エラー等は呼び出し元へ伝播します）。"""
        try:
            return await self._list_vector_stores_raw(limit=limit)
        except Exception as e:
            log.error("Failed to list vector stores", error=str(e))
            raise

    async def create_vector_store(self, name: str) -> VectorStore:
        """新規 Vector Store を作成します（非冪等・課金対象のため自動リトライ禁止）。"""
        async with self._get_client() as client:
            return await client.vector_stores.create(name=name)

    async def update_vector_store(self, vector_store_id: str, name: str) -> Any:
        """Vector Store の名称を更新します（書き込み系のため自動リトライ禁止）。"""
        async with self._get_client() as client:
            return await client.vector_stores.update(vector_store_id=vector_store_id, name=name)

    async def delete_vector_store(self, vector_store_id: str) -> bool:
        """Vector Store を削除します（破壊的操作のため自動リトライ禁止）。"""
        async with self._get_client() as client:
            res = await client.vector_stores.delete(vector_store_id=vector_store_id)
            return bool(res.deleted)

    @resilient_api_call()
    async def list_files_in_store(self, vector_store_id: str) -> list[Any]:
        """指定した Vector Store 内のファイル一覧を全ページ走査して取得します。"""
        try:
            async with self._get_client() as client:
                res = await client.vector_stores.files.list(vector_store_id=vector_store_id, limit=100)
                if hasattr(res, "__aiter__"):
                    return [item async for item in res]
                return list(res.data)
        except NotFoundError:
            return []

    async def delete_file_from_store(self, vector_store_id: str, file_id: str) -> bool:
        """Vector Store からファイルを登録解除します（破壊的操作のため自動リトライ禁止）。"""
        async with self._get_client() as client:
            res = await client.vector_stores.files.delete(vector_store_id=vector_store_id, file_id=file_id)
            return bool(res.deleted)

    # --- RAG: Files ---

    @resilient_api_call()
    async def retrieve_file(self, file_id: str) -> FileObject:
        """OpenAI Storage 上のファイルメタデータを取得します（非課金・冪等なGETのためリトライ許可）。"""
        async with self._get_client() as client:
            return await client.files.retrieve(file_id)

    async def upload_file(self, file_path: str, purpose: FilePurpose = "assistants") -> FileObject:
        """ローカルファイルをスレッドプール経由で読み込み、OpenAI Storage にアップロードします（非冪等・課金対象のため自動リトライ禁止）。"""
        path_obj = Path(file_path)

        def _read_upload_bytes(target: Path) -> bytes:
            if not target.exists():
                raise FileNotFoundError(f"File not found: {target}")
            return target.read_bytes()

        file_bytes = await asyncio.to_thread(_read_upload_bytes, path_obj)
        async with self._get_client() as client:
            return await client.files.create(file=(path_obj.name, file_bytes), purpose=purpose)

    async def delete_file(self, file_id: str) -> bool:
        """OpenAI Storage 上の物理ファイルを削除します（破壊的操作のため自動リトライ禁止）。"""
        async with self._get_client() as client:
            res = await client.files.delete(file_id=file_id)
            return bool(res.deleted)

    async def create_file_batch(self, vector_store_id: str, file_ids: list[str]) -> Any:
        """Vector Store に複数ファイルを一括登録（バッチインデックス）します（非冪等・課金対象のため自動リトライ禁止）。"""
        async with self._get_client() as client:
            return await client.vector_stores.file_batches.create(vector_store_id=vector_store_id, file_ids=file_ids)

    async def poll_batch_status(
        self, vector_store_id: str, batch_id: str, interval: float = 2.0, max_retries: int = 60
    ) -> str:
        """ファイルバッチのインデックス完了状態をポーリングします。"""
        async with self._get_client() as client:
            for _ in range(max_retries):
                try:
                    batch = await client.vector_stores.file_batches.retrieve(
                        vector_store_id=vector_store_id, batch_id=batch_id
                    )
                    status = str(batch.status)
                    if status == "completed":
                        file_counts = getattr(batch, "file_counts", None)
                        failed_count = _get_int_field(file_counts, "failed")
                        if failed_count > 0:
                            log.warning(
                                "Vector Store file batch completed with failed files",
                                vector_store_id=vector_store_id,
                                batch_id=batch_id,
                                failed_count=failed_count,
                                completed_count=_get_int_field(file_counts, "completed"),
                            )
                            return "failed"
                        return status
                    if status in ("failed", "cancelled"):
                        return status
                    await asyncio.sleep(interval)
                except OpenAIError as e:
                    if not _is_retryable_exception(e):
                        log.warning(
                            "Non-retryable error while polling batch status",
                            vector_store_id=vector_store_id,
                            batch_id=batch_id,
                            error=str(e),
                        )
                        raise
                    log.warning(
                        "Transient OpenAI error while polling batch status",
                        vector_store_id=vector_store_id,
                        batch_id=batch_id,
                        error=str(e),
                    )
                    await asyncio.sleep(interval)
                except Exception as e:
                    log.warning(
                        "Unexpected error while polling batch status",
                        vector_store_id=vector_store_id,
                        batch_id=batch_id,
                        error=str(e),
                    )
                    await asyncio.sleep(interval)
        return "timed_out"
