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

"""SYUKATSU Support メインビューおよびイベント配線モジュール。"""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

import flet as ft

from src import APP_VERSION
from src.core.errors import translate_api_error
from src.core.prompts import MODE_FINANCIAL
from src.core.utils import (
    clean_citation_markers,
    extract_markdown_content,
    extract_vector_store_id,
    get_resource_path,
)
from src.models import (
    HIGH_COST_MODELS,
    AnalysisMethod,
    AppConfigDefaults,
    ReasoningEffort,
    ViewMode,
    supports_reasoning_none,
)
from src.state import AppState
from src.styles import UI_COLORS
from src.ui.dialogs import (
    open_about_dialog,
    open_api_key_dialog,
    open_clear_context_dialog,
    open_high_cost_model_dialog,
    open_info_or_error_dialog,
    open_save_format_dialog,
)
from src.ui.panels import (
    build_advanced_panel,
    build_appbar,
    build_right_panel,
    build_simple_panel,
    create_ai_markdown_style,
)
from src.ui.report_saver import build_report_filename, save_error_log_file, save_report_file


class SyukatsuSupportApp:
    """SYUKATSU Support のメインビューおよびイベント配線を統括するクラス。"""

    def __init__(self, page: ft.Page, state: AppState) -> None:
        """SyukatsuSupportApp を初期化し、UIを構築します。"""
        self.page = page
        self.state = state
        self.page.title = f"SYUKATSU Support - 合同会社ぼっち (v{APP_VERSION})"
        self.page.padding = ft.Padding(12, 8, 12, 8)
        self.page.theme_mode = ft.ThemeMode.LIGHT
        self.page.window.width = 1160
        self.page.window.height = 700
        self.page.window.min_width = 960
        self.page.window.min_height = 640
        icon_path = get_resource_path("assets/app.ico")
        if icon_path.exists():
            self.page.window.icon = str(icon_path)

        self.state.on_state_change = self._sync_from_state
        self.state.on_text_delta = self._append_log
        self.state.on_clear_text = self._clear_log
        self.state.on_error = self._show_error
        self.state.on_info = self._show_info
        self.state.on_vs_updated = self._update_vs_combo

        self.chat_list = ft.ListView(expand=True, spacing=10, auto_scroll=True)
        self.current_ai_message: ft.Markdown | None = None
        self.last_ai_message: ft.Markdown | None = None
        self.current_ai_text: str = ""
        self._rag_dialog_open: bool = False
        self._is_picking_pdf: bool = False
        self._pending_submit: bool = False
        self._pending_reload: bool = False
        self._last_synced_api_key: str = self.state.config.api_key or ""

        self.page.on_disconnect = self._on_disconnect
        if getattr(self.page, "window", None) is not None:
            self.page.window.on_event = self._on_window_event

        self._build_ui()
        self.page.run_task(self._sync_from_state)
        if self.state.config.api_key:
            self.page.run_task(self.state.refresh_vector_stores)

    def _on_window_event(self, e: Any) -> None:
        """ウィンドウクローズ時に進行中の生成とバックグラウンドタスクを中断します。"""
        event_type = getattr(e, "type", None)
        event_data = str(getattr(e, "data", "")).lower()
        if event_type == ft.WindowEventType.CLOSE or event_data == "close":
            self.page.run_task(self.state.shutdown)

    def _on_disconnect(self, _e: Any) -> None:
        """UIセッション切断時に進行中の生成とバックグラウンドタスクを中断します。"""
        self.page.run_task(self.state.shutdown)

    def _build_ui(self) -> None:
        """メイン画面の各コンポーネントをレイアウトに配置します。"""
        appbar, self.mode_segment = build_appbar(
            self.state.config.view_mode,
            self._on_mode_change,
            on_open_about=self._on_open_about,
        )
        self.page.appbar = appbar

        simple = build_simple_panel(
            self.page,
            self.state,
            on_open_api_key_dialog=self._on_open_api_key_dialog,
            on_pick_pdf=self._on_pick_pdf,
            on_clear_pdf=self._on_clear_pdf,
            on_preset_click=self._on_preset_click,
            on_target_role_change=self._on_target_role_change,
        )
        self.simple_panel = simple.panel
        self.simple_api_icon = simple.api_icon
        self.simple_api_label = simple.api_label
        self.simple_api_btn = simple.api_btn
        self.simple_file_name = simple.file_name
        self.simple_file_meta = simple.file_meta
        self.simple_clear_pdf_btn = simple.clear_pdf_btn
        self.simple_pick_pdf_btn = simple.pick_pdf_btn
        self.simple_target_role_field = simple.target_role_field
        self.btn_preset_finance = simple.btn_preset_finance
        self.btn_preset_human_capital = simple.btn_preset_human_capital
        self.btn_preset_entry_sheet = simple.btn_preset_entry_sheet

        adv = build_advanced_panel(
            self.state,
            on_register_key=self._on_register_key,
            on_pick_pdf=self._on_pick_pdf,
            on_clear_pdf=self._on_clear_pdf,
            on_analysis_method_change=self._on_analysis_method_change,
            on_model_change=self._on_model_change,
            on_toggle_file_search=self._on_toggle_file_search,
            on_open_rag_manager=self._on_open_rag_manager,
            on_prompt_mode_select=self._on_prompt_mode_select,
            on_clear_context=self._on_clear_context,
            on_reasoning_change=self._on_dropdown_sync,
            on_vs_change=self._on_dropdown_sync,
        )
        self.advanced_panel = adv.panel
        self.api_key_field = adv.api_key_field
        self.api_key_btn = adv.api_key_btn
        self.api_key_disclaimer = adv.api_key_disclaimer
        self.adv_file_name = adv.file_name
        self.adv_pick_pdf_btn = adv.pick_pdf_btn
        self.adv_clear_pdf_btn = adv.clear_pdf_btn
        self.method_radio = adv.method_radio
        self.model_combo = adv.model_combo
        self.reasoning_combo = adv.reasoning_combo
        self.vs_combo = adv.vs_combo
        self.use_file_search_cb = adv.use_file_search_cb
        self.rag_btn = adv.rag_btn
        self.mode_combo = adv.mode_combo
        self.sys_prompt_field = adv.sys_prompt_field
        self.clear_btn = adv.clear_btn

        self.left_panel_container = ft.Container(
            content=self.simple_panel if self.state.config.view_mode == ViewMode.SIMPLE else self.advanced_panel,
            width=430,
        )

        right = build_right_panel(
            self.state,
            self.chat_list,
            on_submit_text=self._on_submit_text,
            on_submit_button=self._on_submit_button,
            on_stop_generation=self._on_stop_generation,
            on_reload_response=self._on_reload_response,
            on_save_log=self._on_save_log,
        )
        self.right_column = right.column
        self.response_id_text = right.response_id_text
        self.pdf_badge_text = right.pdf_badge_text
        self.input_field = right.input_field
        self.send_btn = right.send_btn
        self.stop_btn = right.stop_btn
        self.reload_btn = right.reload_btn
        self.save_btn = right.save_btn
        self.advanced_input_row = right.advanced_input_row
        self.simple_actions_row = right.simple_actions_row
        self.simple_stop_btn = right.simple_stop_btn
        self.simple_reload_btn = right.simple_reload_btn
        self.simple_save_btn = right.simple_save_btn

        main_row = ft.Row(
            [self.left_panel_container, ft.VerticalDivider(width=1), self.right_column],
            expand=True,
            vertical_alignment=ft.CrossAxisAlignment.START,
        )

        self.status_text = ft.Text(self.state.status_message, size=12)
        self.cost_text = ft.Text(self.state.cost_info, size=12)
        bottom_bar = ft.Container(
            content=ft.Row([self.status_text, self.cost_text], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            padding=ft.Padding(10, 5, 10, 5),
            bgcolor=ft.Colors.GREY_200,
            border_radius=5,
        )
        self.page.add(ft.Column([main_row, bottom_bar], expand=True))

    def _on_open_about(self, _e: ft.Event[ft.IconButton]) -> None:
        """アプリ情報・プライバシーポリシーダイアログを表示します。"""
        open_about_dialog(self.page)

    async def _on_mode_change(self, _e: ft.Event[ft.SegmentedButton]) -> None:
        """AppBarのセグメントボタンによるモード切り替えを処理します。"""
        if self.state.is_processing or self._pending_submit or self._pending_reload:
            self.mode_segment.selected = [self.state.config.view_mode.value]
            self.page.update()
            return
        if not self.mode_segment.selected:
            return
        new_mode = next(iter(self.mode_segment.selected))
        target_mode = ViewMode(new_mode)
        prev_mode = self.state.config.view_mode
        await self.state.set_view_mode(target_mode)
        if self.state.config.view_mode != prev_mode:
            self.current_ai_message = None
            self.last_ai_message = None

    async def _on_pick_pdf(self, _e: ft.Event[Any]) -> None:
        """ファイルピッカーを起動し、有価証券報告書 (PDF) を指定します。"""
        if self._is_picking_pdf:
            return
        self._is_picking_pdf = True
        try:
            file_picker = ft.FilePicker()
            files = await file_picker.pick_files(
                dialog_title="有価証券報告書 (PDF) を選択",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["pdf"],
                allow_multiple=False,
            )
            if files and files[0].path:
                await self.state.set_active_pdf(files[0].path)
        finally:
            self._is_picking_pdf = False

    async def _on_clear_pdf(self, _e: ft.Event[Any]) -> None:
        """選択中の有価証券報告書 (PDF) を解除します。"""
        await self.state.set_active_pdf(None)

    async def _on_open_api_key_dialog(self, _e: ft.Event[Any]) -> None:
        """シンプルモード向けのAPIキー入力・設定ダイアログを表示します。"""

        async def handle_save(val: str) -> None:
            await self.state.update_api_key(val)
            await self._sync_from_state()

        open_api_key_dialog(
            self.page,
            self.state.config.api_key,
            on_save=handle_save,
            on_validation_error=self._show_error,
        )

    async def _on_target_role_change(self, e: ft.Event[ft.TextField]) -> None:
        """シンプルモードの志望職種入力変更を State へ同期します。"""
        value = e.control.value if getattr(e, "control", None) is not None else self.simple_target_role_field.value
        await self.state.set_target_job_role(value or "")

    async def _on_preset_click(self, mode_name: str) -> None:
        """シンプルモードのプリセットボタン押下イベントを処理します。"""
        if self.state.is_processing:
            return
        await self.state.set_target_job_role(self.simple_target_role_field.value or "")
        await self.state.handle_preset_submit(mode_name)

    async def _on_analysis_method_change(self, _e: ft.Event[ft.RadioGroup]) -> None:
        """詳細モードにおける分析方式（直接分析 / RAG）の切り替えを処理します。"""
        selected_method = cast(AnalysisMethod, self.method_radio.value)
        await self.state.set_analysis_method(selected_method)

    async def _on_toggle_file_search(self, _e: ft.Event[ft.Checkbox]) -> None:
        """詳細モードにおけるRAGチェックボックス変更を処理します。"""
        is_rag = bool(self.use_file_search_cb.value)
        method = AnalysisMethod.RAG if is_rag else AnalysisMethod.DIRECT
        self.method_radio.value = method
        await self.state.set_analysis_method(method)

    async def _sync_from_state(self) -> None:
        """State の最新値を UI ウィジェットに反映します。"""
        is_proc = self.state.is_processing
        current_mode = self.state.config.view_mode

        self.mode_segment.selected = [current_mode.value]
        self.mode_segment.disabled = is_proc
        if current_mode == ViewMode.SIMPLE:
            self.left_panel_container.content = self.simple_panel
            self.simple_actions_row.visible = True
            self.advanced_input_row.visible = False
        else:
            self.left_panel_container.content = self.advanced_panel
            self.simple_actions_row.visible = False
            self.advanced_input_row.visible = True

        if self.state.config.api_key:
            self.simple_api_icon.icon = ft.Icons.CHECK_CIRCLE
            self.simple_api_icon.color = ft.Colors.GREEN_600
            self.simple_api_label.value = "登録完了"
            self.simple_api_label.color = ft.Colors.GREEN_700
        else:
            self.simple_api_icon.icon = ft.Icons.WARNING
            self.simple_api_icon.color = ft.Colors.ORANGE_800
            self.simple_api_label.value = "APIキー: 未設定 (要登録)"
            self.simple_api_label.color = ft.Colors.RED_800

        saved_api_key = self.state.config.api_key or ""
        current_field_val = self.api_key_field.value or ""
        if saved_api_key != self._last_synced_api_key:
            self.api_key_field.value = saved_api_key
            self._last_synced_api_key = saved_api_key
        elif not current_field_val and saved_api_key:
            self.api_key_field.value = saved_api_key

        pdf_path = self.state.config.active_pdf_path
        if pdf_path and Path(pdf_path).exists():
            p = Path(pdf_path)
            size_mb = p.stat().st_size / (1024 * 1024)
            size_str = f"{size_mb:.2f} MB" if size_mb >= 1.0 else f"{p.stat().st_size / 1024:.1f} KB"
            self.simple_file_name.value = f"📄 {p.name}"
            self.simple_file_name.color = ft.Colors.BLUE_900
            self.simple_file_meta.value = f"サイズ: {size_str} | パス: {p.parent.name}/{p.name}"
            self.simple_clear_pdf_btn.visible = True

            self.adv_file_name.value = f"📄 {p.name} ({size_str})"
            self.adv_file_name.color = ft.Colors.BLUE_900
            self.adv_clear_pdf_btn.visible = True
            self.pdf_badge_text.value = f"[対象PDF: {p.name}]"
        else:
            self.simple_file_name.value = "有価証券報告書 (PDF) が未選択です"
            self.simple_file_name.color = ft.Colors.GREY_800
            self.simple_file_meta.value = "※ボタンからEDINETの有報PDFを選択してください"
            self.simple_clear_pdf_btn.visible = False

            self.adv_file_name.value = "有報PDF: 未選択"
            self.adv_file_name.color = ft.Colors.GREY_700
            self.adv_clear_pdf_btn.visible = False
            self.pdf_badge_text.value = ""

        self.simple_target_role_field.disabled = is_proc
        if (self.simple_target_role_field.value or "") != self.state.config.target_job_role:
            self.simple_target_role_field.value = self.state.config.target_job_role

        self.btn_preset_finance.disabled = is_proc
        self.btn_preset_human_capital.disabled = is_proc
        self.btn_preset_entry_sheet.disabled = is_proc

        self.send_btn.disabled = is_proc
        self.stop_btn.disabled = not is_proc
        self.simple_stop_btn.disabled = not is_proc
        has_resp_id = bool(self.state.reloadable_response_id)
        self.reload_btn.disabled = is_proc or not has_resp_id
        self.simple_reload_btn.disabled = is_proc or not has_resp_id
        self.input_field.disabled = is_proc

        self.clear_btn.disabled = is_proc
        self.api_key_btn.disabled = is_proc
        self.simple_api_btn.disabled = is_proc
        self.rag_btn.disabled = is_proc
        self.simple_pick_pdf_btn.disabled = is_proc
        self.simple_clear_pdf_btn.disabled = is_proc
        self.adv_pick_pdf_btn.disabled = is_proc
        self.adv_clear_pdf_btn.disabled = is_proc
        self.model_combo.disabled = is_proc
        self.reasoning_combo.disabled = is_proc
        self.vs_combo.disabled = is_proc
        self.method_radio.disabled = is_proc
        self.use_file_search_cb.disabled = is_proc
        self.mode_combo.disabled = is_proc

        self.model_combo.value = self.state.config.model
        reasoning_opts = (
            ["max", "xhigh", "high", "medium", "low", "none"]
            if supports_reasoning_none(self.state.config.model)
            else ["max", "xhigh", "high", "medium", "low"]
        )
        self.reasoning_combo.options = [ft.dropdown.Option(o) for o in reasoning_opts]
        if self.state.config.reasoning_effort in reasoning_opts:
            self.reasoning_combo.value = self.state.config.reasoning_effort
        else:
            self.reasoning_combo.value = AppConfigDefaults.DEFAULT_REASONING
            self.state.config.reasoning_effort = AppConfigDefaults.DEFAULT_REASONING

        self.method_radio.value = self.state.config.analysis_method
        self.use_file_search_cb.value = self.state.config.use_file_search

        self.status_text.value = self.state.status_message
        self.cost_text.value = self.state.cost_info
        self.response_id_text.value = f"前回レスポンスID: {self.state.config.last_response_id or 'None'}"
        self.page.update()

    def _render_ai_markdown(self, raw_text: str) -> str:
        """AI出力文字列から Markdown 本文を抽出し、思考タグ・内部引用マーカーを除去します。"""
        raw_content = extract_markdown_content(raw_text)
        final_report = re.sub(r"<thought>.*?</thought>", "", raw_content, flags=re.DOTALL)
        final_report = re.sub(r"<thought>.*", "", final_report, flags=re.DOTALL).strip()
        return clean_citation_markers(final_report) or ""

    async def _append_log(self, text: str, tag: str) -> None:
        """ログビューにメッセージまたはストリーミングテキストを追加します。"""
        if tag == "user":
            self.chat_list.controls.append(
                ft.Container(
                    content=ft.Text(text, color=UI_COLORS["USER_FG"], selectable=True),
                    bgcolor=UI_COLORS["USER_BG"],
                    border_radius=5,
                    padding=10,
                    margin=ft.Margin.symmetric(vertical=5),
                )
            )
            self.current_ai_message = None
            self.last_ai_message = None
            self.input_field.value = ""
        elif tag == "ai":
            if not self.current_ai_message:
                self.current_ai_text = text
                ai_msg = ft.Markdown(
                    value="",
                    selectable=True,
                    extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
                    md_style_sheet=create_ai_markdown_style(),
                )
                self.current_ai_message = ai_msg
                self.chat_list.controls.append(ai_msg)
            else:
                self.current_ai_text += text

            self.last_ai_message = self.current_ai_message
            self.current_ai_message.value = self._render_ai_markdown(self.current_ai_text)
        elif tag == "ai_replace":
            target = self.current_ai_message or self.last_ai_message
            if target is not None and target in self.chat_list.controls:
                idx = self.chat_list.controls.index(target)
                del self.chat_list.controls[idx + 1 :]
            else:
                while self.chat_list.controls and getattr(self.chat_list.controls[-1], "data", None) in {
                    "error",
                    "status",
                }:
                    self.chat_list.controls.pop()
                ai_msg = ft.Markdown(
                    value="",
                    selectable=True,
                    extension_set=ft.MarkdownExtensionSet.GITHUB_WEB,
                    md_style_sheet=create_ai_markdown_style(),
                )
                self.chat_list.controls.append(ai_msg)
                target = ai_msg
            self.current_ai_message = target
            self.last_ai_message = target
            self.current_ai_text = text
            target.value = self._render_ai_markdown(self.current_ai_text)
        elif tag == "status":
            self.chat_list.controls.append(
                ft.Text(text, size=11, color=ft.Colors.GREY_600, selectable=True, data="status")
            )
        elif tag == "error":
            self.chat_list.controls.append(ft.Text(text, color=ft.Colors.RED, selectable=True, data="error"))
            self.current_ai_message = None
        elif tag == "info":
            self.chat_list.controls.append(
                ft.Text(text, size=11, color=ft.Colors.GREY_600, selectable=True, data="info")
            )
            self.current_ai_message = None

        self.page.update()

    async def _clear_log(self) -> None:
        """チャットログの表示をクリアします。"""
        self.chat_list.controls.clear()
        self.current_ai_message = None
        self.last_ai_message = None
        self.current_ai_text = ""
        self.page.update()

    async def _show_error(self, title: str, msg: str) -> None:
        """エラーダイアログを表示します。"""
        self._show_dialog(title, msg, is_error=True)

    async def _show_info(self, title: str, msg: str) -> None:
        """情報ダイアログを表示します。"""
        self._show_dialog(title, msg, is_error=False)

    def _show_dialog(self, title: str, msg: str, is_error: bool = False) -> None:
        """ダイアログを表示する共通ルーチン。"""

        async def save_error() -> None:
            file_picker = ft.FilePicker()
            timestamp = datetime.now(UTC).astimezone().strftime("%Y%m%d_%H%M")
            path = await file_picker.save_file(
                file_name=f"{timestamp}_error_log.txt",
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=["txt"],
            )
            if path:
                try:
                    await asyncio.to_thread(save_error_log_file, title, msg, Path(path))
                    await self._show_info("保存完了", f"エラーログを保存しました:\n{path}")
                except OSError as ex:
                    await self._show_error("保存エラー", f"エラーログの保存に失敗しました:\n{translate_api_error(ex)}")

        open_info_or_error_dialog(
            self.page,
            title,
            msg,
            is_error=is_error,
            on_save_error=save_error if is_error else None,
        )

    async def _update_vs_combo(self, values: list[str]) -> None:
        """Vector Store のドロップダウン選択肢を更新します。"""
        self.vs_combo.options = [ft.dropdown.Option(val) for val in values]
        current = self.state.config.current_vector_store_id

        current_id = extract_vector_store_id(current)

        found = False
        if current_id:
            for val in values:
                if extract_vector_store_id(val) == current_id:
                    self.vs_combo.value = val
                    found = True
                    break
        if not found:
            self.vs_combo.value = None

        self.page.update()

    async def _on_dropdown_sync(self, _e: ft.Event[ft.Dropdown]) -> None:
        """ドロップダウン変更時に設定を State へ同期・保存し、UI表示を更新します。"""
        await self._sync_to_state()
        await self._sync_from_state()

    @staticmethod
    def _reasoning_options_for(model: str) -> list[str]:
        """モデルに応じた推論強度選択肢リストを返します。"""
        if supports_reasoning_none(model):
            return ["max", "xhigh", "high", "medium", "low", "none"]
        return ["max", "xhigh", "high", "medium", "low"]

    async def _on_model_change(self, _e: ft.Event[ft.Dropdown]) -> None:
        """モデル変更イベントを処理し、推論強度選択肢の動的切替および高額モデル選択時の警告を行います。"""
        prev_model = self.state.config.model
        prev_effort = self.state.config.reasoning_effort
        selected_model = self.model_combo.value or AppConfigDefaults.DEFAULT_MODEL

        if selected_model in HIGH_COST_MODELS:

            def confirm_change() -> None:
                opts = self._reasoning_options_for(selected_model)
                self.reasoning_combo.options = [ft.dropdown.Option(o) for o in opts]
                if self.reasoning_combo.value not in opts:
                    self.reasoning_combo.value = AppConfigDefaults.DEFAULT_REASONING

                async def _apply_confirm() -> None:
                    await self._sync_to_state()
                    await self._sync_from_state()

                self.page.run_task(_apply_confirm)
                self.page.update()

            def cancel_change() -> None:
                self.model_combo.value = prev_model
                prev_opts = self._reasoning_options_for(prev_model)
                self.reasoning_combo.options = [ft.dropdown.Option(o) for o in prev_opts]
                self.reasoning_combo.value = prev_effort
                self.state.config.model = prev_model
                self.state.config.reasoning_effort = prev_effort
                self.page.update()

            open_high_cost_model_dialog(
                self.page,
                selected_model,
                on_cancel=cancel_change,
                on_confirm=confirm_change,
            )
            self.page.update()
            return

        opts = self._reasoning_options_for(selected_model)
        self.reasoning_combo.options = [ft.dropdown.Option(o) for o in opts]
        if self.reasoning_combo.value not in opts:
            self.reasoning_combo.value = AppConfigDefaults.DEFAULT_REASONING

        await self._sync_to_state()
        await self._sync_from_state()

    async def _sync_to_state(self) -> None:
        """UIコンポーネントの入力値を State へ同期します。"""
        prev_model = self.state.config.model
        new_model = self.model_combo.value or AppConfigDefaults.DEFAULT_MODEL
        prev_vs_id = extract_vector_store_id(self.state.config.current_vector_store_id)
        new_vs_id = extract_vector_store_id(self.vs_combo.value)

        if new_model != prev_model or new_vs_id != prev_vs_id:
            self.state.reset_conversation_chain()
            self.current_ai_message = None
            self.last_ai_message = None

        self.state.config.model = new_model
        raw_effort = self.reasoning_combo.value or AppConfigDefaults.DEFAULT_REASONING
        valid_efforts = self._reasoning_options_for(self.state.config.model)
        if raw_effort in valid_efforts:
            self.state.config.reasoning_effort = cast(ReasoningEffort, raw_effort)
        else:
            self.state.config.reasoning_effort = AppConfigDefaults.DEFAULT_REASONING
        self.state.config.system_prompt_mode = self.mode_combo.value or MODE_FINANCIAL
        self.state.config.use_file_search = self.use_file_search_cb.value or False
        self.state.config.current_vector_store_id = self.vs_combo.value
        self.state._save_config_best_effort()

    async def _on_register_key(self, _e: ft.Event[ft.Button]) -> None:
        """APIキー登録ボタンイベントを処理します。"""
        await self.state.update_api_key((self.api_key_field.value or "").strip())
        if self.state.config.api_key:
            self.api_key_field.value = self.state.config.api_key
            self._last_synced_api_key = self.state.config.api_key
            self.page.update()

    async def _on_prompt_mode_select(self, _e: ft.Event[ft.Dropdown]) -> None:
        """プロンプトモード選択イベントを処理します。"""
        mode = self.mode_combo.value or ""
        self.sys_prompt_field.value = self.state.get_system_prompt(mode)
        await self._sync_to_state()
        self.page.update()

    async def _on_clear_context(self, _e: ft.Event[ft.Button]) -> None:
        """コンテキスト消去確認モーダルを表示します。"""
        open_clear_context_dialog(self.page, on_confirm=self.state.clear_context)

    async def _on_save_log(self, _e: ft.Event[ft.Button]) -> None:
        """レポートログ保存ダイアログを開き、Word (.docx) またはテキスト (.txt) として出力します。"""
        text_content = ""
        for control in self.chat_list.controls:
            if getattr(control, "data", None) in {"status", "error", "info"}:
                continue
            if hasattr(control, "content") and hasattr(control.content, "value"):
                text_content += str(control.content.value) + "\n\n"
            elif hasattr(control, "value"):
                text_content += str(control.value) + "\n\n"

        if not text_content.strip():
            await self._show_info("通知", "保存するレポート内容がありません。")
            return

        async def save_as_format(file_type: Literal["docx", "txt"]) -> None:
            file_picker = ft.FilePicker()
            path = await file_picker.save_file(
                dialog_title=f"レポートの保存先を選択 ({file_type.upper()})",
                file_name=build_report_filename(file_type),
                file_type=ft.FilePickerFileType.CUSTOM,
                allowed_extensions=[file_type],
            )
            if not path:
                return

            try:
                await asyncio.to_thread(save_report_file, text_content, Path(path), file_type)
                label = "Wordレポート" if file_type == "docx" else "テキストレポート"
                await self._show_info("保存完了", f"{label}を保存しました:\n{path}")
            except Exception as ex:
                await self._show_error("保存エラー", f"ファイルの保存に失敗しました:\n{translate_api_error(ex)}")

        open_save_format_dialog(self.page, on_select_format=save_as_format)

    async def _start_generation(self) -> None:
        """分析リクエストを開始し、非同期タスクとして実行します。"""
        if self.state.is_processing or self._pending_submit:
            return

        self._pending_submit = True
        try:
            entered_key = (self.api_key_field.value or "").strip()
            saved_key = (self.state.config.api_key or "").strip()
            if entered_key and entered_key != saved_key:
                await self._show_error(
                    "APIキー未登録",
                    "入力欄のAPIキーがまだ登録されていません。先に「登録」ボタンを押してから送信してください。",
                )
                self._pending_submit = False
                return

            await self._sync_to_state()
            user_input = (self.input_field.value or "").strip()
            system_prompt = (self.sys_prompt_field.value or "").strip()

            if user_input:

                async def _run_submit() -> None:
                    try:
                        await self.state.handle_submit(user_input, system_prompt)
                    finally:
                        self._pending_submit = False

                self.page.run_task(_run_submit)
                return
            self._pending_submit = False
        except Exception:
            self._pending_submit = False
            raise

    async def _on_submit_text(self, _e: ft.Event[ft.TextField]) -> None:
        """入力欄での Shift+Enter / Enter 送信イベントを処理します。"""
        await self._start_generation()

    async def _on_submit_button(self, _e: ft.Event[ft.Button]) -> None:
        """送信ボタン押下イベントを処理します。"""
        await self._start_generation()

    async def _on_stop_generation(self, _e: ft.Event[ft.Button]) -> None:
        """停止ボタン押下イベントを処理します。"""
        await self.state.cancel_generation()

    async def _on_reload_response(self, _e: ft.Event[ft.Button]) -> None:
        """再読み込みボタン押下イベントを処理し、追加課金なしで直前回答を取得・再開します。"""
        if self.state.is_processing or self._pending_reload:
            return
        self._pending_reload = True

        async def _run_reload() -> None:
            try:
                await self.state.reload_last_response()
            finally:
                self._pending_reload = False

        self.page.run_task(_run_reload)

    async def _on_open_rag_manager(self, _e: ft.Event[ft.Button]) -> None:
        """ナレッジベース管理画面ダイアログを開きます。"""
        if self._rag_dialog_open:
            return
        from src.ui.rag_manager import show_rag_manager

        entered_key = (self.api_key_field.value or "").strip()
        if entered_key and entered_key != (self.state.config.api_key or ""):
            await self.state.update_api_key(entered_key, silent=True)
        if not self.state.config.api_key or not self.state.client or not self.state.rag_usecase:
            await self._show_error("エラー", "API Keyを登録してください。")
            return

        self._rag_dialog_open = True

        async def _on_rag_closed() -> None:
            self._rag_dialog_open = False
            await self.state.refresh_vector_stores()

        try:
            await show_rag_manager(self.page, self.state.rag_usecase, _on_rag_closed)
        except Exception:
            self._rag_dialog_open = False
            raise
