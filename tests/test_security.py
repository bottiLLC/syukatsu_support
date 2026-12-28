# Copyright (C) 2026 合同会社ぼっち (bottiLLC)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

"""セキュリティおよび設定管理モジュール (src/infrastructure/security.py) のユニットテスト。"""

from __future__ import annotations

from pathlib import Path

import pytest

from src.infrastructure.security import (
    ConfigManager,
    SecurityManager,
    ensure_storage_initialized,
)
from src.models import AppConfigDefaults, UserConfig, ViewMode


def test_ensure_storage_initialized_creates_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """ストレージディレクトリが存在しない場合に正しく生成されることを検証します。"""
    # Arrange
    target_data = tmp_path / "data"
    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", target_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", target_data / "config.json")
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", target_data / ".secret.key")

    # Act
    ensure_storage_initialized()

    # Assert
    assert target_data.exists()
    assert target_data.is_dir()


def test_security_manager_encrypt_and_decrypt_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """平文の暗号化と復号化が正しく往復変換できることを検証します。"""
    # Arrange
    target_data = tmp_path / "data"
    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", target_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", target_data / "config.json")
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", target_data / ".secret.key")
    raw_secret = "sk-proj-test-secret-key-12345"

    # Act
    cipher = SecurityManager.encrypt(raw_secret)
    decrypted = SecurityManager.decrypt(cipher)

    # Assert
    assert cipher != raw_secret
    assert len(cipher) > 0
    assert decrypted == raw_secret


def test_security_manager_empty_and_invalid_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """空文字列および不正な暗号文に対して安全にデフォルト値を返すことを検証します。"""
    # Arrange
    target_data = tmp_path / "data"
    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", target_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", target_data / "config.json")
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", target_data / ".secret.key")

    # Act & Assert
    assert SecurityManager.encrypt("") == ""
    assert SecurityManager.decrypt("") is None
    assert SecurityManager.decrypt("invalid-base64-not-a-token") is None


def test_config_manager_save_and_load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """UserConfig の永続化とロードが暗号化キーを保持して正しく動作することを検証します。"""
    # Arrange
    target_data = tmp_path / "data"
    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", target_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", target_data / "config.json")
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", target_data / ".secret.key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    test_config = UserConfig(
        api_key="sk-proj-saved-key-abc",
        view_mode=ViewMode.ADVANCED,
        current_vector_store_id="vs_123456",
        use_file_search=True,
    )

    # Act
    ConfigManager.save(test_config)
    loaded = ConfigManager.load()

    # Assert
    assert loaded.api_key == "sk-proj-saved-key-abc"
    assert loaded.current_vector_store_id == "vs_123456"
    assert loaded.use_file_search is True
    # Invariant overrides
    assert loaded.view_mode == AppConfigDefaults.DEFAULT_VIEW_MODE
    assert loaded.model == AppConfigDefaults.DEFAULT_MODEL
    assert loaded.reasoning_effort == AppConfigDefaults.DEFAULT_REASONING


def test_corrupted_secret_key_regenerates_and_saves_api_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """破損・空の .secret.key でも自動再生成され、APIキーが保存・復元できることを検証します。"""
    target_data = tmp_path / "data"
    target_data.mkdir(parents=True, exist_ok=True)
    key_file = target_data / ".secret.key"
    key_file.write_bytes(b"")

    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", target_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", target_data / "config.json")
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", key_file)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    ConfigManager.save(UserConfig(api_key="sk-proj-recovered-key"))
    loaded = ConfigManager.load()
    assert loaded.api_key == "sk-proj-recovered-key"


def test_config_manager_load_preserves_api_key_on_validation_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """他フィールドのバリデーションエラー時でも復号済み/環境変数の API キーを保持することを検証します。"""
    target_data = tmp_path / "data"
    target_data.mkdir(parents=True, exist_ok=True)
    config_file = target_data / "config.json"
    config_file.write_text('{"analysis_method": "INVALID_ENUM"}', encoding="utf-8")

    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", target_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", config_file)
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", target_data / ".secret.key")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-proj-env-preserved")

    loaded = ConfigManager.load()
    assert loaded.api_key == "sk-proj-env-preserved"


def test_config_manager_load_normalizes_mode_resets_model_and_moves_corrupt_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ConfigManager.load() が MODE_FINANCIAL 統一・last_response_model 初期化・破損 config.json の退避を行うことを検証します。"""
    from src.core.prompts import MODE_FINANCIAL

    target_data = tmp_path / "data"
    target_data.mkdir(parents=True, exist_ok=True)
    config_file = target_data / "config.json"
    config_file.write_text("{corrupt", encoding="utf-8")

    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", target_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", config_file)
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", target_data / ".secret.key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    loaded = ConfigManager.load()
    assert loaded.system_prompt_mode == MODE_FINANCIAL
    assert loaded.last_response_model is None
    assert (target_data / "config.json.corrupt").is_file()
    assert not config_file.exists()


@pytest.mark.parametrize("stored_version", [None, "2.4.0"])
def test_config_manager_migrates_old_version_preserving_only_api_key(
    stored_version: str | None,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """旧バージョン（app_version 欠損または旧番号）の config.json は API キーのみ引き継ぎ他項目を初期化・再保存することを検証します。"""
    import json

    from src import APP_VERSION
    from src.models import AnalysisMethod

    target_data = tmp_path / "data"
    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", target_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", target_data / "config.json")
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", target_data / ".secret.key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    ensure_storage_initialized()
    payload: dict[str, object] = {
        "encrypted_api_key": SecurityManager.encrypt("sk-proj-keep-me"),
        "active_pdf_path": "C:/old/report.pdf",
        "analysis_method": "rag",
        "current_vector_store_id": "vs_old_store",
        "use_file_search": True,
    }
    if stored_version is not None:
        payload["app_version"] = stored_version
    (target_data / "config.json").write_text(json.dumps(payload), encoding="utf-8")

    loaded = ConfigManager.load()
    assert loaded.app_version == APP_VERSION
    assert loaded.api_key == "sk-proj-keep-me"
    assert loaded.active_pdf_path is None
    assert loaded.analysis_method == AnalysisMethod.DIRECT
    assert loaded.current_vector_store_id is None
    assert loaded.use_file_search is False

    resaved = json.loads((target_data / "config.json").read_text(encoding="utf-8"))
    assert resaved["app_version"] == APP_VERSION
    assert resaved["active_pdf_path"] is None
    assert resaved["current_vector_store_id"] is None
    assert resaved["use_file_search"] is False


def test_config_manager_same_version_keeps_existing_settings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同一 app_version の config.json 読み込み時は既存の RAG/PDF 設定が維持されることを検証します。"""
    from src import APP_VERSION
    from src.models import AnalysisMethod

    target_data = tmp_path / "data"
    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", target_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", target_data / "config.json")
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", target_data / ".secret.key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    ConfigManager.save(
        UserConfig(
            app_version=APP_VERSION,
            api_key="sk-proj-same-ver",
            active_pdf_path="C:/current/report.pdf",
            analysis_method=AnalysisMethod.RAG,
            current_vector_store_id="vs_keep_me",
            use_file_search=True,
        )
    )

    loaded = ConfigManager.load()
    assert loaded.app_version == APP_VERSION
    assert loaded.api_key == "sk-proj-same-ver"
    assert loaded.active_pdf_path == "C:/current/report.pdf"
    assert loaded.analysis_method == AnalysisMethod.RAG
    assert loaded.current_vector_store_id == "vs_keep_me"
    assert loaded.use_file_search is True


def test_decrypt_does_not_create_or_overwrite_missing_or_corrupt_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """decrypt() が .secret.key の欠損・破損時に鍵を新規生成・上書きしないことを検証します。"""
    target_data = tmp_path / "data"
    target_data.mkdir(parents=True, exist_ok=True)
    key_file = target_data / ".secret.key"

    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", target_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", target_data / "config.json")
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", key_file)

    assert SecurityManager.decrypt("dummy-cipher") is None
    assert not key_file.exists()

    key_file.write_bytes(b"corrupted-key-bytes")
    assert SecurityManager.decrypt("dummy-cipher") is None
    assert key_file.read_bytes() == b"corrupted-key-bytes"


@pytest.mark.asyncio
async def test_config_save_propagates_oserror_and_update_api_key_reports_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ConfigManager.save() が OSError を再送出し一時ファイルを残さず、update_api_key() がエラー通知のみ行うことを検証します。"""
    from src.state import AppState

    target_data = tmp_path / "data"
    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", target_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", target_data / "config.json")
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", target_data / ".secret.key")

    def fail_replace(_src: object, _dst: object) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr("src.infrastructure.security.os.replace", fail_replace)

    with pytest.raises(PermissionError):
        ConfigManager.save(UserConfig(api_key=None))

    assert list(target_data.glob("*.tmp")) == []

    state = AppState()
    state.config.api_key = "sk-proj-old-key-0000"
    state.config.last_response_id = "resp_keep_1"
    state._uploaded_file_cache[("a.pdf", 1, 2)] = "file_keep_1"
    errors: list[tuple[str, str]] = []
    infos: list[tuple[str, str]] = []

    async def cap_err(title: str, msg: str) -> None:
        errors.append((title, msg))

    async def cap_info(title: str, msg: str) -> None:
        infos.append((title, msg))

    state.on_error = cap_err
    state.on_info = cap_info
    monkeypatch.setattr(state, "save_config", lambda: (_ for _ in ()).throw(PermissionError("locked")))

    await state.update_api_key("sk-proj-test-key-123456")
    assert len(errors) == 1
    assert errors[0][0] == "設定保存エラー"
    assert len(infos) == 0
    assert state.config.api_key == "sk-proj-old-key-0000"
    assert state.config.last_response_id == "resp_keep_1"
    assert state._uploaded_file_cache == {("a.pdf", 1, 2): "file_keep_1"}


def test_config_manager_load_preserves_file_on_transient_oserror(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """config.json 読み込み時の OSError で既存ファイルが上書き・退避されないことを検証します。"""
    target_data = tmp_path / "data"
    target_data.mkdir(parents=True, exist_ok=True)
    config_file = target_data / "config.json"
    original_content = '{"app_version": "0.0.1", "encrypted_api_key": "dummy"}'
    config_file.write_text(original_content, encoding="utf-8")

    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", target_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", config_file)
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", target_data / ".secret.key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    real_open = Path.open

    def fail_config_open(self: Path, *args: object, **kwargs: object) -> object:
        if self == config_file:
            raise PermissionError("temporary lock")
        return real_open(self, *args, **kwargs)  # type: ignore[call-overload]

    monkeypatch.setattr(Path, "open", fail_config_open)

    loaded = ConfigManager.load()
    monkeypatch.undo()
    assert loaded.api_key is None
    assert config_file.read_text(encoding="utf-8") == original_content
    assert not config_file.with_suffix(".json.corrupt").exists()


def test_config_manager_save_does_not_overwrite_disk_key_when_env_override_active(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OPENAI_API_KEY 環境変数が有効な状態で ConfigManager.save を実行してもディスク上のキーが上書きされないことを検証します。"""
    from src import APP_VERSION

    target_data = tmp_path / "data"
    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", target_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", target_data / "config.json")
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", target_data / ".secret.key")

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    ConfigManager.save(UserConfig(app_version=APP_VERSION, api_key="sk-disk"))

    monkeypatch.setenv("OPENAI_API_KEY", "sk-env")
    loaded = ConfigManager.load()
    assert loaded.api_key == "sk-env"

    # バックグラウンド保存相当を実行
    loaded.use_file_search = True
    ConfigManager.save(loaded)

    # 環境変数解除後に再読込してもディスク上のキーが保持されていること
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    reloaded = ConfigManager.load()
    assert reloaded.api_key == "sk-disk"
    assert reloaded.use_file_search is True
