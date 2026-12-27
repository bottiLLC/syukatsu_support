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

"""アプリケーション共通モーダルダイアログ群。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Final, Literal

import flet as ft

from src import APP_VERSION
from src.core.utils import get_api_key_storage_label

PRIVACY_POLICY_URL: Final[str] = "https://github.com/bottiLLC/syukatsu_support/blob/main/PRIVACY_POLICY.md"
LICENSE_URL: Final[str] = "https://github.com/bottiLLC/syukatsu_support/blob/main/LICENSE"
SUPPORT_ISSUES_URL: Final[str] = "https://github.com/bottiLLC/syukatsu_support/issues"


def _close_and_remove_dialog(page: ft.Page, dlg: ft.AlertDialog) -> None:
    """ダイアログを閉じ、page.overlay から除去します。"""
    dlg.open = False
    if dlg in page.overlay:
        page.overlay.remove(dlg)
    page.update()


def open_info_or_error_dialog(
    page: ft.Page,
    title: str,
    msg: str,
    *,
    is_error: bool = False,
    on_save_error: Callable[[], Awaitable[None]] | None = None,
) -> ft.AlertDialog:
    """情報またはエラーダイアログを表示し、生成した AlertDialog を返します。"""

    def close_dlg(_e: ft.Event[ft.TextButton]) -> None:
        _close_and_remove_dialog(page, dlg)

    actions: list[ft.Control] = [ft.TextButton("OK", on_click=close_dlg)]

    if is_error:
        if on_save_error is not None:

            async def handle_save(_e: ft.Event[ft.TextButton]) -> None:
                await on_save_error()

            actions.insert(0, ft.TextButton("エラーログをローカルに保存", on_click=handle_save))
        actions.insert(
            1 if on_save_error is not None else 0,
            ft.TextButton(
                "開発者にメールで連絡",
                url=(
                    "mailto:info@botti.yokohama?subject=SYUKATSU Support エラー報告"
                    f"&body=※先ほど保存したエラーログを添付してください / アプリVer: v{APP_VERSION} / OS: Windows"
                ),
            ),
        )

    def on_dismiss_dlg(_e: ft.Event[ft.DialogControl]) -> None:
        if dlg in page.overlay:
            page.overlay.remove(dlg)

    dlg = ft.AlertDialog(
        title=ft.Text(title, color=ft.Colors.RED if is_error else ft.Colors.BLUE),
        content=ft.Text(msg),
        actions=actions,
        actions_alignment=ft.MainAxisAlignment.END,
        on_dismiss=on_dismiss_dlg,
    )
    page.overlay.append(dlg)
    dlg.open = True
    page.update()
    return dlg


def open_api_key_dialog(
    page: ft.Page,
    current_key: str | None,
    on_save: Callable[[str], Awaitable[None]],
    on_validation_error: Callable[[str, str], Awaitable[None]],
) -> ft.AlertDialog:
    """シンプルモード向けの API キー設定ダイアログを表示します。"""

    saving = False

    async def save_key() -> None:
        nonlocal saving
        if saving:
            return
        saving = True
        val = key_input.value.strip() if key_input.value else ""
        if not val:
            saving = False
            await on_validation_error("入力エラー", "APIキーを入力してください。")
            return
        _close_and_remove_dialog(page, dlg)
        await on_save(val)

    def close_dialog(_ev: ft.Event[ft.TextButton]) -> None:
        _close_and_remove_dialog(page, dlg)

    def on_dismiss_dlg(_ev: ft.Event[ft.DialogControl]) -> None:
        if dlg in page.overlay:
            page.overlay.remove(dlg)
            page.update()

    def on_submit_key(_ev: ft.Event[ft.TextField]) -> None:
        if not saving:
            page.run_task(save_key)

    def on_click_save(_ev: ft.Event[ft.Button]) -> None:
        if not saving:
            page.run_task(save_key)

    key_input = ft.TextField(
        label="OpenAI APIキー",
        password=True,
        can_reveal_password=True,
        value=current_key or "",
        autofocus=True,
        text_size=13,
        width=680,
        on_submit=on_submit_key,
    )

    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text("OpenAI APIキーの設定", weight=ft.FontWeight.BOLD),
        content=ft.Container(
            content=ft.Column(
                [
                    ft.Text("お持ちの OpenAI APIキー (sk-...) を入力してください。"),
                    key_input,
                    ft.Text(
                        f"※APIキーは{get_api_key_storage_label()}に暗号化保存され、外部送信されません。",
                        size=11,
                        color=ft.Colors.GREY_600,
                    ),
                ],
                tight=True,
                spacing=12,
            ),
            width=720,
        ),
        actions=[
            ft.Button("保存", on_click=on_click_save),
            ft.TextButton("キャンセル", on_click=close_dialog),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
        on_dismiss=on_dismiss_dlg,
    )
    page.overlay.append(dlg)
    dlg.open = True
    page.update()
    return dlg


def open_clear_context_dialog(page: ft.Page, on_confirm: Callable[[], Awaitable[Any]]) -> ft.AlertDialog:
    """セッションコンテキスト消去の確認ダイアログを表示します。"""

    triggered = False

    def confirm_clear(_ev: ft.Event[ft.TextButton]) -> None:
        nonlocal triggered
        if triggered:
            return
        triggered = True
        page.run_task(on_confirm)
        _close_and_remove_dialog(page, dlg)

    def cancel_clear(_ev: ft.Event[ft.TextButton]) -> None:
        _close_and_remove_dialog(page, dlg)

    def on_dismiss_dlg(_ev: ft.Event[ft.DialogControl]) -> None:
        if dlg in page.overlay:
            page.overlay.remove(dlg)
            page.update()

    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text("確認"),
        content=ft.Text("セッションをリセットしますか？"),
        actions=[
            ft.TextButton("はい", on_click=confirm_clear),
            ft.TextButton("いいえ", on_click=cancel_clear),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
        on_dismiss=on_dismiss_dlg,
    )
    page.overlay.append(dlg)
    dlg.open = True
    page.update()
    return dlg


def open_high_cost_model_dialog(
    page: ft.Page,
    model_name: str,
    on_cancel: Callable[[], None],
    on_confirm: Callable[[], Any] | None = None,
) -> ft.AlertDialog:
    """高額推論モデル選択時の確認ダイアログを表示します。"""

    decided = False

    def confirm_change(_ev: ft.Event[ft.TextButton]) -> None:
        nonlocal decided
        decided = True
        _close_and_remove_dialog(page, dlg)
        if on_confirm is not None:
            on_confirm()

    def cancel_change(_ev: ft.Event[ft.TextButton]) -> None:
        nonlocal decided
        decided = True
        on_cancel()
        _close_and_remove_dialog(page, dlg)

    def handle_dismiss(_ev: ft.Event[ft.DialogControl]) -> None:
        if not decided:
            on_cancel()
        if dlg in page.overlay:
            page.overlay.remove(dlg)
            page.update()

    msg = (
        f"{model_name} は最上位の高度推論モデルであり、"
        "gpt-6.2-sol や gpt-6.1-terra、gpt-6-luna と比較して高額なコストが発生する可能性があります。モデルを変更しますか？"
    )
    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text("確認"),
        content=ft.Text(msg),
        actions=[
            ft.TextButton("はい", on_click=confirm_change),
            ft.TextButton("いいえ", on_click=cancel_change),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
        on_dismiss=handle_dismiss,
    )
    page.overlay.append(dlg)
    dlg.open = True
    page.update()
    return dlg


def open_save_format_dialog(
    page: ft.Page,
    on_select_format: Callable[[Literal["docx", "txt"]], Awaitable[None]],
) -> ft.AlertDialog:
    """レポート出力形式（Word / テキスト）の選択ダイアログを表示します。"""

    triggered = False

    def close_format_dlg(_ev: ft.Event[ft.TextButton]) -> None:
        _close_and_remove_dialog(page, dlg)

    def select_docx(_ev: ft.Event[ft.Button]) -> None:
        nonlocal triggered
        if triggered:
            return
        triggered = True
        _close_and_remove_dialog(page, dlg)
        page.run_task(on_select_format, "docx")

    def select_txt(_ev: ft.Event[ft.Button]) -> None:
        nonlocal triggered
        if triggered:
            return
        triggered = True
        _close_and_remove_dialog(page, dlg)
        page.run_task(on_select_format, "txt")

    def on_dismiss_dlg(_ev: ft.Event[ft.DialogControl]) -> None:
        if dlg in page.overlay:
            page.overlay.remove(dlg)
            page.update()

    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text("保存形式の選択", weight=ft.FontWeight.BOLD),
        content=ft.Text(
            "レポートの出力形式を選択してください。\nWord形式（.docx）またはテキスト形式（.txt）で保存できます。"
        ),
        actions=[
            ft.Button("📄 Word (.docx)", on_click=select_docx),
            ft.Button("📝 テキスト (.txt)", on_click=select_txt),
            ft.TextButton("キャンセル", on_click=close_format_dlg),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
        on_dismiss=on_dismiss_dlg,
    )
    page.overlay.append(dlg)
    dlg.open = True
    page.update()
    return dlg


def open_about_dialog(page: ft.Page) -> ft.AlertDialog:
    """アプリ情報（バージョン・プライバシーポリシー・ライセンス・サポート窓口）ダイアログを表示します。"""

    def close_dlg(_ev: ft.Event[ft.TextButton]) -> None:
        _close_and_remove_dialog(page, dlg)

    def on_dismiss_dlg(_ev: ft.Event[ft.DialogControl]) -> None:
        if dlg in page.overlay:
            page.overlay.remove(dlg)
            page.update()

    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text("SYUKATSU Support について", weight=ft.FontWeight.BOLD),
        content=ft.Container(
            content=ft.Column(
                [
                    ft.Text(f"バージョン: v{APP_VERSION}", weight=ft.FontWeight.W_500),
                    ft.Text("提供元: 合同会社ぼっち (bottiLLC)"),
                    ft.Text("ライセンス: GNU General Public License v3.0 (GPL v3)"),
                    ft.Text(
                        "本アプリはユーザーが指定した PDF・プロンプト・OpenAI API キーを用いて"
                        "OpenAI API へ直接通信を行います。開発元サーバーへのデータ収集は行いません。",
                        size=12,
                        color=ft.Colors.GREY_700,
                    ),
                    ft.Row(
                        [
                            ft.TextButton("プライバシーポリシー", url=PRIVACY_POLICY_URL),
                            ft.TextButton("ライセンス (GPL v3)", url=LICENSE_URL),
                        ],
                        wrap=True,
                    ),
                    ft.Row(
                        [
                            ft.TextButton("サポート窓口 (GitHub Issues)", url=SUPPORT_ISSUES_URL),
                            ft.TextButton(
                                "メールで問い合わせ",
                                url=f"mailto:info@botti.yokohama?subject=SYUKATSU Support v{APP_VERSION} お問い合わせ",
                            ),
                        ],
                        wrap=True,
                    ),
                ],
                tight=True,
                spacing=8,
            ),
            width=520,
        ),
        actions=[ft.TextButton("閉じる", on_click=close_dlg)],
        actions_alignment=ft.MainAxisAlignment.END,
        on_dismiss=on_dismiss_dlg,
    )
    page.overlay.append(dlg)
    dlg.open = True
    page.update()
    return dlg
