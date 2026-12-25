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

"""RAG 管理ダイアログ UI の単体テスト。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import flet as ft
import pytest

from src.rag_ui import RAGManagerDialog, show_rag_manager


@pytest.mark.asyncio
async def test_rag_manager_loads_stores_and_updates_buttons() -> None:
    """RAGManagerDialog が Vector Store 一覧をロードし、未選択時は操作ボタンを無効化することを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.overlay = []

    store = SimpleNamespace(
        id="vs_123",
        name="Test Store",
        status="completed",
        usage_bytes=1024,
        file_counts=SimpleNamespace(total=2),
    )
    rag_usecase = MagicMock()
    rag_usecase.list_vector_stores = AsyncMock(return_value=[store])
    rag_usecase.list_files_in_store = AsyncMock(return_value=[])

    await show_rag_manager(page, rag_usecase)

    assert len(page.overlay) == 1
    assert isinstance(page.overlay[0], ft.AlertDialog)
    assert page.overlay[0].open is True
    rag_usecase.list_vector_stores.assert_awaited_once()


@pytest.mark.asyncio
async def test_rag_manager_select_store_enables_actions_and_loads_files() -> None:
    """ストア行選択時にボタンが有効化され、ファイル一覧がロードされることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.overlay = []

    store = SimpleNamespace(
        id="vs_abc",
        name="MyStore",
        status="completed",
        usage_bytes=512,
        file_counts=SimpleNamespace(total=1),
    )
    rag_usecase = MagicMock()
    rag_usecase.list_vector_stores = AsyncMock(return_value=[store])
    rag_usecase.list_files_in_store = AsyncMock(
        return_value=[{"id": "file_1", "filename": "report.pdf", "created_at": 1700000000}]
    )

    dialog = RAGManagerDialog(page, rag_usecase)
    await dialog.open()

    assert len(dialog.store_table.rows) == 1
    assert dialog.rename_store_btn.disabled is True
    assert dialog.del_store_btn.disabled is True
    assert dialog.upload_file_btn.disabled is True

    event = MagicMock()
    event.control = dialog.store_table.rows[0]
    event.data = "true"
    await dialog._on_store_select(event)

    assert dialog.current_store_id == "vs_abc"
    assert dialog.current_store_file_count == 1
    assert dialog.rename_store_btn.disabled is False
    assert dialog.del_store_btn.disabled is False
    assert dialog.upload_file_btn.disabled is False
    assert len(dialog.file_table.rows) == 1


@pytest.mark.asyncio
async def test_rag_manager_dialog_is_modal_and_dismiss_triggers_refresh() -> None:
    """RAG管理ダイアログがモーダルであり、閉じられた際に親画面更新コールバックが呼ばれることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.overlay = []
    rag_usecase = MagicMock()
    rag_usecase.list_vector_stores = AsyncMock(return_value=[])
    refresh_cb = AsyncMock()

    dialog = RAGManagerDialog(page, rag_usecase, on_close_refresh=refresh_cb)
    await dialog.open()

    assert dialog.dialog.modal is True
    assert dialog.dialog in page.overlay

    dialog._on_dialog_dismiss(MagicMock())
    assert dialog.dialog not in page.overlay
    page.run_task.assert_called_once_with(refresh_cb)
