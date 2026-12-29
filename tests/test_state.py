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
    AppConfigDefaults,
    InputFileContent,
    InputTextContent,
    PromptCacheBreakpoint,
    PromptCacheOptions,
    ResponseRequestPayload,
    RetrievedResponse,
    StreamCancelled,
    StreamError,
    StreamResponseCreated,
    StreamResult,
    StreamTextDelta,
    StreamUsage,
    UserConfig,
    ViewMode,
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
        # Turn 2: モードあり -> プロンプトなし（リセット指示を developer として送信）
        ("", "resp_1", "財務分析ルール", None, frozenset(), False, ["developer", "user"], False, "", None),
        # Turn 3: リセット済み -> プロンプトなし（重複送信しない）
        ("", "resp_2", "", None, frozenset(), False, ["user"], False, None, None),
        # Turn 2: Turn 1 プロンプトなし(None) -> 新ルール（SHARED_BASE_PROMPT を補完して送信）
        ("新ルール", "resp_1", None, None, frozenset(), False, ["developer", "user"], False, "新ルール", None),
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


def test_build_input_messages_turn2_from_no_prompt_prepends_shared_base_prompt() -> None:
    """Turn 1 がプロンプトなし(None)のあと Turn 2 でルールを設定した際、SHARED_BASE_PROMPT が補完されることを検証します。"""
    from src.core.prompts import SHARED_BASE_PROMPT

    msgs, sent_dev, attached_file = build_input_messages(
        "質問テキスト",
        "新ルール",
        prev_response_id="resp_1",
        last_sent_developer_prompt=None,
    )
    assert [m.role for m in msgs] == ["developer", "user"]
    assert sent_dev == "新ルール"
    assert attached_file is None
    dev_content = msgs[0].content[0]
    assert isinstance(dev_content, InputTextContent)
    assert SHARED_BASE_PROMPT in dev_content.text
    assert "新ルール" in dev_content.text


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
        yield StreamUsage(input_tokens=10, output_tokens=5, total_tokens=15)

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
    pdf_stat = pdf_file.stat()
    assert state._uploaded_file_cache == {(str(pdf_file.resolve()), pdf_stat.st_mtime_ns, pdf_stat.st_size): "file-abc"}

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


@pytest.mark.asyncio
async def test_handle_submit_uses_background_and_persists_response_id(monkeypatch: pytest.MonkeyPatch) -> None:
    """handle_submit が background=True と上限 128,000 を設定し、response.created 時に設定を保存することを検証します。"""
    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.model = "gpt-6.2-sol"
    state.config.analysis_method = AnalysisMethod.DIRECT
    state.config.use_file_search = False
    state.config.active_pdf_path = None
    state.client = MagicMock()

    save_calls = 0

    def fake_save() -> None:
        nonlocal save_calls
        save_calls += 1

    monkeypatch.setattr(state, "save_config", fake_save)

    captured: list[ResponseRequestPayload] = []

    async def fake_stream(payload: ResponseRequestPayload, cancel_event: object) -> AsyncGenerator[StreamResult]:
        captured.append(payload)
        yield StreamResponseCreated(response_id="resp_persist_1")
        yield StreamUsage(input_tokens=10, output_tokens=20, total_tokens=30)

    mock_usecase = MagicMock()
    mock_usecase.execute_analysis_stream = fake_stream
    state.llm_usecase = mock_usecase

    await state.handle_submit("質問", "システム指示", show_user_prompt=False)

    assert len(captured) == 1
    assert captured[0].background is True
    assert captured[0].max_output_tokens == 128_000
    assert state.config.last_response_id == "resp_persist_1"
    assert state.config.last_response_model == "gpt-6.2-sol"
    assert save_calls >= 1


@pytest.mark.asyncio
async def test_cancel_generation_calls_cancel_response() -> None:
    """cancel_generation が実行中バックグラウンドレスポンスの cancel_response を呼ぶことを検証します。"""
    state = AppState()
    state.is_processing = True
    state._active_response_id = "resp_running_1"
    mock_client = MagicMock()
    mock_client.cancel_response = AsyncMock(return_value="cancelled")
    state.client = mock_client

    await state.cancel_generation()

    assert state.cancel_event.is_set() is True
    mock_client.cancel_response.assert_awaited_once_with("resp_running_1")


@pytest.mark.asyncio
async def test_reload_last_response_completed_in_progress_incomplete_and_none() -> None:
    """reload_last_response が completed / in_progress / incomplete / IDなし を正しく処理することを検証します。"""
    from src.models import RetrievedResponse, StreamTextDelta, StreamUsage

    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.model = "gpt-6.2-sol"
    state.config.last_response_model = "gpt-6.2-sol"
    logged: list[tuple[str, str]] = []
    infos: list[tuple[str, str]] = []

    async def on_text(text: str, tag: str) -> None:
        logged.append((tag, text))

    async def on_info(title: str, msg: str) -> None:
        infos.append((title, msg))

    state.on_text_delta = on_text
    state.on_info = on_info
    mock_usecase = MagicMock()
    state.llm_usecase = mock_usecase

    # 1. IDなし
    state.config.last_response_id = None
    state.reloadable_response_id = None
    await state.reload_last_response()
    assert len(infos) == 1
    assert infos[0][0] == "再読み込み不可"

    # 2. completed
    state.config.last_response_id = "resp_done"
    state.reloadable_response_id = "resp_done"
    mock_usecase.retrieve_response = AsyncMock(
        return_value=RetrievedResponse(
            response_id="resp_done",
            status="completed",
            output_text='{"markdown_content": "# 完了レポート"}',
            usage=StreamUsage(input_tokens=1000, output_tokens=500, total_tokens=1500),
        )
    )
    await state.reload_last_response()
    assert ("ai_replace", '{"markdown_content": "# 完了レポート"}') in logged
    assert "Cost: $" in state.cost_info

    # 3. in_progress -> resume stream
    logged.clear()
    state.config.last_response_id = "resp_prog"
    state.reloadable_response_id = "resp_prog"
    mock_usecase.retrieve_response = AsyncMock(
        return_value=RetrievedResponse(response_id="resp_prog", status="in_progress")
    )

    async def fake_resume(
        response_id: str,
        *,
        starting_after: int | None = None,
        cancel_event: object = None,
    ) -> AsyncGenerator[StreamResult]:
        yield StreamTextDelta(delta="続きのテキスト")
        yield StreamUsage(input_tokens=100, output_tokens=200, total_tokens=300)

    mock_usecase.resume_response_stream = fake_resume
    await state.reload_last_response()
    assert ("ai_replace", "") in logged
    assert ("ai", "続きのテキスト") in logged

    # 4. incomplete
    logged.clear()
    state.config.last_response_id = "resp_inc"
    state.reloadable_response_id = "resp_inc"
    mock_usecase.retrieve_response = AsyncMock(
        return_value=RetrievedResponse(
            response_id="resp_inc",
            status="incomplete",
            output_text="途中テキスト",
            incomplete_reason="max_output_tokens",
        )
    )
    await state.reload_last_response()
    assert ("ai_replace", "途中テキスト") in logged
    assert any(tag == "error" and "max_output_tokens" in msg for tag, msg in logged)


@pytest.mark.asyncio
async def test_set_active_pdf_rejects_non_pdf_with_edinet_message(tmp_path: Path) -> None:
    """PDF以外のファイルが選択された際に指定のEDINET案内エラーを返すことを検証します。"""
    expected_msg = (
        "EDINET(https://disclosure2.edinet-fsa.go.jp/)からダウンロードしたPDFの有価証券報告書を選択してください。"
    )
    txt_file = tmp_path / "report.txt"
    txt_file.write_text("not a pdf", encoding="utf-8")

    fake_pdf = tmp_path / "fake.pdf"
    fake_pdf.write_text("not really pdf content", encoding="utf-8")

    valid_pdf = tmp_path / "valid.pdf"
    valid_pdf.write_bytes(b"%PDF-1.7\nvalid")

    state = AppState()
    state.config.active_pdf_path = None
    errors: list[tuple[str, str]] = []

    async def capture_error(title: str, msg: str) -> None:
        errors.append((title, msg))

    state.on_error = capture_error

    await state.set_active_pdf(str(txt_file))
    assert state.config.active_pdf_path is None
    assert errors[-1][1] == expected_msg

    await state.set_active_pdf(str(fake_pdf))
    assert state.config.active_pdf_path is None
    assert errors[-1][1] == expected_msg

    await state.set_active_pdf(str(valid_pdf))
    assert state.config.active_pdf_path == str(valid_pdf)


@pytest.mark.asyncio
async def test_update_api_key_clears_caches_and_clear_context_noop_while_processing() -> None:
    """APIキー切替時にキャッシュ・会話状態がクリアされ、生成中はclear_contextが無効であることを検証します。"""
    state = AppState()
    state.config.api_key = "sk-old-key"
    state.config.last_response_id = "resp_old"
    state._uploaded_file_cache[("path.pdf", 1, 2)] = "file_old"
    state._sent_file_ids.add("file_old")
    state._last_sent_developer_prompt = "old prompt"
    state._active_response_id = "resp_active"

    state.is_processing = True
    await state.clear_context()
    assert state._active_response_id == "resp_active"
    assert state.config.last_response_id == "resp_old"

    state.is_processing = False
    await state.update_api_key("sk-new-key", silent=True)
    assert state._uploaded_file_cache == {}
    assert state._sent_file_ids == set()
    assert state._last_sent_developer_prompt is None
    assert state._active_response_id is None
    assert state.config.last_response_id is None


@pytest.mark.asyncio
async def test_stream_created_does_not_commit_chain_and_error_rolls_back() -> None:
    """response.created 受信のみでは last_response_id が確定せず、StreamError 時に前状態へロールバックされることを検証します。"""
    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.last_response_id = "resp_prev"
    state.config.last_response_model = "gpt-6.2-sol"
    state._last_sent_developer_prompt = "prev_dev"
    state._sent_file_ids = {"file_prev"}
    state.client = MagicMock()

    async def broken_stream(payload: ResponseRequestPayload, cancel_event: object) -> AsyncGenerator[StreamResult]:
        yield StreamResponseCreated(response_id="resp_failed_1")
        yield StreamError(
            message="通信が切断されました。追加課金なしで結果を取得するには『再読み込み 🔄』を押してください。"
        )

    mock_usecase = MagicMock()
    mock_usecase.execute_analysis_stream = broken_stream
    state.llm_usecase = mock_usecase

    await state.handle_submit("質問", "new_dev", show_user_prompt=False)

    assert state.reloadable_response_id == "resp_failed_1"
    assert state.config.last_response_id == "resp_prev"
    assert state._last_sent_developer_prompt == "prev_dev"
    assert state._sent_file_ids == {"file_prev"}


@pytest.mark.asyncio
async def test_reload_promotes_pending_chain_handles_incomplete_cost_and_failed() -> None:
    """非課金 reload が completed でチェーンを確定し、incomplete の usage を集計し、failed で確定しないことを検証します。"""
    from src.models import RetrievedResponse

    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.model = "gpt-6.2-sol"
    state.reloadable_response_id = "resp_reload_1"
    state.reloadable_response_model = "gpt-6.2-sol"
    state._pending_developer_prompt = "pending_dev"
    state._pending_file_id = "file_pending"

    logged: list[tuple[str, str]] = []

    async def on_text(text: str, tag: str) -> None:
        logged.append((tag, text))

    state.on_text_delta = on_text
    mock_usecase = MagicMock()
    state.llm_usecase = mock_usecase

    # 1. incomplete with usage -> cost computed, chain not promoted
    mock_usecase.retrieve_response = AsyncMock(
        return_value=RetrievedResponse(
            response_id="resp_reload_1",
            status="incomplete",
            output_text="途中",
            incomplete_reason="max_output_tokens",
            usage=StreamUsage(input_tokens=1000, output_tokens=500, total_tokens=1500),
        )
    )
    await state.reload_last_response()
    assert state.cost_info != "Cost: $0.00000"
    assert state.config.last_response_id is None

    # 2. failed -> error displayed, chain not promoted, reloadable state cleared
    logged.clear()
    mock_usecase.retrieve_response = AsyncMock(
        return_value=RetrievedResponse(
            response_id="resp_reload_1",
            status="failed",
            error_message="boom",
        )
    )
    await state.reload_last_response()
    assert state.config.last_response_id is None
    assert state.reloadable_response_id is None
    assert any(tag == "error" and "boom" in msg for tag, msg in logged)

    # 3. completed -> ai_replace & promotes pending chain
    state.reloadable_response_id = "resp_reload_1"
    state.reloadable_response_model = "gpt-6.2-sol"
    state._pending_developer_prompt = "pending_dev"
    state._pending_file_id = "file_pending"
    logged.clear()
    mock_usecase.retrieve_response = AsyncMock(
        return_value=RetrievedResponse(
            response_id="resp_reload_1",
            status="completed",
            output_text='{"markdown_content": "# 復元"}',
            usage=StreamUsage(input_tokens=200, output_tokens=100, total_tokens=300),
        )
    )
    await state.reload_last_response()
    assert ("ai_replace", '{"markdown_content": "# 復元"}') in logged
    assert state.config.last_response_id == "resp_reload_1"
    assert state._last_sent_developer_prompt == "pending_dev"
    assert "file_pending" in state._sent_file_ids


@pytest.mark.asyncio
async def test_cancel_during_pdf_upload_blocks_billed_request(tmp_path: Path) -> None:
    """PDF アップロード中にキャンセルされた場合、新規生成リクエストを一切送信しないことを検証します。"""
    import asyncio

    pdf_file = tmp_path / "report.pdf"
    pdf_file.write_bytes(b"%PDF-1.4 dummy")

    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.analysis_method = AnalysisMethod.DIRECT
    state.config.use_file_search = False
    state.config.active_pdf_path = str(pdf_file)

    upload_started = asyncio.Event()
    upload_release = asyncio.Event()

    async def slow_upload(_path: str, purpose: str = "assistants") -> MagicMock:
        upload_started.set()
        await upload_release.wait()
        file_obj = MagicMock()
        file_obj.id = "file-uploaded"
        return file_obj

    mock_client = MagicMock()
    mock_client.upload_file = slow_upload
    state.client = mock_client

    mock_usecase = MagicMock()
    mock_usecase.execute_analysis_stream = MagicMock()
    state.llm_usecase = mock_usecase

    task = asyncio.create_task(state.handle_submit("質問", "プロンプト", show_user_prompt=False))
    await upload_started.wait()
    await state.cancel_generation()
    upload_release.set()
    await task

    mock_usecase.execute_analysis_stream.assert_not_called()
    assert state.is_processing is False


@pytest.mark.asyncio
async def test_set_pdf_and_method_reset_chain_and_invalid_reasoning_fails_before_upload(tmp_path: Path) -> None:
    """PDF/方式切替時に会話チェーンがリセットされ、不正な reasoning='none' はアップロード前に拒否されることを検証します。"""
    pdf1 = tmp_path / "a.pdf"
    pdf1.write_bytes(b"%PDF-1.4 a")
    pdf2 = tmp_path / "b.pdf"
    pdf2.write_bytes(b"%PDF-1.4 b")

    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.active_pdf_path = str(pdf1)
    state.config.last_response_id = "resp_chain_1"
    state.config.last_response_model = "gpt-6.2-sol"

    await state.set_active_pdf(str(pdf2))
    assert state.config.last_response_id is None
    assert state.config.last_response_model is None

    state.config.last_response_id = "resp_chain_2"
    await state.set_analysis_method(AnalysisMethod.RAG)
    assert state.config.last_response_id is None

    # Invalid reasoning_effort == "none" on gpt-6.2-sol must fail before upload
    state.config.analysis_method = AnalysisMethod.DIRECT
    state.config.use_file_search = False
    state.config.model = "gpt-6.2-sol"
    state.config.reasoning_effort = "none"
    mock_client = MagicMock()
    mock_client.upload_file = AsyncMock()
    state.client = mock_client
    errors: list[tuple[str, str]] = []

    async def cap_err(title: str, msg: str) -> None:
        errors.append((title, msg))

    state.on_error = cap_err
    await state.handle_submit("質問", "指示", show_user_prompt=False)
    mock_client.upload_file.assert_not_awaited()
    assert len(errors) == 1
    assert "none" in errors[0][1]


@pytest.mark.asyncio
async def test_prompt_load_error_blocks_preset_submit() -> None:
    """PromptManager のロードエラー時にプリセット分析が API 送信されずエラー停止することを検証します。"""
    state = AppState()
    state.config.api_key = "sk-test-123"
    state.prompt_manager.load_error = "broken prompts"
    errors: list[tuple[str, str]] = []

    async def cap_err(title: str, msg: str) -> None:
        errors.append((title, msg))

    state.on_error = cap_err
    await state.handle_preset_submit("財務分析")
    assert len(errors) == 1
    assert errors[0][0] == "プロンプト読み込みエラー"


@pytest.mark.asyncio
async def test_cancel_generation_dispatches_once_and_llm_usecase_exits_immediately() -> None:
    """cancel_generation の連打でも cancel_response が1回しか送信されず、LLMUseCase が待機中に即中断することを検証します。"""
    import asyncio

    from src.application.usecases.llm_usecase import LLMUseCase

    state = AppState()
    state.is_processing = True
    state._active_response_id = "resp_once"
    mock_client = MagicMock()
    mock_client.cancel_response = AsyncMock(return_value="cancelled")
    state.client = mock_client

    await state.cancel_generation()
    await state.cancel_generation()
    mock_client.cancel_response.assert_awaited_once_with("resp_once")

    # LLMUseCase exits immediately when cancel_event fires while stream is blocked
    blocker = asyncio.Event()

    async def hanging_stream(_payload: ResponseRequestPayload) -> AsyncGenerator[StreamResult]:
        yield StreamResponseCreated(response_id="resp_hang")
        await blocker.wait()

    uc_client = MagicMock()
    uc_client.stream_analysis = hanging_stream
    uc_client.cancel_response = AsyncMock()
    uc = LLMUseCase(uc_client)
    ev = asyncio.Event()
    payload = ResponseRequestPayload(model="gpt-6.2-sol", input="hi")

    received: list[StreamResult] = []

    async def consume() -> None:
        async for item in uc.execute_analysis_stream(payload, ev):
            received.append(item)

    task = asyncio.create_task(consume())
    await asyncio.sleep(0.02)
    ev.set()
    await asyncio.wait_for(task, timeout=1.0)
    uc_client.cancel_response.assert_not_awaited()


def test_app_state_init_with_saved_api_key_outside_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    """イベントループ外で保存済み API キーが存在する状態でも AppState() が RuntimeError なく初期化できることを検証します。"""
    from src.models import UserConfig

    monkeypatch.setattr("src.state.ConfigManager.load", lambda: UserConfig(api_key="sk-saved-sync-key"))
    state = AppState()
    assert state.client is not None
    assert state.rag_usecase is not None


@pytest.mark.asyncio
async def test_refresh_vector_stores_drops_stale_and_shutdown_cancels_tasks() -> None:
    """refresh_vector_stores の世代番号制御、preset 二重送信防止、shutdown のキャンセル処理を検証します。"""
    import asyncio
    from types import SimpleNamespace

    state = AppState()
    for bg in list(state._background_tasks):
        bg.cancel()
    state._background_tasks.clear()
    gate = asyncio.Event()
    calls = 0

    async def fake_list() -> list[SimpleNamespace]:
        nonlocal calls
        calls += 1
        if calls == 1:
            await gate.wait()
            return [SimpleNamespace(id="vs_old", name="Old")]
        return [SimpleNamespace(id="vs_new", name="New")]

    mock_rag = MagicMock()
    mock_rag.list_vector_stores = fake_list
    state.rag_usecase = mock_rag

    updated: list[list[str]] = []

    async def cap_vs(vals: list[str]) -> None:
        updated.append(vals)

    state.on_vs_updated = cap_vs

    t1 = asyncio.create_task(state.refresh_vector_stores())
    await asyncio.sleep(0.01)
    t2 = asyncio.create_task(state.refresh_vector_stores())
    await t2
    gate.set()
    await t1

    assert updated == [["New (vs_new)"]]

    # Shutdown cancels active generation and background task
    bg_blocker = asyncio.Event()
    bg_task = asyncio.create_task(bg_blocker.wait())
    state._background_tasks.add(bg_task)
    state.is_processing = True
    state._active_response_id = "resp_shut"
    mock_client = MagicMock()
    mock_client.cancel_response = AsyncMock(return_value="cancelled")
    state.client = mock_client

    await state.shutdown()
    mock_client.cancel_response.assert_awaited_once_with("resp_shut")
    assert bg_task.cancelled()

    # Hanging cancel_response must not block shutdown past cancel_timeout
    hang_event = asyncio.Event()

    async def hanging_cancel(_resp_id: str) -> str | None:
        await hang_event.wait()
        return None

    state.is_processing = True
    state._cancel_dispatched = False
    state._active_response_id = "resp_hang"
    mock_client.cancel_response = hanging_cancel
    await asyncio.wait_for(state.shutdown(cancel_timeout=0.05), timeout=1.0)


@pytest.mark.asyncio
async def test_cancel_generation_race_and_disconnect_still_cancels_server() -> None:
    """cancel_event.set() 後の通知 await 中に _active_response_id がクリアされたり通知が例外送出しても cancel_response が呼ばれることを検証します。"""
    state = AppState()
    state.is_processing = True
    state._active_response_id = "resp_race_1"
    mock_client = MagicMock()
    mock_client.cancel_response = AsyncMock(return_value="cancelled")
    state.client = mock_client

    async def notify_clears_and_fails(_text: str, _tag: str) -> None:
        state._active_response_id = None
        raise RuntimeError("page disconnected")

    state.on_text_delta = notify_clears_and_fails
    await state.cancel_generation()
    mock_client.cancel_response.assert_awaited_once_with("resp_race_1")


@pytest.mark.asyncio
async def test_early_cancel_before_response_created_cancels_on_server() -> None:
    """response.created 到達前にキャンセルされた場合でも、ID受信直後に cancel_response を呼びロールバックすることを検証します。"""
    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.last_response_id = "resp_prev"
    mock_client = MagicMock()
    mock_client.cancel_response = AsyncMock(return_value="cancelled")
    state.client = mock_client

    async def early_cancel_stream(
        _payload: ResponseRequestPayload, cancel_event: object
    ) -> AsyncGenerator[StreamResult]:
        # Simulate user pressing Stop before response.created arrives
        state.cancel_event.set()
        yield StreamResponseCreated(response_id="resp_early_1")
        yield StreamTextDelta(delta="should not appear")

    mock_usecase = MagicMock()
    mock_usecase.execute_analysis_stream = early_cancel_stream
    state.llm_usecase = mock_usecase

    logged: list[tuple[str, str]] = []

    async def cap_text(text: str, tag: str) -> None:
        logged.append((tag, text))

    state.on_text_delta = cap_text
    await state.handle_submit("質問", "dev", show_user_prompt=False)

    mock_client.cancel_response.assert_awaited_once_with("resp_early_1")
    assert state.config.last_response_id == "resp_prev"
    assert state.reloadable_response_id is None
    assert not any(tag == "ai" for tag, _ in logged)


@pytest.mark.asyncio
async def test_handle_preset_submit_prevalidates_before_clear_context(tmp_path: Path) -> None:
    """APIキー未設定・PDF不在・プロンプト不在時に clear_context が呼ばれないことを検証します。"""
    state = AppState()
    cleared = False

    async def mark_cleared() -> None:
        nonlocal cleared
        cleared = True

    state.on_clear_text = mark_cleared
    state.on_error = AsyncMock()
    state.config.last_response_id = "resp_keep"

    # 1. Missing API key
    state.config.api_key = None
    state.client = None
    pdf = tmp_path / "ok.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    state.config.active_pdf_path = str(pdf)
    await state.handle_preset_submit("財務分析")
    assert cleared is False
    assert state.config.last_response_id == "resp_keep"

    # 2. Missing PDF file on disk
    state.config.api_key = "sk-test-123"
    state.client = MagicMock()
    state.config.active_pdf_path = str(tmp_path / "missing.pdf")
    await state.handle_preset_submit("財務分析")
    assert cleared is False
    assert state.config.last_response_id == "resp_keep"

    # 3. Missing prompt mode
    state.config.active_pdf_path = str(pdf)
    await state.handle_preset_submit("存在しないモード")
    assert cleared is False
    assert state.config.last_response_id == "resp_keep"


@pytest.mark.asyncio
async def test_simple_mode_forces_direct_without_mutating_rag_config(tmp_path: Path) -> None:
    """シンプルモードでは保存済み RAG 設定を上書きせず、リクエスト構築時に常に DIRECT 扱いとすることを検証します。"""
    pdf = tmp_path / "report.pdf"
    pdf.write_bytes(b"%PDF-1.4 dummy")

    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.view_mode = ViewMode.SIMPLE
    state.config.analysis_method = AnalysisMethod.RAG
    state.config.use_file_search = True
    state.config.current_vector_store_id = "Store (vs_old)"
    state.config.active_pdf_path = str(pdf)

    captured_payloads: list[ResponseRequestPayload] = []

    mock_client = MagicMock()
    mock_client.upload_file = AsyncMock(return_value=MagicMock(id="file_pdf_1"))
    state.client = mock_client

    async def fake_stream(payload: ResponseRequestPayload, _cancel: object) -> AsyncGenerator[StreamResult]:
        captured_payloads.append(payload)
        yield StreamResponseCreated(response_id=f"resp_{len(captured_payloads)}")
        yield StreamUsage(input_tokens=10, output_tokens=5, total_tokens=15)

    mock_usecase = MagicMock()
    mock_usecase.execute_analysis_stream = fake_stream
    state.llm_usecase = mock_usecase

    # Turn 1 & Turn 2 follow-up
    await state.handle_submit("1回目", "dev", show_user_prompt=False)
    await state.handle_submit("2回目", "dev", show_user_prompt=False)

    assert len(captured_payloads) == 2
    assert all(p.tools is None for p in captured_payloads)
    # Saved Advanced RAG settings must remain intact
    assert state.config.analysis_method == AnalysisMethod.RAG
    assert state.config.use_file_search is True


@pytest.mark.asyncio
async def test_update_api_key_blocked_while_processing() -> None:
    """生成中は update_api_key がクライアント・APIキーを変更しないことを検証します。"""
    state = AppState()
    state.config.api_key = "sk-initial"
    state.is_processing = True
    errors: list[tuple[str, str]] = []

    async def cap_err(title: str, msg: str) -> None:
        errors.append((title, msg))

    state.on_error = cap_err
    await state.update_api_key("sk-changed")

    assert state.config.api_key == "sk-initial"
    assert len(errors) == 1
    assert errors[0][0] == "処理中です"


@pytest.mark.asyncio
async def test_reload_last_response_clears_reloadable_id_on_cancel_and_cancelled_status() -> None:
    """in_progress 再開中の cancel_generation() および cancelled ステータス時に reloadable_response_id 等がクリアされることを検証します。"""
    import asyncio

    from src.models import RetrievedResponse, StreamCancelled

    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.last_response_id = "resp_prev_valid"
    state.reloadable_response_id = "resp_in_progress_1"
    state.reloadable_response_model = "gpt-6.2-sol"
    state._pending_developer_prompt = "pending dev"
    state._pending_file_id = "file_pending"

    mock_client = MagicMock()
    mock_client.cancel_response = AsyncMock(return_value="cancelled")
    state.client = mock_client

    mock_usecase = MagicMock()
    mock_usecase.retrieve_response = AsyncMock(
        return_value=RetrievedResponse(response_id="resp_in_progress_1", status="in_progress")
    )

    async def resume_and_cancel(
        response_id: str,
        *,
        starting_after: int | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncGenerator[StreamResult]:
        yield StreamTextDelta(delta='{"markdown_content": "partial')
        await state.cancel_generation()
        yield StreamCancelled(reason="cancelled")

    mock_usecase.resume_response_stream = resume_and_cancel
    state.llm_usecase = mock_usecase

    await state.reload_last_response()
    assert state.reloadable_response_id is None
    assert state.reloadable_response_model is None
    assert state._pending_developer_prompt is None
    assert state._pending_file_id is None
    assert state.config.last_response_id == "resp_prev_valid"
    mock_client.cancel_response.assert_awaited_once_with("resp_in_progress_1")

    # retrieved.status == "cancelled" also clears reloadable state
    state.reloadable_response_id = "resp_cancelled_server"
    state.reloadable_response_model = "gpt-6.2-sol"
    state._pending_developer_prompt = "pending dev 2"
    state._pending_file_id = "file_pending_2"
    mock_usecase.retrieve_response = AsyncMock(
        return_value=RetrievedResponse(response_id="resp_cancelled_server", status="cancelled")
    )

    await state.reload_last_response()
    assert state.reloadable_response_id is None
    assert state.reloadable_response_model is None
    assert state._pending_developer_prompt is None
    assert state._pending_file_id is None
    assert state.config.last_response_id == "resp_prev_valid"


@pytest.mark.asyncio
async def test_handle_submit_extracts_trailing_vs_id_with_parentheses() -> None:
    """RAGモードでストア名に括弧が含まれても末尾の Vector Store ID を正しく抽出することを検証します。"""
    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.view_mode = ViewMode.ADVANCED
    state.config.analysis_method = AnalysisMethod.RAG
    state.config.use_file_search = True
    state.config.current_vector_store_id = "Toyota (FY2025) (vs_toyota_99)"
    state.client = MagicMock()

    captured: list[ResponseRequestPayload] = []

    async def fake_stream(payload: ResponseRequestPayload, _ev: object) -> AsyncGenerator[StreamResult]:
        captured.append(payload)
        yield StreamResponseCreated(response_id="resp_rag_1")
        yield StreamUsage(input_tokens=1, output_tokens=1, total_tokens=2)

    mock_usecase = MagicMock()
    mock_usecase.execute_analysis_stream = fake_stream
    state.llm_usecase = mock_usecase

    await state.handle_submit("質問", "dev", show_user_prompt=False)
    assert len(captured) == 1
    assert captured[0].tools is not None
    assert captured[0].tools[0].vector_store_ids == ["vs_toyota_99"]


@pytest.mark.asyncio
async def test_set_view_mode_resets_conversation_chain_only_on_change() -> None:
    """set_view_mode がモード変更時のみ会話チェーンをリセットすることを検証します。"""
    state = AppState()
    state.config.view_mode = ViewMode.SIMPLE
    state.config.last_response_id = "resp_chain_1"
    state.reloadable_response_id = "resp_chain_1"
    state._last_sent_developer_prompt = "dev prompt"
    state._sent_file_ids.add("file_1")

    await state.set_view_mode(ViewMode.SIMPLE)
    assert state.config.last_response_id == "resp_chain_1"
    assert state.reloadable_response_id == "resp_chain_1"

    await state.set_view_mode(ViewMode.ADVANCED)
    assert state.config.view_mode == ViewMode.ADVANCED
    assert state.config.last_response_id is None
    assert state.reloadable_response_id is None
    assert state._last_sent_developer_prompt is None
    assert not state._sent_file_ids


@pytest.mark.asyncio
async def test_handle_preset_submit_simple_mode_overrides_without_mutating_config(tmp_path: Path) -> None:
    """Simpleモードのプリセット実行が詳細モードの model/reasoning_effort を上書きせず初期値で送信することを検証します。"""
    pdf = tmp_path / "sample.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%test")

    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.view_mode = ViewMode.SIMPLE
    state.config.active_pdf_path = str(pdf)
    state.config.model = "gpt-6.1-terra"
    state.config.reasoning_effort = "none"
    state._uploaded_file_cache[(str(pdf.resolve()), pdf.stat().st_mtime_ns, pdf.stat().st_size)] = "file_pdf_1"
    state.client = MagicMock()

    captured: list[ResponseRequestPayload] = []

    async def fake_stream(payload: ResponseRequestPayload, _ev: object) -> AsyncGenerator[StreamResult]:
        captured.append(payload)
        yield StreamResponseCreated(response_id="resp_simple_1")
        yield StreamUsage(input_tokens=10, output_tokens=20, total_tokens=30)

    mock_usecase = MagicMock()
    mock_usecase.execute_analysis_stream = fake_stream
    state.llm_usecase = mock_usecase

    await state.handle_preset_submit("財務分析")
    assert len(captured) == 1
    assert captured[0].model == AppConfigDefaults.DEFAULT_MODEL
    assert captured[0].reasoning is not None
    assert captured[0].reasoning.effort == AppConfigDefaults.DEFAULT_REASONING
    assert state.config.model == "gpt-6.1-terra"
    assert state.config.reasoning_effort == "none"
    assert state.config.last_response_model == AppConfigDefaults.DEFAULT_MODEL


@pytest.mark.asyncio
async def test_reload_last_response_cancels_while_waiting_on_retrieve() -> None:
    """reload_last_response が retrieve_response 待機中に cancel_event で即中断し状態クリアすることを検証します。"""
    import asyncio

    state = AppState()
    state.config.api_key = "sk-test-123"
    state.reloadable_response_id = "resp_wait_1"
    state.reloadable_response_model = "gpt-6.2-sol"
    state._pending_developer_prompt = "pending dev"
    state._pending_file_id = "file_pending"

    mock_client = MagicMock()
    mock_client.cancel_response = AsyncMock(return_value="cancelled")
    state.client = mock_client

    started = asyncio.Event()
    blocker = asyncio.Event()

    async def slow_retrieve(_resp_id: str) -> RetrievedResponse:
        started.set()
        await blocker.wait()
        return RetrievedResponse(response_id="resp_wait_1", status="completed", output_text="too late")

    mock_usecase = MagicMock()
    mock_usecase.retrieve_response = slow_retrieve
    state.llm_usecase = mock_usecase

    reload_task = asyncio.create_task(state.reload_last_response())
    await started.wait()
    await state.cancel_generation()
    await asyncio.wait_for(reload_task, timeout=2.0)

    mock_client.cancel_response.assert_awaited_once_with("resp_wait_1")
    assert state.reloadable_response_id is None
    assert state.reloadable_response_model is None
    assert state._pending_developer_prompt is None
    assert state._pending_file_id is None


@pytest.mark.asyncio
async def test_handle_submit_clears_reloadable_on_cancelled_and_terminal_error_and_inits_pending() -> None:
    """StreamCancelled/終端StreamErrorでreloadable_*をクリアし、切断/Incompleteでは保持することを検証します。"""
    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.view_mode = ViewMode.ADVANCED
    state.config.analysis_method = AnalysisMethod.DIRECT
    state.config.use_file_search = False
    state.client = MagicMock()
    state._pending_developer_prompt = "stale dev"
    state._pending_file_id = "stale_file"

    # Case 1: StreamCancelled clears reloadable state
    async def cancel_stream(_payload: ResponseRequestPayload, _ev: object) -> AsyncGenerator[StreamResult]:
        assert state._pending_developer_prompt is None
        assert state._pending_file_id is None
        yield StreamResponseCreated(response_id="resp_cancel_1")
        yield StreamCancelled(reason="cancelled")

    mock_usecase = MagicMock()
    mock_usecase.execute_analysis_stream = cancel_stream
    state.llm_usecase = mock_usecase
    await state.handle_submit("質問", "dev", show_user_prompt=False)
    assert state.reloadable_response_id is None
    assert state.reloadable_response_model is None
    assert state._pending_developer_prompt is None
    assert state._pending_file_id is None

    # Case 2: StreamError(is_terminal_failure=True) clears reloadable state
    async def failed_stream(_payload: ResponseRequestPayload, _ev: object) -> AsyncGenerator[StreamResult]:
        yield StreamResponseCreated(response_id="resp_fail_1")
        yield StreamError(message="failed", is_terminal_failure=True)

    mock_usecase.execute_analysis_stream = failed_stream
    await state.handle_submit("質問", "dev", show_user_prompt=False)
    assert state.reloadable_response_id is None
    assert state.reloadable_response_model is None
    assert state._pending_developer_prompt is None
    assert state._pending_file_id is None

    # Case 3: disconnect StreamError(is_terminal_failure=False) preserves reloadable state
    async def disconnect_stream(_payload: ResponseRequestPayload, _ev: object) -> AsyncGenerator[StreamResult]:
        yield StreamResponseCreated(response_id="resp_disc_1")
        yield StreamError(message="disconnected", is_terminal_failure=False)

    mock_usecase.execute_analysis_stream = disconnect_stream
    await state.handle_submit("質問", "dev", show_user_prompt=False)
    assert state.reloadable_response_id == "resp_disc_1"
    assert state.reloadable_response_model == state.config.model

    # Case 4: reload_last_response with status="failed" clears reloadable state
    mock_usecase.retrieve_response = AsyncMock(
        return_value=RetrievedResponse(response_id="resp_disc_1", status="failed", error_message="boom")
    )
    await state.reload_last_response()
    assert state.reloadable_response_id is None
    assert state.reloadable_response_model is None
    assert state._pending_developer_prompt is None
    assert state._pending_file_id is None


@pytest.mark.asyncio
async def test_app_state_init_does_not_schedule_refresh_vector_stores() -> None:
    """AppState.__init__ は init_client(refresh_stores=False) を呼び自動更新タスクを起動しないことを検証します。"""
    import asyncio
    from unittest.mock import patch

    mock_cfg = UserConfig(api_key="sk-init-test")
    with (
        patch("src.state.ConfigManager.load", return_value=mock_cfg),
        patch.object(AppState, "refresh_vector_stores", new_callable=AsyncMock) as mock_refresh,
    ):
        state = AppState()
        await asyncio.sleep(0)
        assert state.client is not None
        assert len(state._background_tasks) == 0
        mock_refresh.assert_not_awaited()

        # update_api_key keeps default refresh_stores=True
        with patch.object(state, "save_config"):
            await state.update_api_key("sk-init-test-2", silent=True)
        await asyncio.sleep(0)
        mock_refresh.assert_awaited_once()


@pytest.mark.asyncio
async def test_set_target_job_role_updates_config() -> None:
    """set_target_job_role が config.target_job_role を更新してベストエフォート保存することを検証します。"""
    from unittest.mock import patch

    state = AppState()
    with patch.object(state, "_save_config_best_effort") as mock_save:
        await state.set_target_job_role("法人営業")
    assert state.config.target_job_role == "法人営業"
    mock_save.assert_called_once()


@pytest.mark.asyncio
async def test_handle_preset_submit_applies_target_job_role_for_financial_mode(tmp_path: Path) -> None:
    """財務分析のプリセット実行で志望職種がdeveloperプロンプトへ置換反映され、未入力時はプレースホルダが残ることを検証します。"""
    from src.core.prompts import TARGET_JOB_ROLE_PLACEHOLDER

    pdf = tmp_path / "sample.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%test")

    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.view_mode = ViewMode.SIMPLE
    state.config.active_pdf_path = str(pdf)
    state._uploaded_file_cache[(str(pdf.resolve()), pdf.stat().st_mtime_ns, pdf.stat().st_size)] = "file_pdf_1"
    state.client = MagicMock()

    captured: list[ResponseRequestPayload] = []

    async def fake_stream(payload: ResponseRequestPayload, _ev: object) -> AsyncGenerator[StreamResult]:
        captured.append(payload)
        yield StreamResponseCreated(response_id=f"resp_role_{len(captured)}")
        yield StreamUsage(input_tokens=10, output_tokens=20, total_tokens=30)

    mock_usecase = MagicMock()
    mock_usecase.execute_analysis_stream = fake_stream
    state.llm_usecase = mock_usecase

    state.config.target_job_role = "研究開発"
    await state.handle_preset_submit("財務分析")
    assert len(captured) == 1
    assert isinstance(captured[0].input, list)
    dev_text_with_role = "\n".join(str(msg.content) for msg in captured[0].input if msg.role == "developer")
    assert "研究開発" in dev_text_with_role
    assert TARGET_JOB_ROLE_PLACEHOLDER not in dev_text_with_role

    state.config.target_job_role = ""
    await state.handle_preset_submit("財務分析")
    assert len(captured) == 2
    assert isinstance(captured[1].input, list)
    dev_text_blank = "\n".join(str(msg.content) for msg in captured[1].input if msg.role == "developer")
    assert TARGET_JOB_ROLE_PLACEHOLDER in dev_text_blank


@pytest.mark.asyncio
async def test_simple_financial_uses_structured_schema_while_other_modes_and_advanced_keep_default(
    tmp_path: Path,
) -> None:
    """シンプルモードの財務分析のみ専用JSON Schemaを使用し、他モードや詳細モードは既定スキーマを維持することを検証します。"""
    from src.core.entry_sheet_report_schema import ENTRY_SHEET_SCHEMA_NAME
    from src.core.financial_report_schema import FINANCIAL_ANALYSIS_SCHEMA_NAME
    from src.core.human_capital_report_schema import HUMAN_CAPITAL_SCHEMA_NAME
    from src.core.prompts import (
        SIMPLE_ENTRY_SHEET_STRUCTURED_OUTPUT_ADDENDUM,
        SIMPLE_FINANCIAL_STRUCTURED_OUTPUT_ADDENDUM,
        SIMPLE_HUMAN_CAPITAL_STRUCTURED_OUTPUT_ADDENDUM,
    )

    pdf = tmp_path / "sample.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%test")

    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.active_pdf_path = str(pdf)
    state._uploaded_file_cache[(str(pdf.resolve()), pdf.stat().st_mtime_ns, pdf.stat().st_size)] = "file_pdf_1"
    state.client = MagicMock()

    captured: list[ResponseRequestPayload] = []

    async def fake_stream(payload: ResponseRequestPayload, _ev: object) -> AsyncGenerator[StreamResult]:
        captured.append(payload)
        yield StreamResponseCreated(response_id=f"resp_schema_{len(captured)}")
        yield StreamUsage(input_tokens=10, output_tokens=20, total_tokens=30)

    mock_usecase = MagicMock()
    mock_usecase.execute_analysis_stream = fake_stream
    state.llm_usecase = mock_usecase

    # 1. Simple mode + 財務分析 -> financial_analysis_report schema + addendum
    state.config.view_mode = ViewMode.SIMPLE
    state.config.target_job_role = "法人営業"
    await state.handle_preset_submit("財務分析")
    assert len(captured) == 1
    assert captured[0].text is not None
    assert captured[0].text.format.name == FINANCIAL_ANALYSIS_SCHEMA_NAME
    assert captured[0].text.format.strict is True
    assert isinstance(captured[0].input, list)
    dev_simple_fin = "\n".join(str(msg.content) for msg in captured[0].input if msg.role == "developer")
    assert "### STRUCTURED OUTPUT FORMAT (SIMPLE MODE)" in dev_simple_fin
    assert "法人営業" in dev_simple_fin
    assert SIMPLE_FINANCIAL_STRUCTURED_OUTPUT_ADDENDUM.splitlines()[0] in dev_simple_fin

    # 2. Simple mode + 人的資本分析 -> human_capital_analysis_report schema + addendum + target role
    await state.handle_preset_submit("人的資本分析")
    assert len(captured) == 2
    assert captured[1].text is not None
    assert captured[1].text.format.name == HUMAN_CAPITAL_SCHEMA_NAME
    assert captured[1].text.format.strict is True
    assert isinstance(captured[1].input, list)
    dev_simple_hc = "\n".join(str(msg.content) for msg in captured[1].input if msg.role == "developer")
    assert "### STRUCTURED OUTPUT FORMAT (SIMPLE MODE)" in dev_simple_hc
    assert "法人営業" in dev_simple_hc
    assert SIMPLE_HUMAN_CAPITAL_STRUCTURED_OUTPUT_ADDENDUM.splitlines()[0] in dev_simple_hc

    # 3. Simple mode + 志望動機検討 -> entry_sheet_motivation_report schema + addendum + target role
    await state.handle_preset_submit("志望動機検討")
    assert len(captured) == 3
    assert captured[2].text is not None
    assert captured[2].text.format.name == ENTRY_SHEET_SCHEMA_NAME
    assert captured[2].text.format.strict is True
    assert isinstance(captured[2].input, list)
    dev_simple_es = "\n".join(str(msg.content) for msg in captured[2].input if msg.role == "developer")
    assert "### STRUCTURED OUTPUT FORMAT (SIMPLE MODE)" in dev_simple_es
    assert "法人営業" in dev_simple_es
    assert SIMPLE_ENTRY_SHEET_STRUCTURED_OUTPUT_ADDENDUM.splitlines()[0] in dev_simple_es

    # 4. Advanced mode + 財務分析 / 人的資本分析 / 志望動機検討 prompt -> default markdown_response without simple addendum
    state.config.view_mode = ViewMode.ADVANCED
    await state.clear_context()
    await state.handle_submit("分析して", state.get_system_prompt("財務分析"), show_user_prompt=False)
    assert len(captured) == 4
    assert captured[3].text is not None
    assert captured[3].text.format.name == "markdown_response"
    assert isinstance(captured[3].input, list)
    dev_adv_fin = "\n".join(str(msg.content) for msg in captured[3].input if msg.role == "developer")
    assert "### STRUCTURED OUTPUT FORMAT (SIMPLE MODE)" not in dev_adv_fin

    await state.clear_context()
    await state.handle_submit("分析して", state.get_system_prompt("人的資本分析"), show_user_prompt=False)
    assert len(captured) == 5
    assert captured[4].text is not None
    assert captured[4].text.format.name == "markdown_response"
    assert isinstance(captured[4].input, list)
    dev_adv_hc = "\n".join(str(msg.content) for msg in captured[4].input if msg.role == "developer")
    assert "### STRUCTURED OUTPUT FORMAT (SIMPLE MODE)" not in dev_adv_hc

    await state.clear_context()
    await state.handle_submit("分析して", state.get_system_prompt("志望動機検討"), show_user_prompt=False)
    assert len(captured) == 6
    assert captured[5].text is not None
    assert captured[5].text.format.name == "markdown_response"
    assert isinstance(captured[5].input, list)
    dev_adv_es = "\n".join(str(msg.content) for msg in captured[5].input if msg.role == "developer")
    assert "### STRUCTURED OUTPUT FORMAT (SIMPLE MODE)" not in dev_adv_es


@pytest.mark.asyncio
async def test_set_view_mode_blocked_while_processing_or_submitting_preset() -> None:
    """is_processing / _submitting_preset 中の set_view_mode が状態変更・リセットを行わず通知のみ呼ぶことを検証します。"""
    state = AppState()
    state.config.view_mode = ViewMode.SIMPLE
    state.config.last_response_id = "resp_keep"
    state.reloadable_response_id = "resp_keep"

    notified = 0

    async def on_changed() -> None:
        nonlocal notified
        notified += 1

    state.on_state_change = on_changed

    state.is_processing = True
    await state.set_view_mode(ViewMode.ADVANCED)
    assert state.config.view_mode == ViewMode.SIMPLE
    assert state.config.last_response_id == "resp_keep"
    assert state.reloadable_response_id == "resp_keep"
    assert notified == 1

    state.is_processing = False
    state._submitting_preset = True
    await state.set_view_mode(ViewMode.ADVANCED)
    assert state.config.view_mode == ViewMode.SIMPLE
    assert state.config.last_response_id == "resp_keep"
    assert state.reloadable_response_id == "resp_keep"
    assert notified == 2


@pytest.mark.asyncio
async def test_multiturn_turn2_pre_created_error_clears_reloadable_and_preserves_turn1_chain() -> None:
    """2ターン目が response.created 前に失敗した場合、1ターン目の会話チェーンを維持しつつ reloadable をクリアすることを検証します。"""
    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.view_mode = ViewMode.ADVANCED
    state.config.analysis_method = AnalysisMethod.DIRECT
    state.config.use_file_search = False
    state.client = MagicMock()

    infos: list[tuple[str, str]] = []

    async def on_info(title: str, msg: str) -> None:
        infos.append((title, msg))

    state.on_info = on_info
    mock_usecase = MagicMock()
    mock_usecase.retrieve_response = AsyncMock()
    state.llm_usecase = mock_usecase

    async def turn1_stream(_payload: ResponseRequestPayload, _ev: object) -> AsyncGenerator[StreamResult]:
        yield StreamResponseCreated(response_id="resp_1")
        yield StreamTextDelta(delta='{"markdown_content": "# Turn 1"}')
        yield StreamUsage(input_tokens=100, output_tokens=50, total_tokens=150)

    mock_usecase.execute_analysis_stream = turn1_stream
    await state.handle_submit("1ターン目", "dev", show_user_prompt=False)
    assert state.config.last_response_id == "resp_1"
    assert state.reloadable_response_id == "resp_1"

    async def turn2_pre_created_error(_payload: ResponseRequestPayload, _ev: object) -> AsyncGenerator[StreamResult]:
        yield StreamError(message="429 rate limit", is_terminal_failure=False)

    mock_usecase.execute_analysis_stream = turn2_pre_created_error
    await state.handle_submit("2ターン目", "dev", show_user_prompt=False)

    assert state.config.last_response_id == "resp_1"
    assert state.reloadable_response_id is None
    assert state.reloadable_response_model is None

    await state.reload_last_response()
    mock_usecase.retrieve_response.assert_not_awaited()
    assert any(title == "再読み込み不可" for title, _ in infos)


@pytest.mark.asyncio
async def test_multiturn_turn2_cancelled_or_terminal_failure_does_not_fallback_to_turn1() -> None:
    """2ターン目が response.created 後にキャンセルまたは終端エラーとなった場合、1ターン目へフォールバックしないことを検証します。"""
    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.view_mode = ViewMode.ADVANCED
    state.config.analysis_method = AnalysisMethod.DIRECT
    state.config.use_file_search = False
    state.config.last_response_id = "resp_1"
    state.reloadable_response_id = "resp_1"
    mock_client = MagicMock()
    mock_client.cancel_response = AsyncMock(return_value="cancelled")
    state.client = mock_client

    mock_usecase = MagicMock()
    mock_usecase.retrieve_response = AsyncMock()
    state.llm_usecase = mock_usecase

    # Subcase A: user cancel after response.created("resp_2")
    async def turn2_cancel(_payload: ResponseRequestPayload, _ev: object) -> AsyncGenerator[StreamResult]:
        yield StreamResponseCreated(response_id="resp_2")
        await state.cancel_generation()
        yield StreamCancelled(reason="cancelled")

    mock_usecase.execute_analysis_stream = turn2_cancel
    await state.handle_submit("2ターン目キャンセル", "dev", show_user_prompt=False)
    assert state.config.last_response_id == "resp_1"
    assert state.reloadable_response_id is None
    await state.reload_last_response()
    mock_usecase.retrieve_response.assert_not_awaited()

    # Subcase B: terminal StreamError after response.created("resp_2")
    state.reloadable_response_id = "resp_1"

    async def turn2_failed(_payload: ResponseRequestPayload, _ev: object) -> AsyncGenerator[StreamResult]:
        yield StreamResponseCreated(response_id="resp_2")
        yield StreamError(message="failed", is_terminal_failure=True)

    mock_usecase.execute_analysis_stream = turn2_failed
    await state.handle_submit("2ターン目失敗", "dev", show_user_prompt=False)
    assert state.config.last_response_id == "resp_1"
    assert state.reloadable_response_id is None
    await state.reload_last_response()
    mock_usecase.retrieve_response.assert_not_awaited()


@pytest.mark.asyncio
async def test_multiturn_turn2_disconnect_rolls_back_chain_and_reloads_turn2() -> None:
    """2ターン目が response.created 後に通信切断した場合、チェーンは1ターン目へ戻り再読み込みは2ターン目を取得することを検証します。"""
    state = AppState()
    state.config.api_key = "sk-test-123"
    state.config.view_mode = ViewMode.ADVANCED
    state.config.analysis_method = AnalysisMethod.DIRECT
    state.config.use_file_search = False
    state.config.last_response_id = "resp_1"
    state.reloadable_response_id = "resp_1"
    state.client = MagicMock()

    mock_usecase = MagicMock()
    mock_usecase.retrieve_response = AsyncMock(
        return_value=RetrievedResponse(
            response_id="resp_2",
            status="completed",
            output_text='{"markdown_content": "# Turn 2 復元"}',
        )
    )
    state.llm_usecase = mock_usecase

    async def turn2_disconnect(_payload: ResponseRequestPayload, _ev: object) -> AsyncGenerator[StreamResult]:
        yield StreamResponseCreated(response_id="resp_2")
        yield StreamError(message="disconnected", is_terminal_failure=False)

    mock_usecase.execute_analysis_stream = turn2_disconnect
    await state.handle_submit("2ターン目切断", "dev", show_user_prompt=False)

    assert state.config.last_response_id == "resp_1"
    assert state.reloadable_response_id == "resp_2"

    await state.reload_last_response()
    mock_usecase.retrieve_response.assert_awaited_once_with("resp_2")
