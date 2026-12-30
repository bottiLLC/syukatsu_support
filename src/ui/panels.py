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

"""メイン画面のパネル構築およびウィジェット参照コンテナ定義。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import flet as ft

from src.core.prompts import MODE_ENTRY_SHEET, MODE_FINANCIAL, MODE_HUMAN_CAPITAL
from src.core.utils import get_api_key_storage_label
from src.models import (
    ADVANCED_MODELS,
    AnalysisMethod,
    AppConfigDefaults,
    ViewMode,
    supports_reasoning_none,
)
from src.state import AppState
from src.styles import UI_COLORS


@dataclass(frozen=True)
class SimplePanelWidgets:
    """シンプルモードパネルのウィジェット参照を保持する不変コンテナ。"""

    panel: ft.Column
    api_icon: ft.Icon
    api_label: ft.Text
    api_btn: ft.OutlinedButton
    file_name: ft.Text
    file_meta: ft.Text
    clear_pdf_btn: ft.TextButton
    pick_pdf_btn: ft.Button
    target_role_field: ft.TextField
    btn_preset_finance: ft.FilledButton
    btn_preset_human_capital: ft.FilledButton
    btn_preset_entry_sheet: ft.FilledButton


@dataclass(frozen=True)
class AdvancedPanelWidgets:
    """詳細モードパネルのウィジェット参照を保持する不変コンテナ。"""

    panel: ft.Column
    api_key_field: ft.TextField
    api_key_btn: ft.Button
    api_key_disclaimer: ft.Text
    file_name: ft.Text
    pick_pdf_btn: ft.OutlinedButton
    clear_pdf_btn: ft.TextButton
    method_radio: ft.RadioGroup
    model_combo: ft.Dropdown
    reasoning_combo: ft.Dropdown
    vs_combo: ft.Dropdown
    use_file_search_cb: ft.Checkbox
    rag_btn: ft.Button
    mode_combo: ft.Dropdown
    sys_prompt_field: ft.TextField
    clear_btn: ft.Button


@dataclass(frozen=True)
class RightPanelWidgets:
    """右パネル（レポート出力・操作エリア）のウィジェット参照を保持する不変コンテナ。"""

    column: ft.Column
    response_id_text: ft.Text
    pdf_badge_text: ft.Text
    input_field: ft.TextField
    send_btn: ft.Button
    stop_btn: ft.Button
    reload_btn: ft.Button
    save_btn: ft.Button
    advanced_input_row: ft.Row
    simple_actions_row: ft.Row
    simple_stop_btn: ft.Button
    simple_reload_btn: ft.Button
    simple_save_btn: ft.Button


def create_ai_markdown_style() -> ft.MarkdownStyleSheet:
    """AI返答用のマークダウン文字色・書式スタイルシートを生成します。"""
    fg_color = UI_COLORS["AI_FG"]
    return ft.MarkdownStyleSheet(
        p_text_style=ft.TextStyle(color=fg_color),
        h1_text_style=ft.TextStyle(color=fg_color, weight=ft.FontWeight.BOLD),
        h2_text_style=ft.TextStyle(color=fg_color, weight=ft.FontWeight.BOLD),
        h3_text_style=ft.TextStyle(color=fg_color, weight=ft.FontWeight.BOLD),
        h4_text_style=ft.TextStyle(color=fg_color, weight=ft.FontWeight.BOLD),
        h5_text_style=ft.TextStyle(color=fg_color, weight=ft.FontWeight.BOLD),
        h6_text_style=ft.TextStyle(color=fg_color, weight=ft.FontWeight.BOLD),
        strong_text_style=ft.TextStyle(color=fg_color, weight=ft.FontWeight.BOLD),
        em_text_style=ft.TextStyle(color=fg_color, italic=True),
        list_bullet_text_style=ft.TextStyle(color=fg_color),
        table_body_text_style=ft.TextStyle(color=fg_color),
        table_head_text_style=ft.TextStyle(color=fg_color, weight=ft.FontWeight.BOLD),
        blockquote_text_style=ft.TextStyle(color=fg_color),
    )


def build_appbar(
    view_mode: ViewMode,
    on_mode_change: Callable[[ft.Event[ft.SegmentedButton]], Awaitable[None]],
    on_open_about: Callable[[ft.Event[ft.IconButton]], Awaitable[None] | None] | None = None,
) -> tuple[ft.AppBar, ft.SegmentedButton]:
    """AppBar 常駐型セグメントボタンによるモード切替ヘッダーを構築します。"""
    mode_segment = ft.SegmentedButton(
        segments=[
            ft.Segment(
                value=ViewMode.SIMPLE.value,
                label=ft.Text("🔰 かんたん (シンプル)"),
                icon=ft.Icon(ft.Icons.LIGHTBULB_OUTLINE),
            ),
            ft.Segment(
                value=ViewMode.ADVANCED.value,
                label=ft.Text("⚙️ 詳細 (カスタム)"),
                icon=ft.Icon(ft.Icons.TUNE),
            ),
        ],
        selected={view_mode.value},
        allow_multiple_selection=False,
        on_change=on_mode_change,
    )

    actions: list[ft.Control] = [
        ft.Container(
            content=mode_segment,
            margin=ft.Margin.only(right=8),
        )
    ]
    if on_open_about is not None:
        actions.append(
            ft.IconButton(
                icon=ft.Icons.INFO_OUTLINE,
                tooltip="アプリ情報・プライバシーポリシー",
                on_click=on_open_about,
            )
        )

    appbar = ft.AppBar(
        leading=ft.Icon(ft.Icons.AUTO_AWESOME, color=ft.Colors.BLUE_600, size=26),
        title=ft.Text(
            f"SYUKATSU Support（Powered by {AppConfigDefaults.DEFAULT_MODEL}）",
            weight=ft.FontWeight.BOLD,
            size=18,
        ),
        center_title=False,
        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
        actions=actions,
    )
    return appbar, mode_segment


def build_simple_panel(
    page: ft.Page,
    state: AppState,
    *,
    on_open_api_key_dialog: Callable[[ft.Event[ft.OutlinedButton]], Awaitable[None]],
    on_pick_pdf: Callable[[ft.Event[Any]], Awaitable[None]],
    on_clear_pdf: Callable[[ft.Event[Any]], Awaitable[None]],
    on_preset_click: Callable[[str], Awaitable[None]],
    on_target_role_change: Callable[[ft.Event[ft.TextField]], Awaitable[None]] | None = None,
) -> SimplePanelWidgets:
    """シンプルモード: 直感的な4ステップ動線パネルを構築します。"""
    has_key = bool(state.config.api_key)
    api_icon = ft.Icon(
        ft.Icons.CHECK_CIRCLE if has_key else ft.Icons.WARNING,
        color=ft.Colors.GREEN_600 if has_key else ft.Colors.ORANGE_800,
        size=20,
    )
    api_label = ft.Text(
        "登録完了" if has_key else "APIキー: 未設定 (要登録)",
        size=13,
        weight=ft.FontWeight.W_500,
        color=ft.Colors.GREEN_700 if has_key else ft.Colors.RED_800,
    )
    api_btn = ft.OutlinedButton(
        "設定 / 変更",
        icon=ft.Icons.KEY,
        on_click=on_open_api_key_dialog,
        style=ft.ButtonStyle(padding=ft.Padding(10, 4, 10, 4)),
    )

    step1_card = ft.Card(
        content=ft.Container(
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text("STEP 1", weight=ft.FontWeight.BOLD, color=ft.Colors.BLUE_900),
                            api_icon,
                            api_label,
                        ],
                        alignment=ft.MainAxisAlignment.START,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=8,
                    ),
                    ft.Row([api_btn], alignment=ft.MainAxisAlignment.END),
                ],
                spacing=2,
            ),
            padding=ft.Padding(10, 6, 10, 6),
        ),
        margin=ft.Margin(0, 0, 0, 0),
        elevation=1,
    )

    file_name = ft.Text(
        "有価証券報告書 (PDF) が未選択です",
        size=12,
        weight=ft.FontWeight.BOLD,
        color=ft.Colors.GREY_800,
        text_align=ft.TextAlign.CENTER,
    )
    file_meta = ft.Text("", size=10.5, color=ft.Colors.GREY_600, text_align=ft.TextAlign.CENTER)
    clear_pdf_btn = ft.TextButton("✕ 解除", icon=ft.Icons.CLOSE, visible=False, on_click=on_clear_pdf)
    pick_pdf_btn = ft.Button(
        "有報PDFを選択する",
        icon=ft.Icons.UPLOAD_FILE,
        on_click=on_pick_pdf,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8), padding=ft.Padding(12, 6, 12, 6)),
    )

    step2_drop_zone = ft.Container(
        content=ft.Column(
            [
                ft.Row(
                    [
                        ft.Icon(ft.Icons.PICTURE_AS_PDF, size=22, color=ft.Colors.BLUE_600),
                        pick_pdf_btn,
                        clear_pdf_btn,
                    ],
                    alignment=ft.MainAxisAlignment.CENTER,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=8,
                    wrap=True,
                ),
                file_name,
                file_meta,
            ],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=3,
        ),
        border=ft.Border.all(1.5, ft.Colors.BLUE_300),
        border_radius=10,
        padding=ft.Padding(10, 6, 10, 6),
        bgcolor=ft.Colors.BLUE_50,
    )

    step2_card = ft.Card(
        content=ft.Container(
            content=ft.Column(
                [
                    ft.Text(
                        "STEP 2: 有価証券報告書 (PDF) を指定",
                        weight=ft.FontWeight.BOLD,
                        color=ft.Colors.BLUE_900,
                    ),
                    step2_drop_zone,
                ],
                spacing=4,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            padding=ft.Padding(10, 6, 10, 6),
        ),
        margin=ft.Margin(0, 0, 0, 0),
        elevation=1,
    )

    btn_preset_finance = ft.FilledButton(
        "１．財務分析",
        icon=ft.Icons.ANALYTICS,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=8), padding=ft.Padding(12, 7, 12, 7)),
        on_click=lambda _e: page.run_task(on_preset_click, MODE_FINANCIAL),
    )
    btn_preset_human_capital = ft.FilledButton(
        "２．人的資本分析",
        icon=ft.Icons.PEOPLE_ALT,
        style=ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=8),
            padding=ft.Padding(12, 7, 12, 7),
            bgcolor=ft.Colors.TEAL_700,
        ),
        on_click=lambda _e: page.run_task(on_preset_click, MODE_HUMAN_CAPITAL),
    )
    btn_preset_entry_sheet = ft.FilledButton(
        "３．志望動機検討",
        icon=ft.Icons.LIGHTBULB,
        style=ft.ButtonStyle(
            shape=ft.RoundedRectangleBorder(radius=8),
            padding=ft.Padding(12, 7, 12, 7),
            bgcolor=ft.Colors.AMBER_800,
        ),
        on_click=lambda _e: page.run_task(on_preset_click, MODE_ENTRY_SHEET),
    )

    target_role_field = ft.TextField(
        value=state.config.target_job_role,
        hint_text="例: 法人営業、研究開発、DX推進・ITエンジニア など",
        dense=True,
        content_padding=ft.Padding(10, 8, 10, 8),
        text_size=13,
        max_length=100,
        on_change=on_target_role_change,
    )

    step3_card = ft.Card(
        content=ft.Container(
            content=ft.Column(
                [
                    ft.Text(
                        "STEP 3: 志望職種",
                        weight=ft.FontWeight.BOLD,
                        color=ft.Colors.BLUE_900,
                    ),
                    ft.Text(
                        "任意入力。未入力の場合は「総合職（新卒）」前提で分析します。",
                        size=11,
                        color=ft.Colors.GREY_600,
                    ),
                    target_role_field,
                ],
                spacing=4,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            padding=ft.Padding(10, 6, 10, 6),
        ),
        margin=ft.Margin(0, 0, 0, 0),
        elevation=1,
    )

    step4_card = ft.Card(
        content=ft.Container(
            content=ft.Column(
                [
                    ft.Text(
                        "STEP 4: 分析する観点を選択（ワンクリックで実行）",
                        weight=ft.FontWeight.BOLD,
                        color=ft.Colors.BLUE_900,
                    ),
                    ft.Text(
                        "有報に加えて、ESの内容をAIに入力する場合は詳細(カスタム)モードでリクエスト入力欄に入力してください。",
                        size=11,
                        color=ft.Colors.GREY_600,
                    ),
                    btn_preset_finance,
                    btn_preset_human_capital,
                    btn_preset_entry_sheet,
                ],
                spacing=5,
                horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
            ),
            padding=ft.Padding(10, 6, 10, 6),
        ),
        margin=ft.Margin(0, 0, 0, 0),
        elevation=1,
    )

    panel = ft.Column(
        [step1_card, step2_card, step3_card, step4_card],
        spacing=6,
        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        scroll=ft.ScrollMode.ADAPTIVE,
        expand=True,
    )
    return SimplePanelWidgets(
        panel=panel,
        api_icon=api_icon,
        api_label=api_label,
        api_btn=api_btn,
        file_name=file_name,
        file_meta=file_meta,
        clear_pdf_btn=clear_pdf_btn,
        pick_pdf_btn=pick_pdf_btn,
        target_role_field=target_role_field,
        btn_preset_finance=btn_preset_finance,
        btn_preset_human_capital=btn_preset_human_capital,
        btn_preset_entry_sheet=btn_preset_entry_sheet,
    )


def build_advanced_panel(
    state: AppState,
    *,
    on_register_key: Callable[[ft.Event[ft.Button]], Awaitable[None]],
    on_pick_pdf: Callable[[ft.Event[Any]], Awaitable[None]],
    on_clear_pdf: Callable[[ft.Event[Any]], Awaitable[None]],
    on_analysis_method_change: Callable[[ft.Event[ft.RadioGroup]], Awaitable[None]],
    on_model_change: Callable[[ft.Event[ft.Dropdown]], Awaitable[None]],
    on_toggle_file_search: Callable[[ft.Event[ft.Checkbox]], Awaitable[None]],
    on_open_rag_manager: Callable[[ft.Event[ft.Button]], Awaitable[None]],
    on_prompt_mode_select: Callable[[ft.Event[ft.Dropdown]], Awaitable[None]],
    on_clear_context: Callable[[ft.Event[ft.Button]], Awaitable[None]],
    on_reasoning_change: Callable[[ft.Event[ft.Dropdown]], Awaitable[None]] | None = None,
    on_vs_change: Callable[[ft.Event[ft.Dropdown]], Awaitable[None]] | None = None,
) -> AdvancedPanelWidgets:
    """詳細モード: 自由プロンプト入力、モデル・推論強度・RAG/直接分析パネルを構築します。"""
    api_key_field = ft.TextField(
        label="OpenAI APIキー",
        password=True,
        can_reveal_password=True,
        value=state.config.api_key or "",
        expand=True,
        dense=True,
    )
    api_key_btn = ft.Button("登録", on_click=on_register_key)
    api_key_disclaimer = ft.Text(
        f"※APIキーは{get_api_key_storage_label()}に暗号化保存され、外部送信されません。",
        color=ft.Colors.GREY_600,
        size=10.5,
    )

    file_name = ft.Text("有報PDF: 未選択", size=12, color=ft.Colors.GREY_700, weight=ft.FontWeight.BOLD)
    pick_pdf_btn = ft.OutlinedButton("PDF選択", icon=ft.Icons.UPLOAD_FILE, on_click=on_pick_pdf)
    clear_pdf_btn = ft.TextButton("解除", icon=ft.Icons.CLOSE, visible=False, on_click=on_clear_pdf)
    pdf_select_row = ft.Row(
        [pick_pdf_btn, ft.Container(content=file_name, expand=True), clear_pdf_btn],
        alignment=ft.MainAxisAlignment.START,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    method_radio = ft.RadioGroup(
        content=ft.Row(
            [
                ft.Radio(value=AnalysisMethod.DIRECT, label="⚡ 直接分析 (PDF全文・高速)"),
                ft.Radio(value=AnalysisMethod.RAG, label="📚 RAG分析 (Vector Store)"),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        ),
        value=state.config.analysis_method,
        on_change=on_analysis_method_change,
    )

    current_model = state.config.model
    if current_model not in ADVANCED_MODELS:
        current_model = AppConfigDefaults.DEFAULT_MODEL
        state.config.model = current_model

    reasoning_opts = (
        ["max", "xhigh", "high", "medium", "low", "none"]
        if supports_reasoning_none(current_model)
        else ["max", "xhigh", "high", "medium", "low"]
    )
    if state.config.reasoning_effort not in reasoning_opts:
        state.config.reasoning_effort = AppConfigDefaults.DEFAULT_REASONING

    model_combo = ft.Dropdown(
        label="モデル",
        options=[ft.dropdown.Option(m) for m in ADVANCED_MODELS],
        value=state.config.model,
        expand=True,
        dense=True,
        on_select=on_model_change,
    )
    reasoning_combo = ft.Dropdown(
        label="推論強度",
        options=[ft.dropdown.Option(o) for o in reasoning_opts],
        value=state.config.reasoning_effort,
        expand=True,
        dense=True,
        on_select=on_reasoning_change,
    )

    vs_combo = ft.Dropdown(
        label="Vector Store",
        options=[],
        value=state.config.current_vector_store_id,
        dense=True,
        width=390,
        on_select=on_vs_change,
    )
    use_file_search_cb = ft.Checkbox(
        label="File Search (RAG) ツールを使用",
        value=state.config.use_file_search,
        on_change=on_toggle_file_search,
    )
    rag_btn = ft.Button("🛠️ ナレッジベース管理", on_click=on_open_rag_manager)

    prompt_options = [ft.dropdown.Option(m) for m in state.available_prompt_modes]
    valid_val = (
        state.config.system_prompt_mode
        if state.config.system_prompt_mode in state.available_prompt_modes
        else (state.available_prompt_modes[0] if state.available_prompt_modes else None)
    )
    mode_combo = ft.Dropdown(
        label="分析モード選択",
        options=prompt_options,
        value=valid_val,
        dense=True,
        on_select=on_prompt_mode_select,
        width=390,
    )
    sys_prompt_field = ft.TextField(
        label="システムプロンプト",
        multiline=True,
        width=390,
        min_lines=8,
        max_lines=12,
        value=state.get_system_prompt(valid_val or ""),
        text_size=12,
    )
    clear_btn = ft.Button("🧹 コンテキスト消去", on_click=on_clear_context)

    panel = ft.Column(
        [
            ft.Text("カスタム分析設定", size=16, weight=ft.FontWeight.BOLD),
            ft.Divider(height=1),
            ft.Row([api_key_field, api_key_btn]),
            api_key_disclaimer,
            ft.Divider(height=1),
            ft.Text("有価証券報告書 (PDF)", weight=ft.FontWeight.BOLD, size=13),
            pdf_select_row,
            ft.Text("分析方式", weight=ft.FontWeight.BOLD, size=13),
            method_radio,
            ft.Row([model_combo, reasoning_combo]),
            ft.Divider(height=1),
            ft.Text("ナレッジベース (RAG)", weight=ft.FontWeight.BOLD, size=13),
            vs_combo,
            ft.Row([rag_btn, use_file_search_cb], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Divider(height=1),
            mode_combo,
            sys_prompt_field,
            clear_btn,
        ],
        width=410,
        spacing=6,
        scroll=ft.ScrollMode.ADAPTIVE,
        expand=True,
    )
    return AdvancedPanelWidgets(
        panel=panel,
        api_key_field=api_key_field,
        api_key_btn=api_key_btn,
        api_key_disclaimer=api_key_disclaimer,
        file_name=file_name,
        pick_pdf_btn=pick_pdf_btn,
        clear_pdf_btn=clear_pdf_btn,
        method_radio=method_radio,
        model_combo=model_combo,
        reasoning_combo=reasoning_combo,
        vs_combo=vs_combo,
        use_file_search_cb=use_file_search_cb,
        rag_btn=rag_btn,
        mode_combo=mode_combo,
        sys_prompt_field=sys_prompt_field,
        clear_btn=clear_btn,
    )


def build_right_panel(
    state: AppState,
    chat_list: ft.ListView,
    *,
    on_submit_text: Callable[[ft.Event[ft.TextField]], Awaitable[None]],
    on_submit_button: Callable[[ft.Event[ft.Button]], Awaitable[None]],
    on_stop_generation: Callable[[ft.Event[ft.Button]], Awaitable[None]],
    on_reload_response: Callable[[ft.Event[ft.Button]], Awaitable[None]],
    on_save_log: Callable[[ft.Event[ft.Button]], Awaitable[None]],
) -> RightPanelWidgets:
    """右パネル: レポート出力、ストリーミング、自由入力および保存・停止ボタン群を構築します。"""
    response_id_text = ft.Text(
        f"前回レスポンスID: {state.config.last_response_id or 'None'}",
        size=12,
        color=ft.Colors.GREY_600,
    )
    pdf_badge_text = ft.Text("", size=12, color=ft.Colors.BLUE_800, weight=ft.FontWeight.BOLD)

    log_container = ft.Container(
        content=chat_list,
        border=ft.Border.all(1, ft.Colors.GREY_400),
        border_radius=6,
        padding=12,
        expand=True,
        bgcolor=ft.Colors.WHITE,
    )

    input_field = ft.TextField(
        label="リクエスト入力 (Shift+Enterで改行)",
        multiline=True,
        min_lines=3,
        max_lines=5,
        expand=True,
        on_submit=on_submit_text,
        shift_enter=True,
    )
    send_btn = ft.Button("送信 🚀", on_click=on_submit_button)
    stop_btn = ft.Button("停止 ⏹️", on_click=on_stop_generation, disabled=True)
    has_resp_id = bool(state.reloadable_response_id)
    reload_btn = ft.Button(
        "再読み込み 🔄",
        tooltip="サーバー保存済みの直前回答を追加課金なしで再取得・再開します",
        on_click=on_reload_response,
        disabled=not has_resp_id,
    )
    save_btn = ft.Button("レポート保存 💾", on_click=on_save_log)

    simple_stop_btn = ft.Button("停止 ⏹️", on_click=on_stop_generation, disabled=True)
    simple_reload_btn = ft.Button(
        "再読み込み 🔄",
        tooltip="サーバー保存済みの直前回答を追加課金なしで再取得・再開します",
        on_click=on_reload_response,
        disabled=not has_resp_id,
    )
    simple_save_btn = ft.Button("レポート保存 💾", on_click=on_save_log)

    advanced_input_row = ft.Row(
        [
            input_field,
            ft.Column([send_btn, stop_btn, reload_btn, save_btn], alignment=ft.MainAxisAlignment.START),
        ],
        visible=state.config.view_mode == ViewMode.ADVANCED,
    )
    simple_actions_row = ft.Row(
        [
            simple_stop_btn,
            simple_reload_btn,
            simple_save_btn,
        ],
        visible=state.config.view_mode == ViewMode.SIMPLE,
        alignment=ft.MainAxisAlignment.END,
        spacing=8,
        run_spacing=6,
        wrap=True,
    )

    column = ft.Column(
        [
            ft.Row(
                [
                    ft.Row(
                        [ft.Text("レポート (応答履歴)", size=18, weight=ft.FontWeight.BOLD), pdf_badge_text],
                        spacing=10,
                    ),
                    response_id_text,
                ],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            ),
            log_container,
            simple_actions_row,
            advanced_input_row,
        ],
        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        expand=True,
    )
    return RightPanelWidgets(
        column=column,
        response_id_text=response_id_text,
        pdf_badge_text=pdf_badge_text,
        input_field=input_field,
        send_btn=send_btn,
        stop_btn=stop_btn,
        reload_btn=reload_btn,
        save_btn=save_btn,
        advanced_input_row=advanced_input_row,
        simple_actions_row=simple_actions_row,
        simple_stop_btn=simple_stop_btn,
        simple_reload_btn=simple_reload_btn,
        simple_save_btn=simple_save_btn,
    )
