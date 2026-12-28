# Copyright (C) 2026 合同会社ぼっち (bottiLLC)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

"""LLMUseCase および _iter_with_cancel のユニットテスト。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from unittest.mock import MagicMock

import pytest

from src.application.usecases.llm_usecase import LLMUseCase, _iter_with_cancel
from src.models import (
    ResponseRequestPayload,
    StreamError,
    StreamResponseCreated,
    StreamResult,
    StreamStatusNotice,
    StreamTextDelta,
    StreamUsage,
)


@pytest.mark.asyncio
async def test_iter_with_cancel_yields_response_created_even_if_cancelled_simultaneously() -> None:
    """cancel_event 発火と同時に StreamResponseCreated が到着した場合、1回 yield してから中断することを検証します。"""
    cancel_event = asyncio.Event()

    async def fake_stream() -> AsyncGenerator[StreamResult]:
        cancel_event.set()
        yield StreamResponseCreated(response_id="resp_sim_cancel")
        yield StreamTextDelta(delta="must not be yielded")

    events = [ev async for ev in _iter_with_cancel(fake_stream(), cancel_event)]
    assert len(events) == 1
    assert isinstance(events[0], StreamResponseCreated)
    assert events[0].response_id == "resp_sim_cancel"


@pytest.mark.asyncio
async def test_iter_with_cancel_stops_immediately_on_cancel_event() -> None:
    """イベント待機中に cancel_event が発火すると即座に待機を打ち切って終了することを検証します。"""
    cancel_event = asyncio.Event()
    blocker = asyncio.Event()

    async def hanging_stream() -> AsyncGenerator[StreamResult]:
        yield StreamTextDelta(delta="first")
        await blocker.wait()
        yield StreamTextDelta(delta="second")

    received: list[StreamResult] = []

    async def consume() -> None:
        async for ev in _iter_with_cancel(hanging_stream(), cancel_event):
            received.append(ev)
            cancel_event.set()

    await asyncio.wait_for(consume(), timeout=1.0)
    assert len(received) == 1
    assert isinstance(received[0], StreamTextDelta)
    assert received[0].delta == "first"


@pytest.mark.asyncio
async def test_llm_usecase_execute_and_resume_stream_with_cancel_and_error() -> None:
    """execute_analysis_stream と resume_response_stream の正常系・キャンセル・例外処理を検証します。"""
    client = MagicMock()

    async def ok_stream(_payload: ResponseRequestPayload) -> AsyncGenerator[StreamResult]:
        yield StreamResponseCreated(response_id="resp_1")
        yield StreamTextDelta(delta="hello")
        yield StreamUsage(input_tokens=10, output_tokens=5, total_tokens=15)

    client.stream_analysis = ok_stream
    uc = LLMUseCase(client)

    payload = ResponseRequestPayload(model="gpt-6.2-sol", input="hi")
    events = [ev async for ev in uc.execute_analysis_stream(payload)]
    assert isinstance(events[0], StreamStatusNotice)
    assert any(isinstance(e, StreamUsage) for e in events)

    # resume_response_stream normal path
    async def ok_resume(_resp_id: str, starting_after: int | None = None) -> AsyncGenerator[StreamResult]:
        assert starting_after == 42
        yield StreamTextDelta(delta="resumed")
        yield StreamUsage(input_tokens=10, output_tokens=5, total_tokens=15)

    client.resume_response_stream = ok_resume
    resumed = [ev async for ev in uc.resume_response_stream("resp_1", starting_after=42)]
    assert any(isinstance(e, StreamTextDelta) and e.delta == "resumed" for e in resumed)

    # resume_response_stream exception path
    def boom_resume(_resp_id: str, starting_after: int | None = None) -> AsyncGenerator[StreamResult]:
        raise RuntimeError("resume crash")

    client.resume_response_stream = boom_resume
    err_events = [ev async for ev in uc.resume_response_stream("resp_1")]
    assert len(err_events) == 1
    assert isinstance(err_events[0], StreamError)
    assert "resume crash" in err_events[0].message


@pytest.mark.asyncio
async def test_src_app_main_startup_and_error_dialog(monkeypatch: pytest.MonkeyPatch) -> None:
    """src/app.py:main の正常起動および起動例外時の AlertDialog フォールバックを検証します。"""
    import flet as ft

    import src.app as app_mod

    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    mock_state_cls = MagicMock()
    mock_ui_cls = MagicMock()
    monkeypatch.setattr("src.state.AppState", mock_state_cls)
    monkeypatch.setattr("src.ui.SyukatsuSupportApp", mock_ui_cls)

    app_mod.main(page)
    mock_state_cls.assert_called_once()
    mock_ui_cls.assert_called_once()

    # Failure path opens AlertDialog
    page2 = MagicMock(spec=ft.Page)
    page2.window = MagicMock()
    page2.overlay = []
    monkeypatch.setattr("src.state.AppState", MagicMock(side_effect=RuntimeError("boot boom")))
    app_mod.main(page2)
    assert len(page2.overlay) == 1
    assert isinstance(page2.overlay[0], ft.AlertDialog)
    page2.update.assert_called()
