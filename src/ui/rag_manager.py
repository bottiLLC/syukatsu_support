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

"""RAG ナレッジベース管理ダイアログ UI モジュール。"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import flet as ft
import structlog
from openai.types.vector_store import VectorStore

from src.application.usecases.rag_usecase import RAGUseCase
from src.core.errors import mask_secrets, translate_api_error

log = structlog.get_logger()


class RAGManagerDialog:
    """Vector Store およびファイル管理モーダルを統括するクラス。"""

    def __init__(
        self,
        page: ft.Page,
        rag_usecase: RAGUseCase,
        on_close_refresh: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        """RAGManagerDialog を初期化し、UI要素を構築します。"""
        self.page = page
        self.rag_usecase = rag_usecase
        self.on_close_refresh = on_close_refresh

        self.current_store_id: str | None = None
        self.current_store_file_count: int = 0
        self.selected_file_id: str | None = None
        self._is_busy: bool = False
        self._is_picking_file: bool = False
        self._is_closed: bool = False
        self._stores_load_seq: int = 0
        self._files_load_seq: int = 0
        self._closed_notified: bool = False
        self._active_tasks: set[asyncio.Task[Any]] = set()
        self._open_sub_dialogs: set[ft.AlertDialog] = set()

        self.status_text = ft.Text("Ready", size=12)
        self.store_table = ft.DataTable(
            columns=[
                ft.DataColumn(label=ft.Text("Name")),
                ft.DataColumn(label=ft.Text("ID")),
                ft.DataColumn(label=ft.Text("Status")),
                ft.DataColumn(label=ft.Text("Files")),
                ft.DataColumn(label=ft.Text("Bytes")),
            ],
            rows=[],
            show_checkbox_column=True,
        )
        self.file_table = ft.DataTable(
            columns=[
                ft.DataColumn(label=ft.Text("Filename")),
                ft.DataColumn(label=ft.Text("ID")),
                ft.DataColumn(label=ft.Text("Created")),
            ],
            rows=[],
            show_checkbox_column=True,
        )

        self.rename_store_btn = ft.Button("✏️ 名前変更", disabled=True, on_click=self._on_rename_store)
        self.del_store_btn = ft.Button("🗑️ 削除", disabled=True, on_click=self._on_delete_store)
        self.upload_file_btn = ft.Button("📂 アップロード", disabled=True, on_click=self._on_upload_file)
        self.del_file_btn = ft.Button("🗑️ ファイル削除", disabled=True, on_click=self._on_delete_file)
        self.create_store_btn = ft.Button("➕ 新規作成", expand=True, on_click=self._on_create_store)
        self.dialog = self._build_dialog()

    def _build_dialog(self) -> ft.AlertDialog:
        """RAG管理モーダルのレイアウトを構築します。"""
        left_panel = ft.Column(
            [
                ft.Row(
                    [
                        ft.Text("Vector Stores", size=16, weight=ft.FontWeight.BOLD),
                        ft.IconButton(icon=ft.Icons.REFRESH, on_click=self._on_refresh_click),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                ft.Container(
                    content=ft.Column(
                        [ft.Row([self.store_table], scroll=ft.ScrollMode.ALWAYS)],
                        scroll=ft.ScrollMode.ALWAYS,
                    ),
                    expand=True,
                    border=ft.Border.all(1, ft.Colors.GREY_300),
                ),
                ft.Row([self.create_store_btn, self.rename_store_btn, self.del_store_btn]),
            ],
            expand=True,
        )

        right_panel = ft.Column(
            [
                ft.Text("Files in Selected Store", size=16, weight=ft.FontWeight.BOLD),
                ft.Container(
                    content=ft.Column(
                        [ft.Row([self.file_table], scroll=ft.ScrollMode.ALWAYS)],
                        scroll=ft.ScrollMode.ALWAYS,
                    ),
                    expand=True,
                    border=ft.Border.all(1, ft.Colors.GREY_300),
                ),
                ft.Row([self.upload_file_btn, self.del_file_btn]),
            ],
            expand=True,
        )

        content = ft.Container(
            width=1000,
            height=600,
            content=ft.Column(
                [
                    ft.Row([left_panel, ft.VerticalDivider(), right_panel], expand=True),
                    ft.Divider(),
                    self.status_text,
                ]
            ),
        )

        return ft.AlertDialog(
            modal=True,
            title=ft.Row(
                [
                    ft.Text("ナレッジベース管理 (RAG Management)"),
                    ft.IconButton(icon=ft.Icons.CLOSE, on_click=self._close_dialog),
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            ),
            content=content,
            on_dismiss=self._on_dialog_dismiss,
        )

    def _set_status(self, msg: str) -> None:
        """ステータスメッセージを更新して画面再描画します。"""
        if self._is_closed:
            return
        self.status_text.value = msg
        self.page.update()

    def _update_store_buttons(self) -> None:
        """選択状態およびビジー状態に応じて操作ボタンの活性/非活性を切り替えます。"""
        has_sel = self.current_store_id is not None
        busy = self._is_busy or self._is_picking_file
        self.create_store_btn.disabled = busy
        self.rename_store_btn.disabled = busy or not has_sel
        self.del_store_btn.disabled = busy or not has_sel
        self.upload_file_btn.disabled = busy or not has_sel
        self.del_file_btn.disabled = busy or not has_sel or self.selected_file_id is None

    def _track_task(self, maybe_task: Any) -> None:
        """バックグラウンド非同期タスクを追跡し、ダイアログ閉鎖時にキャンセルできるようにします。"""
        if isinstance(maybe_task, asyncio.Task):
            self._active_tasks.add(maybe_task)
            maybe_task.add_done_callback(self._active_tasks.discard)

    def _cancel_active_tasks(self) -> None:
        """追跡中の非同期タスクをキャンセルし、開いている子ダイアログを overlay から除去します。"""
        for task in list(self._active_tasks):
            if not task.done():
                task.cancel()
        self._active_tasks.clear()
        for modal in list(self._open_sub_dialogs):
            modal.open = False
            if modal in self.page.overlay:
                self.page.overlay.remove(modal)
        self._open_sub_dialogs.clear()

    def _on_sub_dialog_dismiss(self, modal: ft.AlertDialog) -> None:
        """子ダイアログが ESC 等で閉じられた際に overlay から除去します。"""
        self._open_sub_dialogs.discard(modal)
        if modal in self.page.overlay:
            self.page.overlay.remove(modal)
            self.page.update()

    def _open_sub_dialog(self, modal: ft.AlertDialog) -> None:
        """子ダイアログに on_dismiss を設定して表示します。"""
        modal.on_dismiss = lambda _ev, m=modal: self._on_sub_dialog_dismiss(m)
        self._open_sub_dialogs.add(modal)
        self.page.overlay.append(modal)
        modal.open = True
        self.page.update()

    def _close_sub_dialog(self, modal: ft.AlertDialog) -> None:
        """子ダイアログを閉じて overlay から除去します。"""
        self._open_sub_dialogs.discard(modal)
        modal.open = False
        if modal in self.page.overlay:
            self.page.overlay.remove(modal)
        self.page.update()

    def _notify_closed_once(self) -> None:
        """親画面のリフレッシュ通知を一度だけ発行します。"""
        if not self._closed_notified:
            self._closed_notified = True
            if self.on_close_refresh:
                self.page.run_task(self.on_close_refresh)

    def _on_dialog_dismiss(self, _e: ft.Event[ft.DialogControl]) -> None:
        """モーダルが閉じられた際のクリーンアップと親画面更新。"""
        self._is_closed = True
        self._cancel_active_tasks()
        if self.dialog in self.page.overlay:
            self.page.overlay.remove(self.dialog)
        self._notify_closed_once()

    def _close_dialog(self, _e: ft.Event[ft.IconButton]) -> None:
        """RAG管理モーダルを閉じ、必要なら親画面を更新します。"""
        self._is_closed = True
        self._cancel_active_tasks()
        self.dialog.open = False
        if self.dialog in self.page.overlay:
            self.page.overlay.remove(self.dialog)
        self.page.update()
        self._notify_closed_once()

    async def open(self) -> None:
        """モーダルを表示して初期ストア一覧をロードします。"""
        self._is_closed = False
        self._closed_notified = False
        self.page.overlay.append(self.dialog)
        self.dialog.open = True
        self.page.update()
        await self.refresh_stores()

    async def _on_refresh_click(self, _e: ft.Event[ft.IconButton]) -> None:
        """更新ボタン押下時にストア一覧を再取得します。"""
        await self.refresh_stores()

    async def _on_store_select(self, e: ft.Event[ft.DataRow]) -> None:
        """Vector Store テーブルの行選択イベントを処理します。"""
        selected_row = e.control
        is_selected = str(e.data).lower() == "true"

        for row in self.store_table.rows:
            row.selected = row == selected_row and is_selected

        if is_selected and isinstance(selected_row.cells[1].content, ft.Text):
            self.current_store_id = selected_row.cells[1].content.value
            count_val = (
                selected_row.cells[3].content.value if isinstance(selected_row.cells[3].content, ft.Text) else "0"
            )
            self.current_store_file_count = int(count_val or 0)
        else:
            self.current_store_id = None
            self.current_store_file_count = 0

        self.selected_file_id = None
        self._update_store_buttons()
        if self.current_store_id:
            await self.refresh_files(self.current_store_id)
        else:
            self._files_load_seq += 1
            self.file_table.rows.clear()
        self.page.update()

    async def _on_file_select(self, e: ft.Event[ft.DataRow]) -> None:
        """ファイル一覧テーブルの選択イベントを処理します。"""
        selected_row = e.control
        is_selected = str(e.data).lower() == "true"

        for row in self.file_table.rows:
            row.selected = row == selected_row and is_selected

        if is_selected and isinstance(selected_row.cells[1].content, ft.Text):
            self.selected_file_id = selected_row.cells[1].content.value
        else:
            self.selected_file_id = None

        self._update_store_buttons()
        self.page.update()

    async def refresh_stores(self) -> None:
        """最新の Vector Store 一覧を取得してテーブルを再描画します。"""
        if self._is_closed:
            return
        self._stores_load_seq += 1
        seq = self._stores_load_seq
        self._set_status("Loading Vector Stores...")
        try:
            stores: list[VectorStore] = await self.rag_usecase.list_vector_stores()
            if self._is_closed or seq != self._stores_load_seq:
                return
            rows: list[ft.DataRow] = []
            found_current = False
            for store in stores:
                name = getattr(store, "name", None) or "(No Name)"
                usage_bytes = int(getattr(store, "usage_bytes", 0) or 0)
                usage = f"{usage_bytes:,}"
                status = getattr(store, "status", None) or ""
                files_count = int(getattr(getattr(store, "file_counts", None), "total", 0) or 0)
                is_sel = str(store.id) == self.current_store_id
                if is_sel:
                    found_current = True
                    self.current_store_file_count = files_count

                rows.append(
                    ft.DataRow(
                        cells=[
                            ft.DataCell(ft.Text(name)),
                            ft.DataCell(ft.Text(store.id)),
                            ft.DataCell(ft.Text(status)),
                            ft.DataCell(ft.Text(str(files_count))),
                            ft.DataCell(ft.Text(usage)),
                        ],
                        selected=is_sel,
                        on_select_change=self._on_store_select,
                    )
                )
            self.store_table.rows = rows
            if not found_current:
                self.current_store_id = None
                self.current_store_file_count = 0
                self.file_table.rows.clear()
                self._set_status(f"Loaded {len(stores)} Vector Stores.")
            else:
                self._set_status(f"Loaded {len(stores)} Vector Stores.")
                if self.current_store_id:
                    await self.refresh_files(self.current_store_id)
            if self._is_closed or seq != self._stores_load_seq:
                return
            self._update_store_buttons()
        except Exception as err:
            if not self._is_closed and seq == self._stores_load_seq:
                self._set_status(f"Error: {translate_api_error(err)}")
            return
        self.page.update()

    async def refresh_files(self, store_id: str) -> None:
        """選択された Vector Store 内のファイル一覧を取得してテーブルを再描画します。"""
        if self._is_closed:
            return
        self._files_load_seq += 1
        seq = self._files_load_seq
        self._set_status(f"Loading files for {store_id}...")
        try:
            files: list[dict[str, Any]] = await self.rag_usecase.list_files_in_store(store_id)
            if self._is_closed or seq != self._files_load_seq or store_id != self.current_store_id:
                return
            self.current_store_file_count = len(files)
            if not files:
                self._set_status("No files found.")
                self.file_table.rows.clear()
            else:
                files.sort(key=lambda x: int(x.get("created_at", 0)), reverse=True)
                rows: list[ft.DataRow] = []
                for file_item in files:
                    created_timestamp = int(file_item.get("created_at", 0))
                    dt_str = datetime.fromtimestamp(created_timestamp, tz=UTC).astimezone().strftime("%Y-%m-%d %H:%M")
                    rows.append(
                        ft.DataRow(
                            cells=[
                                ft.DataCell(ft.Text(str(file_item.get("filename", "")))),
                                ft.DataCell(ft.Text(str(file_item.get("id", "")))),
                                ft.DataCell(ft.Text(dt_str)),
                            ],
                            on_select_change=self._on_file_select,
                        )
                    )
                self.file_table.rows = rows
                self._set_status(f"Loaded {len(files)} files.")
        except Exception as err:
            if self._is_closed or seq != self._files_load_seq or store_id != self.current_store_id:
                return
            self._set_status(f"Error loading files: {translate_api_error(err)}")

        self.selected_file_id = None
        self._update_store_buttons()
        self.page.update()

    async def _on_delete_store(self, _e: ft.Event[ft.Button]) -> None:
        """選択された Vector Store の削除確認モーダルを表示します。"""
        if self._is_busy or not self.current_store_id:
            return
        if self.current_store_file_count > 0:
            self._set_status("ファイルが登録されているVector Storeは削除できません。")
            return
        target_store_id = self.current_store_id

        async def do_delete(modal: ft.AlertDialog) -> None:
            self._close_sub_dialog(modal)
            if self._is_busy:
                return
            self._is_busy = True
            self._update_store_buttons()
            self._set_status("Deleting Vector Store...")
            try:
                await self.rag_usecase.delete_vector_store(target_store_id)
                if not self._is_closed:
                    await self.refresh_stores()
                    self._set_status("Deleted Vector Store.")
            except Exception as err:
                log.warning("Vector Store deletion failed", store_id=target_store_id, error=mask_secrets(str(err)))
                if not self._is_closed:
                    self._set_status(f"Error: {translate_api_error(err)}")
            finally:
                self._is_busy = False
                if not self._is_closed:
                    self._update_store_buttons()
                    self.page.update()

        submitted = False

        def confirm_del(_ev: ft.Event[ft.TextButton]) -> None:
            nonlocal submitted
            if submitted:
                return
            submitted = True
            self._track_task(self.page.run_task(do_delete, dlg_modal))

        def cancel_del(_ev: ft.Event[ft.TextButton]) -> None:
            self._close_sub_dialog(dlg_modal)

        dlg_modal = ft.AlertDialog(
            modal=True,
            title=ft.Text("確認"),
            content=ft.Text("本当にこのVector Storeを削除しますか？"),
            actions=[
                ft.TextButton("はい", on_click=confirm_del),
                ft.TextButton("いいえ", on_click=cancel_del),
            ],
        )
        self._open_sub_dialog(dlg_modal)

    async def _on_rename_store(self, _e: ft.Event[ft.Button]) -> None:
        """Vector Store 名称変更モーダルを表示します。"""
        if self._is_busy or not self.current_store_id:
            return
        target_store_id = self.current_store_id
        name_field = ft.TextField(label="新しい名前", autofocus=True)

        async def do_rename(modal: ft.AlertDialog, new_name: str) -> None:
            self._close_sub_dialog(modal)
            if self._is_busy or not new_name.strip():
                return
            self._is_busy = True
            self._update_store_buttons()
            self._set_status("Renaming Vector Store...")
            try:
                await self.rag_usecase.update_vector_store_name(target_store_id, new_name.strip())
                if not self._is_closed:
                    await self.refresh_stores()
                    self._set_status("Renamed Vector Store.")
            except Exception as err:
                log.warning("Vector Store rename failed", store_id=target_store_id, error=mask_secrets(str(err)))
                if not self._is_closed:
                    self._set_status(f"Error: {translate_api_error(err)}")
            finally:
                self._is_busy = False
                if not self._is_closed:
                    self._update_store_buttons()
                    self.page.update()

        submitted = False

        def save_name(_ev: ft.Event[ft.TextButton]) -> None:
            nonlocal submitted
            if submitted:
                return
            submitted = True
            self._track_task(self.page.run_task(do_rename, dlg_modal, name_field.value or ""))

        def cancel_dlg(_ev: ft.Event[ft.TextButton]) -> None:
            self._close_sub_dialog(dlg_modal)

        dlg_modal = ft.AlertDialog(
            modal=True,
            title=ft.Text("名前変更"),
            content=name_field,
            actions=[
                ft.TextButton("保存", on_click=save_name),
                ft.TextButton("キャンセル", on_click=cancel_dlg),
            ],
        )
        self._open_sub_dialog(dlg_modal)

    async def _on_create_store(self, _e: ft.Event[ft.Button]) -> None:
        """新規 Vector Store 作成モーダルを表示します。"""
        if self._is_busy:
            return
        name_field = ft.TextField(label="Vector Store名", autofocus=True)

        async def do_create(modal: ft.AlertDialog, new_name: str) -> None:
            self._close_sub_dialog(modal)
            if self._is_busy or not new_name.strip():
                return
            self._is_busy = True
            self._update_store_buttons()
            self._set_status("Creating Vector Store...")
            try:
                await self.rag_usecase.create_vector_store(new_name.strip())
                if not self._is_closed:
                    await self.refresh_stores()
                    self._set_status("Created Vector Store.")
            except Exception as err:
                log.warning("Vector Store creation failed", error=mask_secrets(str(err)))
                if not self._is_closed:
                    self._set_status(f"Error: {translate_api_error(err)}")
            finally:
                self._is_busy = False
                if not self._is_closed:
                    self._update_store_buttons()
                    self.page.update()

        submitted = False

        def save_name(_ev: ft.Event[ft.TextButton]) -> None:
            nonlocal submitted
            if submitted:
                return
            submitted = True
            self._track_task(self.page.run_task(do_create, dlg_modal, name_field.value or ""))

        def cancel_dlg(_ev: ft.Event[ft.TextButton]) -> None:
            self._close_sub_dialog(dlg_modal)

        dlg_modal = ft.AlertDialog(
            modal=True,
            title=ft.Text("新規作成"),
            content=name_field,
            actions=[
                ft.TextButton("作成", on_click=save_name),
                ft.TextButton("キャンセル", on_click=cancel_dlg),
            ],
        )
        self._open_sub_dialog(dlg_modal)

    async def _on_upload_file(self, _e: ft.Event[ft.Button]) -> None:
        """ファイル選択ダイアログを開き、Vector Store へのアップロードを実行します。"""
        if self._is_busy or self._is_picking_file or not self.current_store_id:
            return
        target_store_id = self.current_store_id

        async def do_upload(file_path: str) -> None:
            if self._is_busy or self._is_closed:
                return
            self._is_busy = True
            self._update_store_buttons()
            self._set_status("Uploading file...")
            try:
                await self.rag_usecase.upload_and_index_file(file_path, target_store_id)
                if not self._is_closed:
                    await self.refresh_stores()
                    self._set_status("File uploaded.")
            except Exception as err:
                if not self._is_closed:
                    self._set_status(f"Error: {translate_api_error(err)}")
            finally:
                self._is_busy = False
                if not self._is_closed:
                    self._update_store_buttons()
                    self.page.update()

        self._is_picking_file = True
        self._update_store_buttons()
        self.page.update()
        files: list[Any] | None = None
        try:
            file_picker = ft.FilePicker()
            files = await file_picker.pick_files(allow_multiple=False)
        finally:
            self._is_picking_file = False
            if not self._is_closed:
                self._update_store_buttons()
                self.page.update()

        if not self._is_closed and files and files[0].path:
            self._track_task(self.page.run_task(do_upload, files[0].path))

    async def _on_delete_file(self, _e: ft.Event[ft.Button]) -> None:
        """選択ファイル削除確認モーダルを表示します。"""
        if self._is_busy or not self.current_store_id or not self.selected_file_id:
            return
        target_store_id = self.current_store_id
        target_file_id = self.selected_file_id

        async def do_delete(modal: ft.AlertDialog) -> None:
            self._close_sub_dialog(modal)
            if self._is_busy or self._is_closed:
                return
            self._is_busy = True
            self._update_store_buttons()
            self._set_status("Deleting file...")
            delete_err: Exception | None = None
            try:
                await self.rag_usecase.delete_file_from_store_and_storage(target_store_id, target_file_id)
            except Exception as err:
                delete_err = err
            finally:
                if not self._is_closed:
                    with contextlib.suppress(Exception):
                        await self.refresh_stores()
                    if delete_err is not None:
                        self._set_status(f"Error: {translate_api_error(delete_err)}")
                    else:
                        self._set_status("Deleted file.")
                self._is_busy = False
                if not self._is_closed:
                    self._update_store_buttons()
                    self.page.update()

        submitted = False

        def confirm_del(_ev: ft.Event[ft.TextButton]) -> None:
            nonlocal submitted
            if submitted:
                return
            submitted = True
            self._track_task(self.page.run_task(do_delete, dlg_modal))

        def cancel_del(_ev: ft.Event[ft.TextButton]) -> None:
            self._close_sub_dialog(dlg_modal)

        dlg_modal = ft.AlertDialog(
            modal=True,
            title=ft.Text("確認"),
            content=ft.Text(
                "このファイルを削除しますか？\n"
                "Vector Storeからの登録解除だけでなく、OpenAIストレージ上の物理ファイル本体も削除されます"
                "（他のVector Storeで同一ファイルを参照している場合も利用不可になります）。"
            ),
            actions=[
                ft.TextButton("はい", on_click=confirm_del),
                ft.TextButton("いいえ", on_click=cancel_del),
            ],
        )
        self._open_sub_dialog(dlg_modal)


async def show_rag_manager(
    page: ft.Page,
    rag_usecase: RAGUseCase,
    on_close_refresh: Callable[[], Awaitable[None]] | None = None,
) -> None:
    """RAG管理ダイアログを表示し、Vector Storeおよびファイルの操作を提供します。"""
    manager = RAGManagerDialog(page, rag_usecase, on_close_refresh=on_close_refresh)
    await manager.open()
