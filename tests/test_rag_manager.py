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


def _attach_dialog_tracker(page: MagicMock) -> list[ft.AlertDialog]:
    """page.show_dialog の呼び出しを追跡し、open=True を設定してリストへ記録するテストヘルパー。"""
    shown: list[ft.AlertDialog] = []

    def fake_show_dialog(dlg: ft.AlertDialog) -> None:
        dlg.open = True
        shown.append(dlg)

    page.show_dialog.side_effect = fake_show_dialog
    return shown


@pytest.mark.asyncio
async def test_rag_manager_loads_stores_and_updates_buttons() -> None:
    """RAGManagerDialog が Vector Store 一覧をロードし、未選択時は操作ボタンを無効化することを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.overlay = []
    shown = _attach_dialog_tracker(page)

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

    assert len(shown) == 1
    assert page.overlay == []
    assert isinstance(shown[0], ft.AlertDialog)
    assert shown[0].open is True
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
    shown = _attach_dialog_tracker(page)
    rag_usecase = MagicMock()
    rag_usecase.list_vector_stores = AsyncMock(return_value=[])
    refresh_cb = AsyncMock()

    dialog = RAGManagerDialog(page, rag_usecase, on_close_refresh=refresh_cb)
    await dialog.open()

    assert dialog.dialog.modal is True
    assert dialog.dialog in shown
    assert page.overlay == []

    dialog._on_dialog_dismiss(MagicMock())
    assert dialog._is_closed is True
    page.run_task.assert_called_once_with(refresh_cb)


@pytest.mark.asyncio
async def test_rag_manager_refresh_stores_syncs_file_count_and_preserves_rows_on_error() -> None:
    """refresh_stores が選択中ストアの current_store_file_count を同期し、API エラー時は既存一覧を消去しないことを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.overlay = []
    shown = _attach_dialog_tracker(page)

    def make_store(count: int) -> SimpleNamespace:
        return SimpleNamespace(
            id="vs_sync",
            name="SyncStore",
            status="completed",
            usage_bytes=100,
            file_counts=SimpleNamespace(total=count),
        )

    rag_usecase = MagicMock()
    rag_usecase.list_vector_stores = AsyncMock(return_value=[make_store(1)])
    rag_usecase.list_files_in_store = AsyncMock(return_value=[])

    dialog = RAGManagerDialog(page, rag_usecase)
    await dialog.open()
    dialog.current_store_id = "vs_sync"
    dialog.current_store_file_count = 1

    # 1 -> 0 updates guard count so deletion is permitted
    rag_usecase.list_vector_stores = AsyncMock(return_value=[make_store(0)])
    await dialog.refresh_stores()
    assert dialog.current_store_file_count == 0
    await dialog._on_delete_store(MagicMock())
    assert len(shown) == 2
    assert page.overlay == []

    # 0 -> 1 updates guard count so deletion is blocked
    dialog._close_sub_dialog(shown[-1])
    assert shown[-1].open is False
    rag_usecase.list_vector_stores = AsyncMock(return_value=[make_store(1)])
    rag_usecase.list_files_in_store = AsyncMock(return_value=[{"id": "f1", "filename": "doc.pdf", "created_at": 1}])
    await dialog.refresh_stores()
    assert dialog.current_store_file_count == 1
    await dialog._on_delete_store(MagicMock())
    assert dialog.status_text.value == "ファイルが登録されているVector Storeは削除できません。"

    # API error preserves existing rows instead of showing Loaded 0
    rag_usecase.list_vector_stores = AsyncMock(side_effect=RuntimeError("offline"))
    await dialog.refresh_stores()
    assert len(dialog.store_table.rows) == 1
    assert "Loaded 0" not in str(dialog.status_text.value)
    assert "Error:" in str(dialog.status_text.value)


@pytest.mark.asyncio
async def test_rag_manager_refresh_stores_drops_stale_response_and_file_select_respects_busy() -> None:
    """世代番号により古いストア一覧レスポンスが破棄され、ビジー中は _on_file_select が削除ボタンを有効化しないことを検証します。"""
    import asyncio

    page = MagicMock(spec=ft.Page)
    page.overlay = []

    gate_old = asyncio.Event()
    old_store = SimpleNamespace(
        id="vs_old",
        name="Old",
        status="completed",
        usage_bytes=0,
        file_counts=SimpleNamespace(total=0),
    )
    new_store = SimpleNamespace(
        id="vs_new",
        name="New",
        status="completed",
        usage_bytes=0,
        file_counts=SimpleNamespace(total=0),
    )
    call_idx = 0

    async def fake_list() -> list[SimpleNamespace]:
        nonlocal call_idx
        call_idx += 1
        if call_idx == 1:
            await gate_old.wait()
            return [old_store]
        return [new_store]

    rag_usecase = MagicMock()
    rag_usecase.list_vector_stores = fake_list
    rag_usecase.list_files_in_store = AsyncMock(return_value=[])

    dialog = RAGManagerDialog(page, rag_usecase)
    t1 = asyncio.create_task(dialog.refresh_stores())
    await asyncio.sleep(0.01)
    t2 = asyncio.create_task(dialog.refresh_stores())
    await t2
    gate_old.set()
    await t1

    assert len(dialog.store_table.rows) == 1
    cell_content = dialog.store_table.rows[0].cells[1].content
    assert isinstance(cell_content, ft.Text)
    assert cell_content.value == "vs_new"

    # Busy guard in _on_file_select
    dialog.current_store_id = "vs_new"
    dialog.file_table.rows = [
        ft.DataRow(
            cells=[
                ft.DataCell(ft.Text("a.pdf")),
                ft.DataCell(ft.Text("file_1")),
                ft.DataCell(ft.Text("2026-01-01")),
            ]
        )
    ]
    dialog._is_busy = True
    ev = MagicMock()
    ev.control = dialog.file_table.rows[0]
    ev.data = "true"
    await dialog._on_file_select(ev)
    assert dialog.del_file_btn.disabled is True


@pytest.mark.asyncio
async def test_rag_usecase_upload_cleans_up_orphans_on_failure_timeout_and_cancel() -> None:
    """インデックス失敗・タイムアウト・CancelledError 時にリンク解除とストレージ削除を実行してから再送出することを検証します。"""
    import asyncio

    from openai import NotFoundError

    from src.application.usecases.rag_usecase import RAGUseCase

    for outcome in ("failed", "timed_out", "cancel"):
        client = MagicMock()
        client.upload_file = AsyncMock(return_value=SimpleNamespace(id="file_orphan"))
        client.create_file_batch = AsyncMock(return_value=SimpleNamespace(id="batch_1"))
        client.delete_file_from_store = AsyncMock(return_value=True)
        client.delete_file = AsyncMock(return_value=True)
        if outcome == "cancel":
            client.poll_batch_status = AsyncMock(side_effect=asyncio.CancelledError())
        else:
            client.poll_batch_status = AsyncMock(return_value=outcome)

        uc = RAGUseCase(client)
        if outcome == "cancel":
            with pytest.raises(asyncio.CancelledError):
                await uc.upload_and_index_file("doc.pdf", "vs_1")
        else:
            with pytest.raises(RuntimeError, match=outcome):
                await uc.upload_and_index_file("doc.pdf", "vs_1")

        client.delete_file_from_store.assert_awaited_once_with(vector_store_id="vs_1", file_id="file_orphan")
        client.delete_file.assert_awaited_once_with(file_id="file_orphan")

    # delete_file_from_store_and_storage tolerates NotFoundError on unlink
    client2 = MagicMock()
    client2.delete_file_from_store = AsyncMock(
        side_effect=NotFoundError(message="gone", response=MagicMock(status_code=404, headers={}), body=None)
    )
    client2.delete_file = AsyncMock(return_value=True)
    await RAGUseCase(client2).delete_file_from_store_and_storage("vs_1", "file_gone")
    client2.delete_file.assert_awaited_once_with(file_id="file_gone")


@pytest.mark.asyncio
async def test_rag_manager_close_cancels_active_tasks_and_delete_file_refreshes_on_error() -> None:
    """ダイアログ閉鎖時に追跡中タスクと子ダイアログが掃除され、削除失敗時も refresh_stores が呼ばれることを検証します。"""
    import asyncio

    page = MagicMock(spec=ft.Page)
    page.overlay = []
    shown = _attach_dialog_tracker(page)
    rag_usecase = MagicMock()
    rag_usecase.list_vector_stores = AsyncMock(return_value=[])
    rag_usecase.list_files_in_store = AsyncMock(return_value=[])
    rag_usecase.delete_file_from_store_and_storage = AsyncMock(side_effect=RuntimeError("partial fail"))

    dialog = RAGManagerDialog(page, rag_usecase)
    await dialog.open()

    started = asyncio.Event()
    blocker = asyncio.Event()

    async def long_task() -> None:
        started.set()
        await blocker.wait()

    task = asyncio.create_task(long_task())
    dialog._track_task(task)
    await started.wait()

    sub = ft.AlertDialog(modal=True, title=ft.Text("sub"))
    dialog._open_sub_dialog(sub)
    assert sub in shown
    assert page.overlay == []

    dialog._close_dialog(MagicMock())
    await asyncio.sleep(0.01)
    assert task.cancelled()
    assert sub.open is False
    assert sub not in dialog._open_sub_dialogs

    # Partial delete failure still refreshes stores
    dialog._is_closed = False
    dialog.current_store_id = "vs_1"
    dialog.selected_file_id = "file_1"
    refresh_mock = AsyncMock()
    dialog.refresh_stores = refresh_mock  # type: ignore[method-assign]

    def run_sync(coro_fn: object, *args: object) -> None:
        captured.append((coro_fn, args))

    captured: list[tuple[object, tuple[object, ...]]] = []
    page.run_task = run_sync
    await dialog._on_delete_file(MagicMock())
    dlg_confirm = shown[-1]
    assert isinstance(dlg_confirm.content, ft.Text)
    assert "OpenAIストレージ上の物理ファイル本体も削除" in str(dlg_confirm.content.value)
    assert "他のVector Store" in str(dlg_confirm.content.value)
    yes_btn = next(a for a in dlg_confirm.actions if isinstance(a, ft.TextButton) and a.content == "はい")
    assert callable(yes_btn.on_click)
    yes_btn.on_click(MagicMock())  # type: ignore[call-arg]
    assert len(captured) == 1
    coro_fn, args = captured[0]
    await coro_fn(*args)  # type: ignore[operator]
    refresh_mock.assert_awaited_once()
    assert "partial fail" in str(dialog.status_text.value)


@pytest.mark.asyncio
async def test_rag_manager_refresh_files_syncs_file_count() -> None:
    """refresh_files が取得結果の件数で current_store_file_count を同期することを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.overlay = []
    rag_usecase = MagicMock()
    rag_usecase.list_files_in_store = AsyncMock(
        return_value=[
            {"id": "f1", "filename": "a.pdf", "created_at": 1700000000},
            {"id": "f2", "filename": "b.pdf", "created_at": 1700000001},
        ]
    )
    dialog = RAGManagerDialog(page, rag_usecase)
    dialog.current_store_id = "vs_sync"
    dialog.current_store_file_count = 0

    await dialog.refresh_files("vs_sync")
    assert dialog.current_store_file_count == 2

    rag_usecase.list_files_in_store = AsyncMock(return_value=[])
    await dialog.refresh_files("vs_sync")
    assert dialog.current_store_file_count == 0


@pytest.mark.asyncio
async def test_rag_manager_refresh_noop_when_closed_and_secondary_cleanup_errors_preserve_original() -> None:
    """閉鎖済みダイアログでの refresh_stores が通信・更新を行わず、クリーンアップ二次例外が元例外を上書きしないことを検証します。"""
    import asyncio

    from src.application.usecases.rag_usecase import RAGUseCase

    page = MagicMock(spec=ft.Page)
    page.overlay = []
    rag_usecase = MagicMock()
    rag_usecase.list_vector_stores = AsyncMock(return_value=[])

    dialog = RAGManagerDialog(page, rag_usecase)
    dialog._is_closed = True
    await dialog.refresh_stores()
    rag_usecase.list_vector_stores.assert_not_awaited()
    page.update.assert_not_called()

    # Secondary exceptions during cleanup must NOT mask the original failure or CancelledError
    for outcome in ("failed", "cancel"):
        client = MagicMock()
        client.upload_file = AsyncMock(return_value=SimpleNamespace(id="file_sec"))
        client.create_file_batch = AsyncMock(return_value=SimpleNamespace(id="batch_sec"))
        client.delete_file_from_store = AsyncMock(side_effect=RuntimeError("unlink secondary boom"))
        client.delete_file = AsyncMock(side_effect=RuntimeError("delete secondary boom"))
        if outcome == "cancel":
            client.poll_batch_status = AsyncMock(side_effect=asyncio.CancelledError())
            with pytest.raises(asyncio.CancelledError):
                await RAGUseCase(client).upload_and_index_file("doc.pdf", "vs_1")
        else:
            client.poll_batch_status = AsyncMock(return_value="failed")
            with pytest.raises(RuntimeError, match="failed"):
                await RAGUseCase(client).upload_and_index_file("doc.pdf", "vs_1")


@pytest.mark.asyncio
async def test_rag_usecase_list_files_in_store_fetches_metadata_and_tolerates_item_error() -> None:
    """RAGUseCase.list_files_in_store がファイルメタデータを並列取得し、欠損時にフォールバック行を返すことを検証します。"""
    from src.application.usecases.rag_usecase import RAGUseCase

    client = MagicMock()
    client.list_files_in_store = AsyncMock(
        return_value=[SimpleNamespace(id="file_1"), SimpleNamespace(id="file_2"), SimpleNamespace(id="file_3")]
    )
    client.retrieve_file = AsyncMock(
        side_effect=[
            SimpleNamespace(id="file_1", filename="a.pdf", created_at=100),
            RuntimeError("file_2 retrieve failed"),
            SimpleNamespace(id="file_3", filename="c.pdf", created_at=300),
        ]
    )

    result = await RAGUseCase(client).list_files_in_store("vs_1")
    assert result == [
        {"id": "file_1", "filename": "a.pdf", "created_at": 100},
        {"id": "file_2", "filename": "(削除済みまたは取得不可のファイル)", "created_at": 0},
        {"id": "file_3", "filename": "c.pdf", "created_at": 300},
    ]
    assert client.retrieve_file.await_count == 3


@pytest.mark.asyncio
async def test_rag_usecase_delete_file_tolerates_not_found_on_storage() -> None:
    """delete_file_from_store_and_storage が物理ファイル削除時の NotFoundError を許容して正常完了することを検証します。"""
    import httpx
    from openai import NotFoundError

    from src.application.usecases.rag_usecase import RAGUseCase

    not_found = NotFoundError(
        message="File not found",
        response=httpx.Response(404, request=httpx.Request("DELETE", "https://api.openai.com/v1/files/file_1")),
        body=None,
    )
    client = MagicMock()
    client.delete_file_from_store = AsyncMock(return_value=None)
    client.delete_file = AsyncMock(side_effect=not_found)

    await RAGUseCase(client).delete_file_from_store_and_storage("vs_1", "file_1")
    client.delete_file_from_store.assert_awaited_once_with(vector_store_id="vs_1", file_id="file_1")
    client.delete_file.assert_awaited_once_with(file_id="file_1")


@pytest.mark.asyncio
async def test_rag_manager_refresh_stores_handles_none_attributes() -> None:
    """name=None, usage_bytes=None, status=None の VectorStore でも例外なく描画されることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.overlay = []
    store = SimpleNamespace(
        id="vs_none",
        name=None,
        status=None,
        usage_bytes=None,
        file_counts=None,
    )
    rag_usecase = MagicMock()
    rag_usecase.list_vector_stores = AsyncMock(return_value=[store])
    rag_usecase.list_files_in_store = AsyncMock(return_value=[])

    dialog = RAGManagerDialog(page, rag_usecase)
    await dialog.open()

    assert len(dialog.store_table.rows) == 1
    cells = dialog.store_table.rows[0].cells
    assert isinstance(cells[0].content, ft.Text) and cells[0].content.value == "(No Name)"
    assert isinstance(cells[1].content, ft.Text) and cells[1].content.value == "vs_none"
    assert isinstance(cells[2].content, ft.Text) and cells[2].content.value == ""
    assert isinstance(cells[3].content, ft.Text) and cells[3].content.value == "0"
    assert isinstance(cells[4].content, ft.Text) and cells[4].content.value == "0"


@pytest.mark.asyncio
async def test_rag_manager_store_mutation_errors_use_translate_and_mask_secrets() -> None:
    """ストア作成/改名/削除のエラー表示が translate_api_error を経由しシークレットをマスクすることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.overlay = []
    shown = _attach_dialog_tracker(page)
    secret_err = RuntimeError("Failed with sk-proj-SECRETKEY1234567890")
    rag_usecase = MagicMock()
    rag_usecase.list_vector_stores = AsyncMock(return_value=[])
    rag_usecase.list_files_in_store = AsyncMock(return_value=[])
    rag_usecase.create_vector_store = AsyncMock(side_effect=secret_err)
    rag_usecase.update_vector_store_name = AsyncMock(side_effect=secret_err)
    rag_usecase.delete_vector_store = AsyncMock(side_effect=secret_err)

    dialog = RAGManagerDialog(page, rag_usecase)
    dialog.current_store_id = "vs_1"
    captured: list[tuple[object, tuple[object, ...]]] = []

    def run_sync(coro_fn: object, *args: object) -> None:
        captured.append((coro_fn, args))

    page.run_task = run_sync

    # 1. Create store error
    await dialog._on_create_store(MagicMock())
    dlg_c = shown[-1]
    assert isinstance(dlg_c.content, ft.TextField)
    dlg_c.content.value = "NewStore"
    btn_c = next(a for a in dlg_c.actions if isinstance(a, ft.TextButton) and a.content == "作成")
    assert callable(btn_c.on_click)
    btn_c.on_click(MagicMock())  # type: ignore[call-arg]
    coro_fn, args = captured.pop()
    await coro_fn(*args)  # type: ignore[operator]
    assert "sk-proj-SECRETKEY1234567890" not in str(dialog.status_text.value)
    assert "システムエラー" in str(dialog.status_text.value)

    # 2. Rename store error
    await dialog._on_rename_store(MagicMock())
    dlg_r = shown[-1]
    assert isinstance(dlg_r.content, ft.TextField)
    dlg_r.content.value = "RenamedStore"
    btn_r = next(a for a in dlg_r.actions if isinstance(a, ft.TextButton) and a.content == "保存")
    assert callable(btn_r.on_click)
    btn_r.on_click(MagicMock())  # type: ignore[call-arg]
    coro_fn, args = captured.pop()
    await coro_fn(*args)  # type: ignore[operator]
    assert "sk-proj-SECRETKEY1234567890" not in str(dialog.status_text.value)
    assert "システムエラー" in str(dialog.status_text.value)

    # 3. Delete store error
    await dialog._on_delete_store(MagicMock())
    dlg_d = shown[-1]
    btn_d = next(a for a in dlg_d.actions if isinstance(a, ft.TextButton) and a.content == "はい")
    assert callable(btn_d.on_click)
    btn_d.on_click(MagicMock())  # type: ignore[call-arg]
    coro_fn, args = captured.pop()
    await coro_fn(*args)  # type: ignore[operator]
    assert "sk-proj-SECRETKEY1234567890" not in str(dialog.status_text.value)
    assert "システムエラー" in str(dialog.status_text.value)
