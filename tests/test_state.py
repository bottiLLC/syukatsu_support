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

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.prompts import SHARED_BASE_PROMPT
from src.models import (
    AnalysisMethod,
    InputFileContent,
    InputTextContent,
    PromptCacheBreakpoint,
    PromptCacheOptions,
    ResponseRequestPayload,
    StreamError,
    StreamResponseCreated,
    StreamResult,
)
from src.state import AppState, build_input_messages


@pytest.mark.parametrize(
    (
        "system_prompt",
        "prev_response_id",
        "last_sent_dev",
        "file_id",
        "sent_files",
        "enable_bp",
        "expected_roles",
        "expected_has_file",
        "expected_sent_dev",
        "expected_attached_file",
    ),
    [
        # Turn 1: プロンプトあり・PDFなし
        ("財務分析ルール", None, None, None, frozenset(), False, ["developer", "user"], False, "財務分析ルール", None),
        # Turn 1: プロンプト空（「システムプロンプトなし」）
        ("   ", None, None, None, frozenset(), False, ["user"], False, None, None),
        # Turn 1: プロンプトあり・PDFあり -> [base_dev, file_user, mode_dev, query_user]
        (
            "財務分析ルール",
            None,
            None,
            "file-1",
            frozenset(),
            True,
            ["developer", "user", "developer", "user"],
            True,
            "財務分析ルール",
            "file-1",
        ),
        # Turn 1: プロンプト空・PDFあり -> [file_user, query_user]
        ("", None, None, "file-1", frozenset(), True, ["user", "user"], True, None, "file-1"),
        # Turn 2: 同一プロンプト・同一PDF -> developer も input_file も省略
        (
            "財務分析ルール",
            "resp_1",
            "財務分析ルール",
            "file-1",
            frozenset({"file-1"}),
            True,
            ["user"],
            False,
            None,
            None,
        ),
        # Turn 2: プロンプト変更あり・同一PDF -> developer のみ送信
        (
            "新ルール",
            "resp_1",
            "財務分析ルール",
            "file-1",
            frozenset({"file-1"}),
            True,
            ["developer", "user"],
            False,
            "新ルール",
            None,
        ),
        # Turn 2: 同一プロンプト・新規PDF -> user に新規 input_file のみ添付
        (
            "財務分析ルール",
            "resp_1",
            "財務分析ルール",
            "file-2",
            frozenset({"file-1"}),
            True,
            ["user"],
            True,
            None,
            "file-2",
        ),
        # Turn 2: プロンプト空
        ("", "resp_1", "財務分析ルール", None, frozenset(), False, ["user"], False, None, None),
    ],
)
def test_build_input_messages(
    system_prompt: str,
    prev_response_id: str | None,
    last_sent_dev: str | None,
    file_id: str | None,
    sent_files: frozenset[str],
    enable_bp: bool,
    expected_roles: list[str],
    expected_has_file: bool,
    expected_sent_dev: str | None,
    expected_attached_file: str | None,
) -> None:
    """build_input_messages の各ターン・各条件でのメッセージ構築と重複抑止を検証します。"""
    msgs, sent_dev, attached_file = build_input_messages(
        "質問テキスト",
        system_prompt,
        prev_response_id=prev_response_id,
        last_sent_developer_prompt=last_sent_dev,
        file_id=file_id,
        sent_file_ids=sent_files,
        enable_explicit_cache_breakpoint=enable_bp,
    )

    assert [m.role for m in msgs] == expected_roles
    assert sent_dev == expected_sent_dev
    assert attached_file == expected_attached_file

    has_file = any(isinstance(c, InputFileContent) for m in msgs for c in m.content)
    assert has_file is expected_has_file
    user_msg = msgs[-1]
    assert user_msg.role == "user"
    assert any(isinstance(c, InputTextContent) and c.text == "質問テキスト" for c in user_msg.content)


@pytest.mark.asyncio
async def test_handle_submit_multiturn_developer_and_pdf_dedup(tmp_path: Path) -> None:
    """1ターン目で developer/PDF を送信し、2ターン目で重複抑止され、clear_context 後にリセットされることを検証します。"""
    pdf_file = tmp_path / "report.pdf"
    pdf_file.write_bytes(b"%PDF-1.4 dummy")

    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.analysis_method = AnalysisMethod.DIRECT
    state.config.use_file_search = False
    state.config.active_pdf_path = str(pdf_file)
    state.config.last_response_id = None

    mock_client = MagicMock()
    mock_file_obj = MagicMock()
    mock_file_obj.id = "file-abc"
    mock_client.upload_file = AsyncMock(return_value=mock_file_obj)
    state.client = mock_client

    captured_payloads: list[ResponseRequestPayload] = []
    turn_counter = 0

    async def fake_stream(payload: ResponseRequestPayload, cancel_event: object) -> AsyncGenerator[StreamResult]:
        nonlocal turn_counter
        turn_counter += 1
        captured_payloads.append(payload)
        yield StreamResponseCreated(response_id=f"resp_{turn_counter}")

    mock_usecase = MagicMock()
    mock_usecase.execute_analysis_stream = fake_stream
    state.llm_usecase = mock_usecase

    # Turn 1
    await state.handle_submit("1回目の質問", "システム指示A", show_user_prompt=False)
    assert len(captured_payloads) == 1
    p1 = captured_payloads[0]
    assert isinstance(p1.input, list)
    assert [m.role for m in p1.input] == ["developer", "user", "developer", "user"]
    assert p1.input[0].content[0] == InputTextContent(text=SHARED_BASE_PROMPT)
    assert any(isinstance(c, InputFileContent) and c.file_id == "file-abc" for c in p1.input[1].content)
    assert p1.prompt_cache_key == "syukatsu:pdf:file-abc"
    assert p1.prompt_cache_options == PromptCacheOptions(mode="implicit", ttl="30m")
    assert state.config.last_response_id == "resp_1"
    assert state._last_sent_developer_prompt == "システム指示A"
    assert state._sent_file_ids == {"file-abc"}

    # Turn 2 (同一プロンプト・同一PDF)
    await state.handle_submit("2回目の質問", "システム指示A", show_user_prompt=False)
    assert len(captured_payloads) == 2
    p2 = captured_payloads[1]
    assert p2.previous_response_id == "resp_1"
    assert isinstance(p2.input, list)
    assert [m.role for m in p2.input] == ["user"]
    assert not any(isinstance(c, InputFileContent) for c in p2.input[0].content)
    assert mock_client.upload_file.call_count == 1

    # clear_context 後はローカルアップロードキャッシュを保ちつつ送信済み状態をリセット
    await state.clear_context()
    assert state.config.last_response_id is None
    assert state._last_sent_developer_prompt is None
    assert state._sent_file_ids == set()
    assert state._uploaded_file_cache == {str(pdf_file): "file-abc"}

    # Turn 3 (クリア後の新規セッション)
    await state.handle_submit("3回目の質問", "システム指示A", show_user_prompt=False)
    p3 = captured_payloads[2]
    assert p3.previous_response_id is None
    assert isinstance(p3.input, list)
    assert [m.role for m in p3.input] == ["developer", "user", "developer", "user"]
    assert any(isinstance(c, InputFileContent) and c.file_id == "file-abc" for c in p3.input[1].content)
    assert mock_client.upload_file.call_count == 1


@pytest.mark.asyncio
async def test_handle_submit_error_does_not_mark_sent_state() -> None:
    """API エラー時に送信済み developer/file 状態が更新されず、リトライ時に再送されることを検証します。"""
    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.analysis_method = AnalysisMethod.DIRECT
    state.config.use_file_search = False
    state.config.active_pdf_path = None
    state.config.last_response_id = None
    state.client = MagicMock()

    async def failing_stream(payload: ResponseRequestPayload, cancel_event: object) -> AsyncGenerator[StreamResult]:
        yield StreamError(message="API failure")

    mock_usecase = MagicMock()
    mock_usecase.execute_analysis_stream = failing_stream
    state.llm_usecase = mock_usecase

    await state.handle_submit("質問", "システム指示X", show_user_prompt=False)
    assert state.config.last_response_id is None
    assert state._last_sent_developer_prompt is None
    assert state._sent_file_ids == set()


def test_cross_mode_prefix_identical_for_same_pdf() -> None:
    """同一 PDF に対して異なる分析モードを切り替えた場合でも先頭プレフィックスが完全一致することを検証します。"""
    msgs_financial, _, _ = build_input_messages(
        "Analyze financial report",
        "Financial Analysis Mode Prompt",
        prev_response_id=None,
        last_sent_developer_prompt=None,
        file_id="file-shared-pdf",
        enable_explicit_cache_breakpoint=True,
    )
    msgs_hr, _, _ = build_input_messages(
        "Analyze HR report",
        "Human Capital Analysis Mode Prompt",
        prev_response_id=None,
        last_sent_developer_prompt=None,
        file_id="file-shared-pdf",
        enable_explicit_cache_breakpoint=True,
    )

    assert msgs_financial[0].model_dump() == msgs_hr[0].model_dump()
    assert msgs_financial[1].model_dump() == msgs_hr[1].model_dump()
    bp = msgs_financial[1].content[1]
    assert isinstance(bp, InputTextContent)
    assert bp.prompt_cache_breakpoint == PromptCacheBreakpoint(mode="explicit")
    assert msgs_financial[2].model_dump() != msgs_hr[2].model_dump()
