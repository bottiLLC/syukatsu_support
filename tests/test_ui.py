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

"""UIコンポーネントおよびFletシリアライゼーションの単体テスト。"""

from unittest.mock import AsyncMock, MagicMock

import flet as ft
import msgpack  # type: ignore[import-untyped]
import pytest
from flet.controls.base_control import BaseControl
from flet.messaging.flet_socket_server import configure_encode_object_for_msgpack  # type: ignore[attr-defined]

from src.models import ViewMode
from src.state import AppState
from src.ui import SyukatsuSupportApp


def _attach_dialog_tracker(page: MagicMock) -> list[ft.AlertDialog]:
    """page.show_dialog の呼び出しを追跡し、open=True を設定してリストへ記録するテストヘルパー。"""
    shown: list[ft.AlertDialog] = []

    def fake_show_dialog(dlg: ft.AlertDialog) -> None:
        dlg.open = True
        shown.append(dlg)

    page.show_dialog.side_effect = fake_show_dialog
    return shown


@pytest.mark.asyncio
async def test_ui_segmented_button_serialization_integrity() -> None:
    """SegmentedButtonのselectedプロパティがmsgpackで正常にシリアライズ可能であることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    app = SyukatsuSupportApp(page, state)

    # AppBar タイトルの検証
    assert page.appbar.title.value == "SYUKATSU Support（Powered by gpt-6.2-sol）"

    # 1. 初期構築時の selected が set[str] であることの検証 (Flet 1.2+)
    assert isinstance(app.mode_segment.selected, set)
    assert app.mode_segment.selected == {ViewMode.SIMPLE.value}

    # 2. msgpack パッキングが例外なく完了することの検証
    packed_initial = msgpack.packb(
        ["patchControl", app.mode_segment],
        default=configure_encode_object_for_msgpack(BaseControl),  # type: ignore[no-untyped-call]
    )
    assert isinstance(packed_initial, bytes)
    assert len(packed_initial) > 0

    # 3. state との同期後も set[str] が保持されシリアライズ可能であることの検証
    await state.set_view_mode(ViewMode.ADVANCED)
    assert isinstance(app.mode_segment.selected, set)
    assert app.mode_segment.selected == {ViewMode.ADVANCED.value}

    packed_updated = msgpack.packb(
        ["patchControl", app.mode_segment],
        default=configure_encode_object_for_msgpack(BaseControl),  # type: ignore[no-untyped-call]
    )
    assert isinstance(packed_updated, bytes)
    assert len(packed_updated) > 0


@pytest.mark.asyncio
async def test_ui_step1_card_layout_two_rows() -> None:
    """STEP 1 カードが2行構成（1行目: ラベル/アイコン, 2行目: 設定変更ボタン）であることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    app = SyukatsuSupportApp(page, state)

    # simple_panel の第1要素が step1_card
    step1_card = app.simple_panel.controls[0]
    assert isinstance(step1_card, ft.Card)
    container = step1_card.content
    assert isinstance(container, ft.Container)
    column = container.content
    assert isinstance(column, ft.Column)
    assert len(column.controls) == 2

    # 1行目: Row (STEP 1, Icon, Label)
    row1 = column.controls[0]
    assert isinstance(row1, ft.Row)
    assert app.simple_api_icon in row1.controls
    assert app.simple_api_label in row1.controls

    # 2行目: Row (設定 / 変更 ボタン)
    row2 = column.controls[1]
    assert isinstance(row2, ft.Row)
    assert app.simple_api_btn in row2.controls
    assert row2.alignment == ft.MainAxisAlignment.END


@pytest.mark.asyncio
async def test_ui_api_key_dialog_horizontal_and_compact() -> None:
    """APIキー設定ダイアログが横長（width指定あり）かつ縦方向展開（expand）無しのコンパクト構成であることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []
    shown = _attach_dialog_tracker(page)

    state = AppState()
    app = SyukatsuSupportApp(page, state)

    await app._on_open_api_key_dialog(MagicMock())
    assert len(shown) == 1
    assert page.overlay == []
    dlg = shown[0]
    assert isinstance(dlg, ft.AlertDialog)

    # content は横幅指定された Container であること
    assert isinstance(dlg.content, ft.Container)
    assert dlg.content.width is not None
    assert dlg.content.width >= 600

    # 中身の Column が tight であること
    col = dlg.content.content
    assert isinstance(col, ft.Column)
    assert col.tight is True

    # key_input (TextField) が縦展開 (expand=True) されておらず、横長 (width >= 600) であること
    key_input = next(c for c in col.controls if isinstance(c, ft.TextField))
    assert not key_input.expand
    assert key_input.width is not None and key_input.width >= 600


@pytest.mark.asyncio
async def test_ui_api_key_sync_status(monkeypatch: pytest.MonkeyPatch) -> None:
    """APIキー設定状態の反映と『登録完了』緑色表示への同期を検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.api_key = None
    monkeypatch.setattr(state, "refresh_vector_stores", AsyncMock())

    app = SyukatsuSupportApp(page, state)
    await app._sync_from_state()

    # 未設定時
    assert app.simple_api_label.value == "APIキー: 未設定 (要登録)"
    assert app.simple_api_label.color == ft.Colors.RED_800
    assert app.simple_api_icon.icon == ft.Icons.WARNING

    # APIキー登録時
    await state.update_api_key("sk-test1234567890abcdef", silent=True)
    assert app.simple_api_label.value == "登録完了"
    assert app.simple_api_label.color == ft.Colors.GREEN_700
    assert app.simple_api_icon.icon == ft.Icons.CHECK_CIRCLE
    assert app.simple_api_icon.color == ft.Colors.GREEN_600


@pytest.mark.asyncio
async def test_preset_submit_resets_context_and_suppresses_user_prompt(
    tmp_path: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """かんたんモードのプリセット実行時にコンテキストがリセットされユーザープロンプト表示が抑制されることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    # テスト用ダミーPDF作成
    pdf_file = tmp_path / "dummy.pdf"  # type: ignore[operator]
    pdf_file.write_bytes(b"%PDF-1.4 dummy content")

    state = AppState()
    state.config.api_key = "sk-test123456789"
    state.config.active_pdf_path = str(pdf_file)
    state.config.last_response_id = "resp_previous_chain_999"

    app = SyukatsuSupportApp(page, state)

    # 既存のチャット表示を追加
    app.chat_list.controls.append(ft.Text("過去のチャット結果"))

    received_tags: list[str] = []

    async def mock_text_delta(text: str, tag: str) -> None:
        received_tags.append(tag)

    state.on_text_delta = mock_text_delta

    # handle_submit をモックして呼び出し引数を検証
    recorded_calls: list[dict[str, object]] = []

    async def mock_handle_submit(
        user_input: str,
        system_prompt: str,
        show_user_prompt: bool = True,
        *,
        model_override: str | None = None,
        reasoning_effort_override: str | None = None,
        text_config_override: object = None,
    ) -> None:
        recorded_calls.append(
            {
                "user_input": user_input,
                "system_prompt": system_prompt,
                "show_user_prompt": show_user_prompt,
                "model_override": model_override,
                "reasoning_effort_override": reasoning_effort_override,
                "text_config_override": text_config_override,
            }
        )

    monkeypatch.setattr(state, "handle_submit", mock_handle_submit)

    from src.core.prompts import MODE_FINANCIAL

    await state.handle_preset_submit(MODE_FINANCIAL)

    # 1. 過去のレスポンスIDがクリア（新規チャット化）されていること
    assert state.config.last_response_id is None
    # 2. チャットログがクリアされていること
    assert len(app.chat_list.controls) == 0
    # 3. show_user_prompt=False で実行されたこと
    assert len(recorded_calls) == 1
    assert recorded_calls[0]["show_user_prompt"] is False


@pytest.mark.asyncio
async def test_ui_about_dialog_contains_privacy_and_license() -> None:
    """情報ボタンから About ダイアログが開き、プライバシーポリシーと GPL v3 リンクを含むことを検証します。"""
    from src import APP_VERSION
    from src.ui.dialogs import LICENSE_URL, PRIVACY_POLICY_URL

    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []
    shown = _attach_dialog_tracker(page)

    state = AppState()
    app = SyukatsuSupportApp(page, state)

    info_btn = next(c for c in page.appbar.actions if isinstance(c, ft.IconButton))
    assert info_btn.icon == ft.Icons.INFO_OUTLINE
    app._on_open_about(MagicMock())

    assert len(shown) == 1
    assert page.overlay == []
    dlg = shown[0]
    assert isinstance(dlg, ft.AlertDialog)
    assert isinstance(dlg.content, ft.Container)
    col = dlg.content.content
    assert isinstance(col, ft.Column)

    texts = [c.value for c in col.controls if isinstance(c, ft.Text) and c.value]
    assert any(f"v{APP_VERSION}" in t for t in texts)

    buttons: list[ft.TextButton] = []
    for c in col.controls:
        if isinstance(c, ft.Row):
            buttons.extend(btn for btn in c.controls if isinstance(btn, ft.TextButton))
    urls = [btn.url for btn in buttons]
    assert PRIVACY_POLICY_URL in urls
    assert LICENSE_URL in urls


@pytest.mark.asyncio
async def test_ui_advanced_model_options_and_legacy_fallback() -> None:
    """詳細モードのモデル選択肢に gpt-6.3-astra / gpt-6.1-terra が含まれ、旧 gpt-6.2-astra がフォールバックされることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.model = "gpt-6.2-astra"
    app = SyukatsuSupportApp(page, state)

    option_keys = [opt.key for opt in app.model_combo.options]
    assert option_keys == ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"]
    assert "gpt-6.2-astra" not in option_keys
    assert state.config.model == "gpt-6.2-sol"
    assert app.model_combo.value == "gpt-6.2-sol"


@pytest.mark.asyncio
async def test_ui_model_change_terra_none_and_astra_dialog_cancel() -> None:
    """gpt-6.1-terra で推論強度 none が選択でき、gpt-6.3-astra 切替時に警告とキャンセル復帰が行われることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []
    shown = _attach_dialog_tracker(page)

    state = AppState()
    app = SyukatsuSupportApp(page, state)

    app.model_combo.value = "gpt-6.1-terra"
    await app._on_model_change(MagicMock())
    terra_efforts = [opt.key for opt in app.reasoning_combo.options]
    assert "none" in terra_efforts
    assert state.config.model == "gpt-6.1-terra"

    app.reasoning_combo.value = "none"
    app.model_combo.value = "gpt-6.3-astra"
    await app._on_model_change(MagicMock())
    # 承認前は UI の reasoning_combo と State を変更しないこと
    assert app.reasoning_combo.value == "none"
    assert state.config.model == "gpt-6.1-terra"
    assert len(shown) == 1
    assert page.overlay == []
    dlg = shown[0]
    assert isinstance(dlg, ft.AlertDialog)
    assert isinstance(dlg.content, ft.Text)
    assert "gpt-6.3-astra" in dlg.content.value
    assert "gpt-6.1-terra" in dlg.content.value

    cancel_btn = next(a for a in dlg.actions if isinstance(a, ft.TextButton) and a.content == "いいえ")
    assert callable(cancel_btn.on_click)
    cancel_btn.on_click(MagicMock())  # type: ignore[call-arg]
    assert app.model_combo.value == "gpt-6.1-terra"
    assert state.config.model == "gpt-6.1-terra"
    assert dlg.open is False
    assert page.overlay == []

    # on_dismiss でも変更前モデル・推論強度が復元されること
    app.model_combo.value = "gpt-6.3-astra"
    await app._on_model_change(MagicMock())
    dlg2 = shown[-1]
    assert isinstance(dlg2, ft.AlertDialog)
    assert callable(dlg2.on_dismiss)
    dlg2.on_dismiss(MagicMock())  # type: ignore[call-arg]
    assert app.model_combo.value == "gpt-6.1-terra"
    assert state.config.model == "gpt-6.1-terra"
    assert page.overlay == []


@pytest.mark.asyncio
@pytest.mark.parametrize("previous_model", ["gpt-6.3-astra", "gpt-6.1-terra"])
async def test_simple_mode_preset_keeps_gpt_6_2_sol(
    previous_model: str,
    tmp_path: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """かんたんモードのプリセット実行時は直前の詳細モデルに関わらず gpt-6.2-sol が使用されることを検証します。"""
    from src.core.prompts import MODE_FINANCIAL

    pdf_file = tmp_path / "sample.pdf"  # type: ignore[operator]
    pdf_file.write_bytes(b"%PDF-1.4 sample content")

    state = AppState()
    state.config.api_key = "sk-test123456789"
    state.config.view_mode = ViewMode.SIMPLE
    state.config.model = previous_model
    state.config.active_pdf_path = str(pdf_file)

    mock_submit = AsyncMock()
    monkeypatch.setattr(state, "handle_submit", mock_submit)
    await state.handle_preset_submit(MODE_FINANCIAL)

    assert state.config.model == previous_model
    mock_submit.assert_awaited_once()
    assert mock_submit.call_args.kwargs["model_override"] == "gpt-6.2-sol"
    assert mock_submit.call_args.kwargs["reasoning_effort_override"] == "high"


@pytest.mark.asyncio
async def test_ui_reload_button_state_and_log_tags() -> None:
    """再読み込みボタンの活性状態同期および status / ai / ai_replace ログタグの動作を検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.last_response_id = None
    app = SyukatsuSupportApp(page, state)

    await app._sync_from_state()
    assert app.reload_btn.disabled is True

    state.reloadable_response_id = "resp_reload_ok"
    state.is_processing = False
    await app._sync_from_state()
    assert app.reload_btn.disabled is False

    state.is_processing = True
    await app._sync_from_state()
    assert app.reload_btn.disabled is True

    await app._append_log("開始中...", "status")
    assert app.current_ai_message is None
    await app._append_log('{"markdown_content": "# 途中', "ai")
    assert app.current_ai_message is not None
    assert app.current_ai_message.value == "# 途中"
    # status ログを差し込んでも current_ai_message がリセットされないこと
    await app._append_log("再接続中...", "status")
    assert app.current_ai_message is not None
    await app._append_log('"}', "ai")
    assert app.current_ai_message.value == "# 途中"
    await app._append_log('{"markdown_content": "# 復元済み全文"}', "ai_replace")
    assert app.current_ai_message.value == "# 復元済み全文"


@pytest.mark.asyncio
async def test_ui_separate_right_panel_buttons_and_clear_disabled_during_processing() -> None:
    """かんたん/詳細モードで別ボタンインスタンスを使用し、生成中はコンテキスト消去等が無効化されることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.last_response_id = None
    app = SyukatsuSupportApp(page, state)

    assert app.stop_btn is not app.simple_stop_btn
    assert app.reload_btn is not app.simple_reload_btn
    assert app.save_btn is not app.simple_save_btn

    state.is_processing = True
    await app._sync_from_state()
    assert app.stop_btn.disabled is False
    assert app.simple_stop_btn.disabled is False
    assert app.clear_btn.disabled is True
    assert app.api_key_btn.disabled is True
    assert app.rag_btn.disabled is True

    state.is_processing = False
    state.reloadable_response_id = "resp_sync_1"
    await app._sync_from_state()
    assert app.stop_btn.disabled is True
    assert app.simple_stop_btn.disabled is True
    assert app.reload_btn.disabled is False
    assert app.simple_reload_btn.disabled is False
    assert app.clear_btn.disabled is False


@pytest.mark.asyncio
async def test_ui_pick_pdf_uses_custom_file_type(monkeypatch: pytest.MonkeyPatch) -> None:
    """PDF選択のFilePickerが file_type=CUSTOM と allowed_extensions=['pdf'] を渡すことを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    app = SyukatsuSupportApp(page, state)

    captured_kwargs: dict[str, object] = {}

    async def fake_pick_files(**kwargs: object) -> list[object]:
        captured_kwargs.update(kwargs)
        return []

    fake_picker = MagicMock()
    fake_picker.pick_files = fake_pick_files
    monkeypatch.setattr(ft, "FilePicker", lambda: fake_picker)

    await app._on_pick_pdf(MagicMock())
    assert captured_kwargs["file_type"] == ft.FilePickerFileType.CUSTOM
    assert captured_kwargs["allowed_extensions"] == ["pdf"]


@pytest.mark.asyncio
async def test_high_cost_model_dialog_is_modal_and_waits_for_confirmation() -> None:
    """高額モデル確認ダイアログがモーダルであり、確認前に設定が保存されないことを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []
    shown = _attach_dialog_tracker(page)

    state = AppState()
    state.config.model = "gpt-6.2-sol"
    app = SyukatsuSupportApp(page, state)

    app.model_combo.value = "gpt-6.3-astra"
    await app._on_model_change(MagicMock())

    assert len(shown) == 1
    assert page.overlay == []
    dlg = shown[0]
    assert isinstance(dlg, ft.AlertDialog)
    assert dlg.modal is True
    assert state.config.model == "gpt-6.2-sol"


@pytest.mark.asyncio
async def test_ui_ai_replace_after_info_replaces_in_place_and_reloadable_enables_button() -> None:
    """完了(info)後の ai_replace が既存 Markdown を重複追加せず置換し、reloadable_response_id で再読み込みボタンが活性化することを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.last_response_id = None
    state.reloadable_response_id = "resp_only_reloadable"
    app = SyukatsuSupportApp(page, state)

    await app._sync_from_state()
    assert app.reload_btn.disabled is False
    assert app.simple_reload_btn.disabled is False

    await app._append_log('{"markdown_content": "# 初回"}', "ai")
    await app._append_log("\n[Cost: $0.01]\n", "info")
    md_before = [c for c in app.chat_list.controls if isinstance(c, ft.Markdown)]
    assert len(md_before) == 1

    await app._append_log('{"markdown_content": "# 復元済み"}', "ai_replace")
    md_after = [c for c in app.chat_list.controls if isinstance(c, ft.Markdown)]
    assert len(md_after) == 1
    assert md_after[0].value == "# 復元済み"


@pytest.mark.asyncio
async def test_ui_modal_on_dismiss_rag_reentrancy_and_window_close_shutdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """全モーダルが page.show_dialog で開かれ overlay を使わないこと、RAG 多重起動ガード、ウィンドウクローズ時の shutdown 呼出を検証します。"""
    from src.ui.dialogs import (
        open_about_dialog,
        open_api_key_dialog,
        open_clear_context_dialog,
        open_save_format_dialog,
    )

    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []
    shown = _attach_dialog_tracker(page)

    for dlg in (
        open_api_key_dialog(page, "sk-1", on_save=AsyncMock(), on_validation_error=AsyncMock()),
        open_clear_context_dialog(page, on_confirm=AsyncMock()),
        open_save_format_dialog(page, on_select_format=AsyncMock()),
        open_about_dialog(page),
    ):
        assert dlg in shown
        assert dlg.open is True
        assert page.overlay == []

    state = AppState()
    state.config.api_key = "sk-test-key"
    state.client = MagicMock()
    state.rag_usecase = MagicMock()
    app = SyukatsuSupportApp(page, state)

    show_mock = AsyncMock()
    monkeypatch.setattr("src.ui.rag_manager.show_rag_manager", show_mock)
    app.api_key_field.value = "sk-test-key"
    await app._on_open_rag_manager(MagicMock())
    await app._on_open_rag_manager(MagicMock())
    show_mock.assert_awaited_once()

    # Window close triggers shutdown
    page.run_task.reset_mock()
    app._on_window_event(MagicMock(type=ft.WindowEventType.CLOSE, data="close"))
    page.run_task.assert_called_once_with(state.shutdown)


@pytest.mark.asyncio
async def test_ui_turn2_reload_does_not_overwrite_turn1_markdown() -> None:
    """新規ターン開始時に last_ai_message がクリアされ、2ターン目リロードが1ターン目回答を上書きしないことを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    app = SyukatsuSupportApp(page, state)

    await app._append_log('{"markdown_content": "# Turn 1"}', "ai")
    await app._append_log("\n[Cost: $0.01]\n", "info")
    await app._append_log("[USER] Turn 2", "user")
    assert app.current_ai_message is None
    assert app.last_ai_message is None

    await app._append_log('{"markdown_content": "# Turn 2 復元"}', "ai_replace")
    md_controls = [c for c in app.chat_list.controls if isinstance(c, ft.Markdown)]
    assert len(md_controls) == 2
    assert md_controls[0].value == "# Turn 1"
    assert md_controls[1].value == "# Turn 2 復元"


@pytest.mark.asyncio
async def test_ui_simple_api_btn_disabled_and_model_switch_syncs_reload_and_best_effort_save(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """生成中は simple_api_btn が無効化され、モデル切替時に response_id_text とリロードボタンが同期し、save_config の OSError でクラッシュしないことを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.model = "gpt-6.2-sol"
    state.config.last_response_id = "resp_old_1"
    state.reloadable_response_id = "resp_old_1"
    app = SyukatsuSupportApp(page, state)

    state.is_processing = True
    await app._sync_from_state()
    assert app.simple_api_btn.disabled is True

    state.is_processing = False
    await app._sync_from_state()
    assert app.simple_api_btn.disabled is False
    assert app.reload_btn.disabled is False
    assert "resp_old_1" in (app.response_id_text.value or "")

    monkeypatch.setattr(state, "save_config", MagicMock(side_effect=OSError("locked")))
    app.model_combo.value = "gpt-6.1-terra"
    await app._on_model_change(MagicMock())

    assert state.config.model == "gpt-6.1-terra"
    assert state.config.last_response_id is None
    assert state.reloadable_response_id is None
    assert app.reload_btn.disabled is True
    assert app.simple_reload_btn.disabled is True
    assert "None" in (app.response_id_text.value or "")


@pytest.mark.asyncio
async def test_ui_preset_prevalidation_failure_preserves_last_ai_message_and_clear_log_clears_it() -> None:
    """プリセット事前検証失敗時に last_ai_message が保持され、_clear_log で確実に None になることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.api_key = None
    state.client = None
    app = SyukatsuSupportApp(page, state)

    await app._append_log('{"markdown_content": "# 既存レポート"}', "ai")
    assert app.last_ai_message is not None
    existing_msg = app.last_ai_message

    await app._on_preset_click("財務分析")
    assert app.last_ai_message is existing_msg

    await app._clear_log()
    assert app.last_ai_message is None
    assert app.current_ai_message is None


@pytest.mark.asyncio
async def test_ui_init_schedules_refresh_vector_stores_only_when_api_key_saved() -> None:
    """APIキー保存済み起動時に refresh_vector_stores がスケジュールされ、未設定時はされないことを検証します。"""
    page_with_key = MagicMock(spec=ft.Page)
    page_with_key.window = MagicMock()
    page_with_key.overlay = []
    state_with_key = AppState()
    state_with_key.config.api_key = "sk-saved-key"
    SyukatsuSupportApp(page_with_key, state_with_key)
    scheduled_with_key = [c.args[0] for c in page_with_key.run_task.call_args_list]
    assert state_with_key.refresh_vector_stores in scheduled_with_key

    page_no_key = MagicMock(spec=ft.Page)
    page_no_key.window = MagicMock()
    page_no_key.overlay = []
    state_no_key = AppState()
    state_no_key.config.api_key = None
    SyukatsuSupportApp(page_no_key, state_no_key)
    scheduled_no_key = [c.args[0] for c in page_no_key.run_task.call_args_list]
    assert state_no_key.refresh_vector_stores not in scheduled_no_key


@pytest.mark.asyncio
async def test_ui_advanced_submit_preserves_input_and_last_ai_message_on_prevalidation_failures(
    tmp_path: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """詳細モードの事前バリデーション失敗時に入力テキストと last_ai_message が保持され、送信確定時にクリアされることを検証します。"""
    from src.models import AnalysisMethod

    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.view_mode = ViewMode.ADVANCED
    state.config.api_key = None
    state.client = None
    app = SyukatsuSupportApp(page, state)

    await app._append_log('{"markdown_content": "# 既存レポート"}', "ai")
    existing_ai = app.last_ai_message
    assert existing_ai is not None

    def run_task_inline(coro_fn: object, *args: object) -> None:
        captured_tasks.append((coro_fn, args))

    captured_tasks: list[tuple[object, tuple[object, ...]]] = []
    page.run_task = run_task_inline

    # (a) Missing API key
    app.api_key_field.value = ""
    app.input_field.value = "分析したい質問"
    await app._start_generation()
    assert len(captured_tasks) == 1
    coro_fn, args = captured_tasks.pop()
    await coro_fn(*args)  # type: ignore[operator]
    assert app.input_field.value == "分析したい質問"
    assert app.last_ai_message is existing_ai

    # (b) Unregistered API key typed in field
    app.api_key_field.value = "sk-unsaved-key"
    app.input_field.value = "分析したい質問"
    await app._start_generation()
    assert len(captured_tasks) == 0
    assert app.input_field.value == "分析したい質問"
    assert app.last_ai_message is existing_ai

    # (c) RAG Vector Store unselected
    state.config.api_key = "sk-saved-key"
    state.client = MagicMock()
    app.api_key_field.value = "sk-saved-key"
    app._last_synced_api_key = "sk-saved-key"
    state.config.analysis_method = AnalysisMethod.RAG
    state.config.use_file_search = True
    app.use_file_search_cb.value = True
    app.vs_combo.value = None
    await app._start_generation()
    coro_fn, args = captured_tasks.pop()
    await coro_fn(*args)  # type: ignore[operator]
    assert app.input_field.value == "分析したい質問"
    assert app.last_ai_message is existing_ai

    # (d) Missing PDF on disk
    state.config.analysis_method = AnalysisMethod.DIRECT
    state.config.use_file_search = False
    app.use_file_search_cb.value = False
    state.config.active_pdf_path = str(tmp_path / "missing.pdf")  # type: ignore[operator]
    await app._start_generation()
    coro_fn, args = captured_tasks.pop()
    await coro_fn(*args)  # type: ignore[operator]
    assert app.input_field.value == "分析したい質問"
    assert app.last_ai_message is existing_ai

    # (e) PDF upload failure
    pdf_file = tmp_path / "exists.pdf"  # type: ignore[operator]
    pdf_file.write_bytes(b"%PDF-1.4 dummy")
    state.config.active_pdf_path = str(pdf_file)
    state.client.upload_file = AsyncMock(side_effect=RuntimeError("upload boom"))
    await app._start_generation()
    coro_fn, args = captured_tasks.pop()
    await coro_fn(*args)  # type: ignore[operator]
    assert app.input_field.value == "分析したい質問"
    assert app.last_ai_message is existing_ai

    # Valid submission clears input_field when "user" tag is emitted
    await app._append_log("[USER] 分析したい質問", "user")
    assert app.input_field.value == ""
    assert app.last_ai_message is None


@pytest.mark.asyncio
async def test_ui_sync_from_state_preserves_unsaved_api_key_field() -> None:
    """他操作による _sync_from_state() が未保存の api_key_field 入力を上書きしないことを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.api_key = "sk-old-saved"
    app = SyukatsuSupportApp(page, state)

    app.api_key_field.value = "sk-typing-unsaved"
    await app._sync_from_state()
    assert app.api_key_field.value == "sk-typing-unsaved"

    state.config.api_key = "sk-new-saved"
    await app._sync_from_state()
    assert app.api_key_field.value == "sk-new-saved"


@pytest.mark.asyncio
async def test_ui_update_vs_combo_exact_trailing_id_match() -> None:
    """_update_vs_combo が括弧入りストア名から末尾IDを抽出し完全一致で選択することを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.current_vector_store_id = "Corp (2025) (vs_1)"
    app = SyukatsuSupportApp(page, state)

    await app._update_vs_combo(["Other (vs_12)", "Corp (2025) (vs_1)"])
    assert app.vs_combo.value == "Corp (2025) (vs_1)"

    state.config.current_vector_store_id = "vs_1"
    await app._update_vs_combo(["Other (vs_12)", "Only (vs_100)"])
    assert app.vs_combo.value is None


@pytest.mark.asyncio
async def test_ui_on_save_log_excludes_status_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    """_on_save_log が status タグの一時メッセージを保存本文から除外することを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    app = SyukatsuSupportApp(page, state)

    await app._append_log("[AI (gpt-6.2-sol) analyzing...]", "status")
    await app._append_log('{"markdown_content": "# 最終レポート"}', "ai")

    captured_content: list[str] = []

    def fake_open_dialog(p: object, *, on_select_format: object) -> None:
        captured_cb.append(on_select_format)

    captured_cb: list[object] = []
    monkeypatch.setattr("src.ui.app_view.open_save_format_dialog", fake_open_dialog)

    fake_picker = MagicMock()
    fake_picker.save_file = AsyncMock(return_value="C:/tmp/out.txt")
    monkeypatch.setattr(ft, "FilePicker", lambda: fake_picker)
    monkeypatch.setattr(
        "src.ui.app_view.save_report_file",
        lambda content, path, fmt: captured_content.append(content),
    )

    await app._on_save_log(MagicMock())
    assert len(captured_cb) == 1
    await captured_cb[0]("txt")  # type: ignore[operator]
    assert len(captured_content) == 1
    assert "analyzing..." not in captured_content[0]
    assert "# 最終レポート" in captured_content[0]


@pytest.mark.asyncio
async def test_ui_ai_replace_removes_disconnect_error_and_save_excludes_error_info(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ai_replace 後に切断エラー ft.Text が除去され、_on_save_log が error / info を保存本文から除外することを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    app = SyukatsuSupportApp(page, state)

    await app._append_log('{"markdown_content": "# 途中出力"}', "ai")
    await app._append_log("[切断エラー] 接続が切れました", "error")
    assert any(getattr(c, "data", None) == "error" for c in app.chat_list.controls)

    await app._append_log('{"markdown_content": "# 復元済み全文"}', "ai_replace")
    assert not any(getattr(c, "data", None) == "error" for c in app.chat_list.controls)

    # error / info を再追加しても _on_save_log の本文から除外されること
    await app._append_log("[Cost: $0.05]", "info")
    await app._append_log("[再読み込み完了]", "info")
    await app._append_log("[注意] 途中終了", "error")

    captured_cb: list[object] = []
    captured_content: list[str] = []
    monkeypatch.setattr(
        "src.ui.app_view.open_save_format_dialog",
        lambda p, *, on_select_format: captured_cb.append(on_select_format),
    )
    fake_picker = MagicMock()
    fake_picker.save_file = AsyncMock(return_value="C:/tmp/out.txt")
    monkeypatch.setattr(ft, "FilePicker", lambda: fake_picker)
    monkeypatch.setattr(
        "src.ui.app_view.save_report_file",
        lambda content, path, fmt: captured_content.append(content),
    )

    await app._on_save_log(MagicMock())
    assert len(captured_cb) == 1
    await captured_cb[0]("txt")  # type: ignore[operator]
    assert len(captured_content) == 1
    assert "# 復元済み全文" in captured_content[0]
    assert "Cost: $0.05" not in captured_content[0]
    assert "再読み込み完了" not in captured_content[0]
    assert "途中終了" not in captured_content[0]


@pytest.mark.asyncio
async def test_ui_model_change_keeps_draft_input_and_vs_change_resets_chain() -> None:
    """モデル変更時に未送信テキストが維持され、vs_combo 変更時に会話チェーンがリセットされることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.model = "gpt-6.2-sol"
    state.config.last_response_id = "resp_1"
    state.config.current_vector_store_id = "Store A (vs_a)"
    app = SyukatsuSupportApp(page, state)
    await app._update_vs_combo(["Store A (vs_a)", "Store B (vs_b)"])

    app.input_field.value = "下書き中の質問"
    app.model_combo.value = "gpt-6.1-terra"
    await app._on_model_change(MagicMock())
    assert app.input_field.value == "下書き中の質問"
    assert state.config.last_response_id is None

    # Vector Store 実ID変更時も会話チェーンがリセットされること
    state.config.last_response_id = "resp_2"
    state.reloadable_response_id = "resp_2"
    app.vs_combo.value = "Store B (vs_b)"
    await app._on_dropdown_sync(MagicMock())
    assert state.config.last_response_id is None
    assert state.reloadable_response_id is None


@pytest.mark.asyncio
async def test_ui_on_mode_change_resets_ai_message_refs_and_chain() -> None:
    """モード切替時に current_ai_message / last_ai_message がリセットされることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.view_mode = ViewMode.SIMPLE
    state.config.last_response_id = "resp_mode_1"
    app = SyukatsuSupportApp(page, state)

    marker = ft.Markdown(value="hello")
    app.current_ai_message = marker
    app.last_ai_message = marker

    app.mode_segment.selected = {ViewMode.ADVANCED.value}
    await app._on_mode_change(MagicMock())

    assert state.config.view_mode == ViewMode.ADVANCED
    assert state.config.last_response_id is None
    assert app.current_ai_message is None
    assert app.last_ai_message is None


@pytest.mark.asyncio
async def test_ui_simple_panel_four_steps_and_target_role_sync() -> None:
    """シンプルモードが4ステップ構成（STEP 3: 志望職種、STEP 4: 分析観点）で入力同期・無効化が連動することを検証します。"""
    from unittest.mock import patch

    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.target_job_role = ""
    app = SyukatsuSupportApp(page, state)

    assert len(app.simple_panel.controls) == 4
    assert all(isinstance(c, ft.Card) for c in app.simple_panel.controls)

    step3_card = app.simple_panel.controls[2]
    assert isinstance(step3_card, ft.Card)
    assert isinstance(step3_card.content, ft.Container)
    step3_col = step3_card.content.content
    assert isinstance(step3_col, ft.Column)
    step3_title = step3_col.controls[0]
    assert isinstance(step3_title, ft.Text)
    assert step3_title.value == "STEP 3: 志望職種"
    assert app.simple_target_role_field in step3_col.controls

    step4_card = app.simple_panel.controls[3]
    assert isinstance(step4_card, ft.Card)
    assert isinstance(step4_card.content, ft.Container)
    step4_col = step4_card.content.content
    assert isinstance(step4_col, ft.Column)
    step4_title = step4_col.controls[0]
    assert isinstance(step4_title, ft.Text)
    assert step4_title.value == "STEP 4: 分析する観点を選択（ワンクリックで実行）"
    step4_desc = step4_col.controls[1]
    assert isinstance(step4_desc, ft.Text)
    assert (
        step4_desc.value
        == "有報に加えて、ESの内容をAIに入力する場合は詳細(カスタム)モードでリクエスト入力欄に入力してください。"
    )
    assert not any(
        isinstance(c, ft.Text)
        and c.value is not None
        and "ボタンを押すと、AIが有報を精読し自動でレポートを生成します。" in c.value
        for c in step4_col.controls
    )

    mock_event = MagicMock()
    mock_event.control = MagicMock(value="法人営業")
    with patch.object(state, "_save_config_best_effort"):
        await app._on_target_role_change(mock_event)
    assert state.config.target_job_role == "法人営業"

    state.is_processing = True
    await app._sync_from_state()
    assert app.simple_target_role_field.disabled is True
    assert app.simple_target_role_field.value == "法人営業"

    state.is_processing = False
    await app._sync_from_state()
    assert app.simple_target_role_field.disabled is False


@pytest.mark.asyncio
async def test_ui_mode_segment_disabled_and_mode_change_guarded_during_processing() -> None:
    """処理中・送信保留中は mode_segment が無効化され、_on_mode_change がメッセージ参照を保持することを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.view_mode = ViewMode.SIMPLE
    app = SyukatsuSupportApp(page, state)

    marker = ft.Markdown(value="partial")
    app.current_ai_message = marker
    app.last_ai_message = marker

    state.is_processing = True
    await app._sync_from_state()
    assert app.mode_segment.disabled is True

    app.mode_segment.selected = {ViewMode.ADVANCED.value}
    await app._on_mode_change(MagicMock())
    assert state.config.view_mode == ViewMode.SIMPLE
    assert app.mode_segment.selected == {ViewMode.SIMPLE.value}
    assert app.current_ai_message is marker
    assert app.last_ai_message is marker

    state.is_processing = False
    app._pending_submit = True
    app.mode_segment.selected = {ViewMode.ADVANCED.value}
    await app._on_mode_change(MagicMock())
    assert state.config.view_mode == ViewMode.SIMPLE
    assert app.mode_segment.selected == {ViewMode.SIMPLE.value}
    assert app.current_ai_message is marker
    assert app.last_ai_message is marker


@pytest.mark.asyncio
async def test_ui_reload_button_disabled_when_only_last_response_id_is_set() -> None:
    """last_response_id のみ存在し reloadable_response_id が None の場合、再読み込みボタンが無効であることを検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    state.config.last_response_id = "resp_1"
    state.reloadable_response_id = None
    app = SyukatsuSupportApp(page, state)

    assert app.reload_btn.disabled is True
    assert app.simple_reload_btn.disabled is True

    await app._sync_from_state()
    assert app.reload_btn.disabled is True
    assert app.simple_reload_btn.disabled is True


@pytest.mark.asyncio
async def test_ui_simple_actions_row_and_store_window_bounds() -> None:
    """シンプルモード下部の補足文言削除・折り返し設定・Store向けウィンドウ寸法およびSTEP4配置を検証します。"""
    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []

    state = AppState()
    app = SyukatsuSupportApp(page, state)

    assert app.simple_actions_row.controls == [
        app.simple_stop_btn,
        app.simple_reload_btn,
        app.simple_save_btn,
    ]
    assert app.simple_actions_row.wrap is True
    assert app.simple_actions_row.alignment == ft.MainAxisAlignment.END

    assert app.page.window.min_width is not None
    assert app.page.window.min_height is not None
    assert app.page.window.width is not None
    assert app.page.window.height is not None
    assert app.page.window.min_width <= 1024
    assert app.page.window.min_height <= 680
    assert app.page.window.width <= 1280
    assert app.page.window.height <= 720

    assert app.simple_panel.horizontal_alignment == ft.CrossAxisAlignment.STRETCH
    step4_card = app.simple_panel.controls[3]
    assert isinstance(step4_card, ft.Card)
    assert isinstance(step4_card.content, ft.Container)
    step4_col = step4_card.content.content
    assert isinstance(step4_col, ft.Column)
    assert app.btn_preset_finance in step4_col.controls
    assert app.btn_preset_human_capital in step4_col.controls
    assert app.btn_preset_entry_sheet in step4_col.controls


@pytest.mark.asyncio
async def test_ui_save_format_and_completion_dialogs_close_via_show_dialog_lifecycle() -> None:
    """レポート保存形式選択→保存完了OKの一連のフローが overlay を使わず show_dialog + open=False + update() で閉じることを検証します。"""
    from src.ui.dialogs import open_info_or_error_dialog, open_save_format_dialog

    page = MagicMock(spec=ft.Page)
    page.window = MagicMock()
    page.overlay = []
    shown = _attach_dialog_tracker(page)

    selected: list[str] = []

    async def on_select(fmt: str) -> None:
        selected.append(fmt)

    fmt_dlg = open_save_format_dialog(page, on_select_format=on_select)
    assert shown == [fmt_dlg]
    assert fmt_dlg.open is True
    assert page.overlay == []

    txt_btn = next(a for a in fmt_dlg.actions if isinstance(a, ft.Button) and "テキスト" in str(a.content))
    assert callable(txt_btn.on_click)
    page.update.reset_mock()
    txt_btn.on_click(MagicMock())  # type: ignore[call-arg]
    assert fmt_dlg.open is False
    page.update.assert_called_once()
    assert page.overlay == []
    page.run_task.assert_called_once_with(on_select, "txt")

    info_dlg = open_info_or_error_dialog(page, "保存完了", "テキストレポートを保存しました。")
    assert shown == [fmt_dlg, info_dlg]
    assert info_dlg.open is True
    assert page.overlay == []

    ok_btn = next(a for a in info_dlg.actions if isinstance(a, ft.TextButton) and a.content == "OK")
    assert callable(ok_btn.on_click)
    page.update.reset_mock()
    ok_btn.on_click(MagicMock())
    assert info_dlg.open is False
    page.update.assert_called_once()
    assert page.overlay == []


@pytest.mark.asyncio
async def test_flet_show_dialog_keeps_mounted_until_dismiss() -> None:
    """Flet の BasePage.show_dialog が open=False 時点では _dialogs に保持し、dismiss 完了後に自動除去する契約を検証します。"""
    import flet.controls.base_page as bp

    dummy_page = MagicMock(spec=ft.Page)
    dummy_page._dialogs = bp.Dialogs()
    dummy_page._prepare_dialog = lambda d: bp.BasePage._prepare_dialog(dummy_page, d)
    dummy_page._set_dialog_parent = lambda d: bp.BasePage._set_dialog_parent(dummy_page, d)
    dummy_page._get_original_dialog_on_dismiss = lambda d: bp.BasePage._get_original_dialog_on_dismiss(dummy_page, d)
    dummy_page._wrap_dialog_on_dismiss = lambda d: bp.BasePage._wrap_dialog_on_dismiss(dummy_page, d)
    dummy_page._restore_dialog_on_dismiss = lambda d: bp.BasePage._restore_dialog_on_dismiss(dummy_page, d)
    dummy_page._remove_dialog = lambda d: bp.BasePage._remove_dialog(dummy_page, d)
    dummy_page._dialogs._internal_update = MagicMock()
    dummy_page.show_dialog = lambda d: bp.BasePage.show_dialog(dummy_page, d)

    dlg = ft.AlertDialog(modal=True, title=ft.Text("Test"), content=ft.Text("Body"))
    dummy_page.show_dialog(dlg)
    assert dlg in dummy_page._dialogs.controls
    assert dlg.open is True

    # open=False にした時点では Flutter の dismiss 通知前にツリーから消えないこと
    dlg.open = False
    assert dlg in dummy_page._dialogs.controls

    # Flutter からの dismiss 通知後に _dialogs.controls から除去されること
    assert callable(dlg.on_dismiss)
    await dlg.on_dismiss(MagicMock(data=None))  # type: ignore[call-arg]
    assert dlg not in dummy_page._dialogs.controls
