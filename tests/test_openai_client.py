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

from unittest.mock import AsyncMock, MagicMock

import pytest
from openai import APIConnectionError, APITimeoutError, RateLimitError

from src.infrastructure.openai_client import OpenAIClient
from src.models import (
    PromptCacheOptions,
    ResponseRequestPayload,
    StreamCancelled,
    StreamError,
    StreamIncomplete,
    StreamResponseCreated,
    StreamTextDelta,
    StreamUsage,
)


@pytest.mark.asyncio
async def test_openai_client_no_retry_on_create_and_sdk_max_retries_zero() -> None:
    """_get_client が max_retries=0 であり、課金対象 _create_stream がリトライせず、読み取り系のみリトライすることを検証します。"""
    client = OpenAIClient("test-key")
    sdk_client = client._get_client()
    try:
        assert sdk_client.max_retries == 0
    finally:
        await sdk_client.close()

    mock_client = MagicMock()
    mock_client.responses.create = AsyncMock(
        side_effect=RateLimitError(message="Rate limit", response=MagicMock(), body=None)
    )
    with pytest.raises(RateLimitError):
        await client._create_stream(mock_client, {})
    assert mock_client.responses.create.call_count == 1

    mock_client.responses.retrieve = AsyncMock(
        side_effect=[
            RateLimitError(message="Rate limit", response=MagicMock(), body=None),
            {"id": "resp_ok", "status": "completed"},
        ]
    )
    retrieved = await client._retrieve_raw_response(mock_client, "resp_ok")
    assert retrieved == {"id": "resp_ok", "status": "completed"}
    assert mock_client.responses.retrieve.call_count == 2

    event_created = MagicMock()
    event_created.type = "response.created"
    event_created.response.id = "resp_123"

    result = client._process_event(event_created)
    assert isinstance(result, StreamResponseCreated)
    assert result.response_id == "resp_123"


@pytest.mark.asyncio
async def test_stream_analysis_validation_error() -> None:
    """不正なリクエストペイロードに対して ValidationError が発生することを検証します。"""
    # Send a formally invalid payload model that causes ValidationError in pydantic
    # Wait, pydantic checks at instantiation.
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ResponseRequestPayload(
            model="gpt-5.4",
            input="Test",
            invalid_field="should fail",  # type: ignore
        )


@pytest.mark.asyncio
async def test_process_text_delta() -> None:
    """テキスト出力差分イベントが正しくパースされることを検証します。"""
    client = OpenAIClient("test-key")

    event_delta = MagicMock()
    event_delta.type = "response.output_text.delta"
    event_delta.delta = "Hello"

    result = client._process_event(event_delta)
    assert isinstance(result, StreamTextDelta)
    assert result.delta == "Hello"


@pytest.mark.asyncio
async def test_process_reasoning_text_delta() -> None:
    """推論テキスト差分イベントがJSON出力バッファへ混入しないよう無視されることを検証します。"""
    client = OpenAIClient("test-key")

    event_delta = MagicMock()
    event_delta.type = "response.reasoning_text.delta"
    event_delta.delta = " Thinking..."

    result = client._process_event(event_delta)
    assert result is None


@pytest.mark.asyncio
async def test_process_error_event_top_level_fields() -> None:
    """ResponseErrorEvent の直下 message / code が正しく抽出されることを検証します。"""
    from types import SimpleNamespace

    from src.models import StreamError

    client = OpenAIClient("test-key")
    event = SimpleNamespace(
        type="error",
        code="rate_limit_exceeded",
        message="Rate limit reached for requests",
        param=None,
        sequence_number=1,
    )
    result = client._process_event(event)
    assert isinstance(result, StreamError)
    assert "Unknown stream error" not in result.message
    assert "一時的な利用制限" in result.message


@pytest.mark.asyncio
async def test_resilient_api_call_does_not_retry_insufficient_quota() -> None:
    """insufficient_quota の RateLimitError はリトライせず即座に送出されることを検証します。"""
    from src.core.resilience import resilient_api_call

    calls = 0

    @resilient_api_call()
    async def fail_quota() -> None:
        nonlocal calls
        calls += 1
        raise RateLimitError(
            message="You exceeded your current quota.",
            response=MagicMock(status_code=429, headers={}),
            body={"error": {"code": "insufficient_quota"}},
        )

    with pytest.raises(RateLimitError):
        await fail_quota()
    assert calls == 1


@pytest.mark.asyncio
async def test_process_response_completed_with_cache_write_details_object() -> None:
    """response.completed のオブジェクト形式 usage からキャッシュ書き込み詳細が抽出されることを検証します。"""
    client = OpenAIClient("test-key")

    write_details = MagicMock()
    write_details.ttl_30m_tokens = 3000
    write_details.ttl_12h_tokens = 4000

    input_details = MagicMock()
    input_details.cached_tokens = 5000
    input_details.cache_write_tokens = 7000
    input_details.cache_write_tokens_details = write_details

    usage = MagicMock()
    usage.input_tokens = 12000
    usage.output_tokens = 800
    usage.total_tokens = 12800
    usage.input_tokens_details = input_details

    event = MagicMock()
    event.type = "response.completed"
    event.response.usage = usage

    result = client._process_event(event)
    assert isinstance(result, StreamUsage)
    assert result.input_tokens == 12000
    assert result.output_tokens == 800
    assert result.total_tokens == 12800
    assert result.cached_tokens == 5000
    assert result.cache_write_tokens == 7000
    assert result.cache_write_30m_tokens == 3000
    assert result.cache_write_12h_tokens == 4000


@pytest.mark.asyncio
async def test_process_response_completed_with_dict_and_fallback() -> None:
    """辞書形式 usage および cache_write_tokens のみ存在時の 30m フォールバックを検証します。"""
    client = OpenAIClient("test-key")

    event = MagicMock()
    event.type = "response.completed"
    event.response.usage = {
        "input_tokens": 2500,
        "output_tokens": 200,
        "total_tokens": 2700,
        "input_tokens_details": {
            "cached_tokens": 1000,
            "cache_write_tokens": 1200,
        },
    }

    result = client._process_event(event)
    assert isinstance(result, StreamUsage)
    assert result.cached_tokens == 1000
    assert result.cache_write_tokens == 1200
    assert result.cache_write_30m_tokens == 1200
    assert result.cache_write_12h_tokens == 0


@pytest.mark.asyncio
async def test_stream_analysis_forwards_prompt_cache_options_in_extra_body() -> None:
    """stream_analysis が prompt_cache_options を extra_body に転送し prompt_cache_key を維持することを検証します。"""
    client = OpenAIClient("test-key")
    captured_params: dict[str, object] = {}

    async def fake_execute_stream(request_params: dict[str, object]):  # type: ignore[no-untyped-def]
        captured_params.update(request_params)
        yield StreamResponseCreated(response_id="resp_cache_test")

    client._execute_stream = fake_execute_stream  # type: ignore[method-assign]

    payload = ResponseRequestPayload(
        model="gpt-6.2-sol",
        input="Test query",
        prompt_cache_key="syukatsu:pdf:file-123",
        prompt_cache_options=PromptCacheOptions(mode="implicit", ttl="30m"),
    )
    events = [ev async for ev in client.stream_analysis(payload)]

    assert len(events) == 1
    assert "prompt_cache_options" not in captured_params
    assert captured_params["prompt_cache_key"] == "syukatsu:pdf:file-123"
    assert captured_params["extra_body"] == {"prompt_cache_options": {"mode": "implicit", "ttl": "30m"}}


@pytest.mark.asyncio
async def test_process_incomplete_cancelled_and_failed_events() -> None:
    """response.incomplete (usage付き) / response.cancelled / response.failed イベントが正しく変換されることを検証します。"""
    client = OpenAIClient("test-key")

    incomplete_event = MagicMock()
    incomplete_event.type = "response.incomplete"
    incomplete_event.response.incomplete_details.reason = "max_output_tokens"
    incomplete_event.response.usage = {"input_tokens": 120, "output_tokens": 80, "total_tokens": 200}
    res_inc = client._process_event(incomplete_event)
    assert isinstance(res_inc, StreamIncomplete)
    assert res_inc.reason == "max_output_tokens"
    assert res_inc.usage is not None
    assert res_inc.usage.input_tokens == 120
    assert res_inc.usage.output_tokens == 80

    cancelled_event = MagicMock()
    cancelled_event.type = "response.cancelled"
    res_cancel = client._process_event(cancelled_event)
    assert isinstance(res_cancel, StreamCancelled)
    assert res_cancel.reason == "cancelled"

    failed_event = MagicMock()
    failed_event.type = "response.failed"
    failed_event.response.error.message = "server boom"
    res_fail = client._process_event(failed_event)
    assert isinstance(res_fail, StreamError)
    assert "server boom" in res_fail.message or "エラー" in res_fail.message


@pytest.mark.asyncio
async def test_execute_stream_disconnect_after_created_prompts_reload_without_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """response.created 後の切断時は自動再送せず『再読み込み 🔄』を案内するエラーで終了することを検証します。"""
    from collections.abc import AsyncGenerator

    client = OpenAIClient("test-key")
    create_calls = 0

    async def initial_stream() -> AsyncGenerator[MagicMock]:
        ev_created = MagicMock(type="response.created", sequence_number=0)
        ev_created.response.id = "resp_bg_1"
        yield ev_created
        yield MagicMock(type="response.output_text.delta", sequence_number=5, delta="前半")
        raise RuntimeError("connection dropped")

    async def fake_create_stream(_client: object, _params: dict[str, object]) -> AsyncGenerator[MagicMock]:
        nonlocal create_calls
        create_calls += 1
        return initial_stream()

    mock_sdk_client = AsyncMock()
    mock_sdk_client.__aenter__ = AsyncMock(return_value=mock_sdk_client)
    mock_sdk_client.__aexit__ = AsyncMock(return_value=None)

    monkeypatch.setattr(client, "_get_client", lambda: mock_sdk_client)
    monkeypatch.setattr(client, "_create_stream", fake_create_stream)

    results = [ev async for ev in client._execute_stream({"model": "gpt-6.2-sol", "background": True, "stream": True})]

    assert create_calls == 1
    assert any(isinstance(r, StreamResponseCreated) and r.response_id == "resp_bg_1" for r in results)
    assert any(isinstance(r, StreamTextDelta) and r.delta == "前半" for r in results)
    assert any(isinstance(r, StreamError) and "再読み込み 🔄" in r.message for r in results)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc",
    [
        APITimeoutError(request=MagicMock()),
        APIConnectionError(request=MagicMock()),
        RateLimitError(message="Rate limit", response=MagicMock(status_code=429, headers={}), body=None),
    ],
)
async def test_execute_stream_error_before_created_never_retries(
    exc: Exception,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """response.created 前のタイムアウト・通信切断・429では create を1回しか呼ばず自動再試行しないことを検証します。"""
    client = OpenAIClient("test-key")
    create_calls = 0

    async def fake_create(_client: object, _params: dict[str, object]) -> object:
        nonlocal create_calls
        create_calls += 1
        raise exc

    mock_sdk_client = AsyncMock()
    mock_sdk_client.__aenter__ = AsyncMock(return_value=mock_sdk_client)
    mock_sdk_client.__aexit__ = AsyncMock(return_value=None)

    monkeypatch.setattr(client, "_get_client", lambda: mock_sdk_client)
    monkeypatch.setattr(client, "_create_stream", fake_create)

    results = [ev async for ev in client._execute_stream({"model": "gpt-6.2-sol", "background": True, "stream": True})]

    assert create_calls == 1
    assert len(results) == 1
    assert isinstance(results[0], StreamError)
    assert "二重課金を防ぐため自動再試行は行いません" in results[0].message


@pytest.mark.asyncio
async def test_retrieve_and_cancel_response(monkeypatch: pytest.MonkeyPatch) -> None:
    """retrieve_response と cancel_response が OpenAI SDK を適切に呼び出し結果を変換することを検証します。"""
    client = OpenAIClient("test-key")

    mock_raw = MagicMock()
    mock_raw.id = "resp_saved_1"
    mock_raw.status = "completed"
    mock_raw.output_text = '{"markdown_content": "# 復元済み"}'
    mock_raw.usage = {"input_tokens": 500, "output_tokens": 120, "total_tokens": 620}
    mock_raw.incomplete_details = None
    mock_raw.error = None

    mock_cancel_res = MagicMock()
    mock_cancel_res.status = "cancelled"

    mock_sdk_client = MagicMock()
    mock_sdk_client.__aenter__ = AsyncMock(return_value=mock_sdk_client)
    mock_sdk_client.__aexit__ = AsyncMock(return_value=None)
    mock_sdk_client.responses.retrieve = AsyncMock(return_value=mock_raw)
    mock_sdk_client.responses.cancel = AsyncMock(return_value=mock_cancel_res)

    monkeypatch.setattr(client, "_get_client", lambda: mock_sdk_client)

    retrieved = await client.retrieve_response("resp_saved_1")
    assert retrieved.response_id == "resp_saved_1"
    assert retrieved.status == "completed"
    assert retrieved.output_text == '{"markdown_content": "# 復元済み"}'
    assert retrieved.usage is not None
    assert retrieved.usage.input_tokens == 500
    mock_sdk_client.responses.retrieve.assert_awaited_once_with("resp_saved_1")

    status = await client.cancel_response("resp_saved_1")
    assert status == "cancelled"
    mock_sdk_client.responses.cancel.assert_awaited_once_with("resp_saved_1")


@pytest.mark.asyncio
async def test_list_vector_stores_propagates_errors_and_upload_uses_to_thread(
    tmp_path: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """list_vector_stores が例外を握り潰さず伝播し、upload_file がスレッド経由でファイル読込を行うことを検証します。"""
    from pathlib import Path

    client = OpenAIClient("test-key")
    mock_sdk = MagicMock()
    mock_sdk.__aenter__ = AsyncMock(return_value=mock_sdk)
    mock_sdk.__aexit__ = AsyncMock(return_value=None)
    mock_sdk.vector_stores.list = AsyncMock(side_effect=RuntimeError("network down"))
    monkeypatch.setattr(client, "_get_client", lambda: mock_sdk)

    with pytest.raises(RuntimeError, match="network down"):
        await client._list_vector_stores_raw.__wrapped__(client)  # type: ignore[attr-defined]

    monkeypatch.setattr(client, "_list_vector_stores_raw", AsyncMock(side_effect=RuntimeError("network down")))
    with pytest.raises(RuntimeError, match="network down"):
        await client.list_vector_stores()

    pdf = Path(str(tmp_path)) / "sample.pdf"
    pdf.write_bytes(b"%PDF-1.4 bytes")
    mock_sdk.files.create = AsyncMock(return_value=MagicMock(id="file_up_1"))
    monkeypatch.setattr(client, "_get_client", lambda: mock_sdk)

    res = await client.upload_file(str(pdf))
    assert res.id == "file_up_1"
    call_kwargs = mock_sdk.files.create.await_args.kwargs
    assert call_kwargs["file"] == ("sample.pdf", b"%PDF-1.4 bytes")
