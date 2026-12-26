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

import pytest
from pydantic import ValidationError

from src.models import (
    AnalysisMethod,
    AppConfigDefaults,
    FileSearchTool,
    InputFileContent,
    InputMessage,
    InputTextContent,
    PromptCacheBreakpoint,
    PromptCacheOptions,
    ResponseRequestPayload,
    StreamTextDelta,
    StreamUsage,
    UserConfig,
    ViewMode,
    supports_explicit_prompt_cache,
)


def test_user_config_defaults() -> None:
    """UserConfig の初期化時デフォルト値が仕様通りであることを検証します。"""
    config = UserConfig()
    assert config.model == "gpt-6.2-sol"
    assert config.reasoning_effort == "high"
    assert config.use_file_search is False
    assert config.api_key is None


def test_response_request_payload_normalization() -> None:
    """文字列入力が自動的に InputMessage 構造へ正規化されることを検証します。"""
    # String input should be normalized to InputMessage
    payload = ResponseRequestPayload(
        model="gpt-6.2-sol",
        input="Hello World",
    )
    assert isinstance(payload.input, list)
    assert len(payload.input) == 1
    msg = payload.input[0]
    assert isinstance(msg, InputMessage)
    assert msg.role == "user"
    assert msg.content[0].type == "input_text"
    assert msg.content[0].text == "Hello World"


@pytest.mark.parametrize("allowed_model", ["gpt-6-luna", "gpt-6.1-terra"])
def test_reasoning_effort_none_allowed_for_supported_models(allowed_model: str) -> None:
    """gpt-6-luna および gpt-6.1-terra では推論強度 none が許可されることを検証します。"""
    from src.models import ReasoningOptions

    payload = ResponseRequestPayload(
        model=allowed_model,
        input="Test Allowed None",
        reasoning=ReasoningOptions(effort="none"),
    )
    assert payload.reasoning is not None
    assert payload.reasoning.effort == "none"


@pytest.mark.parametrize("disallowed_model", ["gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol"])
def test_reasoning_effort_none_disallowed_for_astra_and_sol(disallowed_model: str) -> None:
    """gpt-6.3-astra、gpt-6.2-astra および gpt-6.2-sol では推論強度 none が禁止されることを検証します。"""
    from src.models import ReasoningOptions

    with pytest.raises(ValidationError, match="のみ対応しています"):
        ResponseRequestPayload(
            model=disallowed_model,
            input="Test Disallowed",
            reasoning=ReasoningOptions(effort="none"),
        )


@pytest.mark.parametrize("effort", ["max", "xhigh", "high", "medium", "low"])
def test_reasoning_effort_standard_levels_allowed(effort: str) -> None:
    """max, xhigh, high, medium, low は全モデルで許可されることを検証します。"""
    from src.models import ReasoningOptions

    for model in ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"]:
        payload = ResponseRequestPayload(
            model=model,
            input="Test Standard",
            reasoning=ReasoningOptions(effort=effort),  # type: ignore[arg-type]
        )
        assert payload.reasoning is not None
        assert payload.reasoning.effort == effort


def test_forbid_extra_fields() -> None:
    """ResponseRequestPayload に未定義フィールドを渡した際にバリデーションエラーとなることを検証します。"""
    # extra fields should be forbidden in request payload
    with pytest.raises(ValidationError):
        ResponseRequestPayload(
            model="gpt-5.4",
            input="Test",
            invalid_field="should fail",  # type: ignore[call-arg]
        )


def test_stream_text_delta_forbid_extra() -> None:
    """StreamTextDelta に余分なフィールドが指定された場合にバリデーションエラーとなることを検証します。"""
    with pytest.raises(ValidationError):
        StreamTextDelta(delta="test", extra_field="fail")  # type: ignore[call-arg]


def test_tools_serialization() -> None:
    """FileSearchTool を含むリクエストペイロードが正しくシリアライズされることを検証します。"""
    tool = FileSearchTool(vector_store_ids=["vs_123"])
    payload = ResponseRequestPayload(
        model="gpt-4o",
        input="Query",
        tools=[tool],
    )
    dumped = payload.model_dump(exclude_none=True)
    assert "tools" in dumped
    assert dumped["tools"][0]["type"] == "file_search"
    assert dumped["tools"][0]["vector_store_ids"] == ["vs_123"]


def test_structured_output_schema_serialization() -> None:
    """Responses API 用の text 設定および JSON Schema が正しくシリアライズされることを検証します。"""
    payload = ResponseRequestPayload(
        model="gpt-6.2-sol",
        input="分析依頼",
    )
    dumped = payload.model_dump(exclude_none=True, by_alias=True)
    assert "text" in dumped
    assert "format" in dumped["text"]
    text_format = dumped["text"]["format"]
    assert text_format["type"] == "json_schema"
    assert text_format["name"] == "markdown_response"
    assert text_format["strict"] is True
    assert "schema" in text_format

    schema = text_format["schema"]
    assert schema["type"] == "object"
    assert "markdown_content" in schema["properties"]
    assert schema["properties"]["markdown_content"]["type"] == "string"
    assert schema["required"] == ["markdown_content"]
    assert schema["additionalProperties"] is False


def test_user_config_view_mode_and_analysis_method_defaults() -> None:
    """UserConfig の view_mode, active_pdf_path, analysis_method のデフォルト値を検証します。"""
    config = UserConfig()
    assert config.view_mode == ViewMode.SIMPLE
    assert config.analysis_method == AnalysisMethod.DIRECT
    assert config.active_pdf_path is None
    assert config.system_prompt_mode == "財務分析"


def test_input_file_content_serialization() -> None:
    """InputFileContent を含む InputMessage が正しくモデル検証・シリアライズされることを検証します。"""
    msg = InputMessage(
        role="user",
        content=[
            InputFileContent(file_id="file-test-12345"),
        ],
    )
    assert msg.role == "user"
    assert len(msg.content) == 1
    assert isinstance(msg.content[0], InputFileContent)
    assert msg.content[0].type == "input_file"
    assert msg.content[0].file_id == "file-test-12345"


def test_max_output_tokens_default_and_serialization() -> None:
    """ResponseRequestPayload の max_output_tokens デフォルト値（モデル上限: 128,000）およびシリアライズを検証します。"""
    payload = ResponseRequestPayload(
        model="gpt-6.2-sol",
        input="トークン数制限テスト",
    )
    assert payload.max_output_tokens == AppConfigDefaults.DEFAULT_MAX_OUTPUT_TOKENS
    assert payload.max_output_tokens == 128_000
    assert payload.background is True

    dumped = payload.model_dump(exclude_none=True, by_alias=True)
    assert "max_output_tokens" in dumped
    assert dumped["max_output_tokens"] == 128_000
    assert dumped["background"] is True


def test_developer_role_message_serialization() -> None:
    """developer ロールメッセージが正しく検証・シリアライズされることを検証します。"""
    msg = InputMessage(
        role="developer",
        content=[InputTextContent(text="system rules")],
    )
    payload = ResponseRequestPayload(
        model="gpt-6.2-sol",
        input=[msg, InputMessage(role="user", content=[InputTextContent(text="query")])],
    )
    dumped = payload.model_dump(exclude_none=True, by_alias=True)
    assert "instructions" not in dumped
    assert dumped["input"][0]["role"] == "developer"
    assert dumped["input"][0]["content"][0]["text"] == "system rules"


def test_developer_role_rejects_file_content() -> None:
    """developer ロールに InputFileContent を指定すると ValidationError となることを検証します。"""
    with pytest.raises(ValidationError, match="developer ロールのメッセージにはファイルコンテンツを含められません"):
        InputMessage(
            role="developer",
            content=[InputFileContent(file_id="file-1")],
        )


def test_response_request_payload_forbids_instructions() -> None:
    """instructions 引数が廃止され extra='forbid' で拒否されることを検証します。"""
    with pytest.raises(ValidationError):
        ResponseRequestPayload(
            model="gpt-6.2-sol",
            input="Test",
            instructions="legacy",  # type: ignore[call-arg]
        )


def test_stream_usage_cache_write_defaults() -> None:
    """StreamUsage のキャッシュ書き込みフィールドがデフォルト 0 であることを検証します。"""
    usage = StreamUsage()
    assert usage.cached_tokens == 0
    assert usage.cache_write_tokens == 0
    assert usage.cache_write_30m_tokens == 0
    assert usage.cache_write_12h_tokens == 0


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("gpt-6.3-astra", True),
        ("gpt-6.2-sol", True),
        ("gpt-6.2-astra", True),
        ("gpt-6.1-terra", True),
        ("gpt-6-luna", True),
        ("gpt-5.6-sol", True),
        ("gpt-5.4", False),
        ("gpt-4o", False),
    ],
)
def test_supports_explicit_prompt_cache(model: str, expected: bool) -> None:
    """モデル名から明示的プロンプトキャッシュのサポート可否が正しく判定されることを検証します。"""
    assert supports_explicit_prompt_cache(model) is expected


def test_prompt_cache_breakpoint_serialization() -> None:
    """PromptCacheBreakpoint が None の場合は除外され、設定時は正しくシリアライズされることを検証します。"""
    plain = InputTextContent(text="hello")
    assert "prompt_cache_breakpoint" not in plain.model_dump(exclude_none=True)

    with_bp = InputTextContent(
        text="hello",
        prompt_cache_breakpoint=PromptCacheBreakpoint(mode="explicit", ttl="12h"),
    )
    dumped = with_bp.model_dump(exclude_none=True)
    assert dumped["prompt_cache_breakpoint"] == {"mode": "explicit", "ttl": "12h"}


def test_response_request_payload_prompt_cache_fields() -> None:
    """ResponseRequestPayload に prompt_cache_key と prompt_cache_options が正しく設定・シリアライズされることを検証します。"""
    payload = ResponseRequestPayload(
        model="gpt-6.2-sol",
        input="Analyze",
        prompt_cache_key="syukatsu:pdf:file-1",
        prompt_cache_options=PromptCacheOptions(mode="implicit", ttl="30m"),
    )
    dumped = payload.model_dump(exclude_none=True, by_alias=True)
    assert dumped["prompt_cache_key"] == "syukatsu:pdf:file-1"
    assert dumped["prompt_cache_options"] == {"mode": "implicit", "ttl": "30m"}


def test_stream_status_incomplete_and_retrieved_models() -> None:
    """新設された StreamStatusNotice, StreamIncomplete, RetrievedResponse および UserConfig.last_response_model を検証します。"""
    from src.models import RetrievedResponse, StreamIncomplete, StreamStatusNotice

    cfg = UserConfig()
    assert cfg.last_response_model is None

    notice = StreamStatusNotice(message="reconnecting")
    assert notice.message == "reconnecting"

    incomplete = StreamIncomplete(reason="max_output_tokens")
    assert incomplete.reason == "max_output_tokens"

    retrieved = RetrievedResponse(
        response_id="resp_123",
        status="completed",
        output_text='{"markdown_content": "# 完了"}',
        usage=StreamUsage(input_tokens=100, output_tokens=50),
    )
    assert retrieved.response_id == "resp_123"
    assert retrieved.status == "completed"
    assert retrieved.incomplete_reason is None
    assert retrieved.error_message is None

    with pytest.raises(ValidationError):
        StreamStatusNotice(message="ok", extra="nope")  # type: ignore[call-arg]


def test_user_config_and_bounds_validation() -> None:
    """UserConfig のモデル×推論強度整合、max_output_tokens 下限16、StreamUsage 非負制約を検証します。"""
    with pytest.raises(ValidationError, match="のみ対応しています"):
        UserConfig(model="gpt-6.2-sol", reasoning_effort="none")

    cfg_ok = UserConfig(model="gpt-6.1-terra", reasoning_effort="none")
    assert cfg_ok.reasoning_effort == "none"

    with pytest.raises(ValidationError):
        ResponseRequestPayload(model="gpt-6.2-sol", input="hi", max_output_tokens=15)

    with pytest.raises(ValidationError):
        StreamUsage(input_tokens=-1)
