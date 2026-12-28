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

"""
セキュリティおよびデータ永続化モジュール。

APIキーの安全な暗号化/復号化（Fernet）および
設定ファイル（config.json）の読み書きを処理します。
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Final

import structlog
from cryptography.fernet import Fernet, InvalidToken
from pydantic import ValidationError

from src import APP_VERSION
from src.core.prompts import MODE_FINANCIAL
from src.core.utils import get_app_data_dir
from src.models import AppConfigDefaults, UserConfig

log = structlog.get_logger()

# 永続データディレクトリの決定論的隔離（開発時は ./data、EXE/MSIX時は %LOCALAPPDATA% 配下）
PROJECT_ROOT: Final[Path] = Path(__file__).resolve().parent.parent.parent
DATA_DIR: Final[Path] = get_app_data_dir()
CONFIG_FILE: Final[Path] = DATA_DIR / "config.json"
KEY_FILE: Final[Path] = DATA_DIR / ".secret.key"


def ensure_storage_initialized() -> None:
    """永続化ストレージディレクトリを検証し、旧配置からのマイグレーションを透過的に実施します。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    legacy_app_dir = Path(os.path.expandvars(r"%LOCALAPPDATA%\SYUKATSU_Support"))
    if not CONFIG_FILE.exists():
        try:
            if (legacy_app_dir / "config.json").exists():
                shutil.copy2(legacy_app_dir / "config.json", CONFIG_FILE)
            elif (PROJECT_ROOT / "config.json").exists():
                shutil.copy2(PROJECT_ROOT / "config.json", CONFIG_FILE)
        except OSError as e:
            log.warning("旧設定ファイルのマイグレーションをスキップしました", error=str(e))

    if not KEY_FILE.exists():
        try:
            if (legacy_app_dir / ".secret.key").exists():
                shutil.copy2(legacy_app_dir / ".secret.key", KEY_FILE)
            elif (PROJECT_ROOT / ".secret.key").exists():
                shutil.copy2(PROJECT_ROOT / ".secret.key", KEY_FILE)
        except OSError as e:
            log.warning("旧暗号化キーのマイグレーションをスキップしました", error=str(e))


class SecurityManager:
    """APIキーの暗号化および復号化をFernetアルゴリズムで提供するクラス。"""

    @staticmethod
    def _load_existing_key() -> bytes | None:
        """既存の暗号化キーを読み取り専用で取得します（欠損・破損時は再生成・上書きしません）。"""
        if not KEY_FILE.exists():
            return None
        try:
            existing_key = KEY_FILE.read_bytes()
            Fernet(existing_key)
            return existing_key
        except (ValueError, OSError) as e:
            log.warning("既存の暗号化キーを読み込めませんでした", error=str(e), path=str(KEY_FILE))
            return None

    @staticmethod
    def _get_or_create_key() -> bytes:
        """暗号化キーを取得または新規生成して返します（暗号化時のみ呼び出されます）。"""
        ensure_storage_initialized()
        if KEY_FILE.exists():
            try:
                existing_key = KEY_FILE.read_bytes()
                Fernet(existing_key)
                return existing_key
            except ValueError as e:
                log.warning("暗号化キーが破損または空のため再生成します", error=str(e), path=str(KEY_FILE))
            except OSError as e:
                log.error("キーファイルの読み込みに失敗しました", error=str(e), path=str(KEY_FILE))
                raise

        log.info("新しい暗号化キーを生成しています。")
        key = Fernet.generate_key()
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=DATA_DIR,
                prefix=".secret.key.",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                tmp_path = Path(tmp_file.name)
                tmp_file.write(key)
            if os.name == "posix":
                tmp_path.chmod(0o600)
            os.replace(tmp_path, KEY_FILE)
        except OSError as e:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
            log.critical("暗号化キーの保存に失敗しました", error=str(e), path=str(KEY_FILE))
            raise
        return key

    @classmethod
    def encrypt(cls, plain_text: str) -> str:
        """平文文字列を暗号化して返します。"""
        if not plain_text:
            return ""
        try:
            fernet = Fernet(cls._get_or_create_key())
            return fernet.encrypt(plain_text.encode("utf-8")).decode("utf-8")
        except Exception as e:
            log.error("暗号化に失敗しました", error=str(e))
            return ""

    @classmethod
    def decrypt(cls, cipher_text: str) -> str | None:
        """暗号化された文字列を復号化します。鍵欠損・破損・失敗時は鍵を再生成せず None を返します。"""
        if not cipher_text:
            return None
        key = cls._load_existing_key()
        if key is None:
            return None
        try:
            fernet = Fernet(key)
            return fernet.decrypt(cipher_text.encode("utf-8")).decode("utf-8")
        except (InvalidToken, Exception) as e:
            log.warning("復号化に失敗しました", error=str(e))
            return None


class ConfigManager:
    """ユーザー設定の永続化およびロードを管理するクラス。"""

    @staticmethod
    def load() -> UserConfig:
        """設定ファイル (config.json) からユーザー設定を読み込みます。"""
        ensure_storage_initialized()
        config_data: dict[str, Any] = {}
        version_mismatch = False
        decrypted_key: str | None = None

        if CONFIG_FILE.exists():
            try:
                with CONFIG_FILE.open("r", encoding="utf-8") as f:
                    file_data = json.load(f)

                if not isinstance(file_data, dict):
                    raise ValueError("config.json root must be a JSON object")

                encrypted_key = file_data.get("encrypted_api_key")
                if encrypted_key:
                    decrypted_key = SecurityManager.decrypt(encrypted_key)
                    if decrypted_key:
                        file_data["api_key"] = decrypted_key
                    else:
                        file_data["api_key"] = None

                file_data.pop("encrypted_api_key", None)
                if file_data.get("app_version") != APP_VERSION:
                    version_mismatch = True
                    log.info(
                        "アプリバージョン変更を検出したため API キーのみ引き継いで設定を初期化します",
                        old_version=file_data.get("app_version"),
                        new_version=APP_VERSION,
                    )
                config_data = file_data

            except (json.JSONDecodeError, ValueError) as e:
                log.error("設定ファイルが破損しているため退避します", error=str(e), path=str(CONFIG_FILE))
                corrupt_path = CONFIG_FILE.with_suffix(".json.corrupt")
                try:
                    CONFIG_FILE.replace(corrupt_path)
                except OSError as move_err:
                    log.warning("破損設定ファイルの退避に失敗しました", error=str(move_err), path=str(corrupt_path))
                config_data = {}
            except OSError as e:
                log.warning(
                    "一時的なI/Oエラーにより設定ファイルを読み込めませんでした（既存ファイルは上書きせず保持します）",
                    error=str(e),
                    path=str(CONFIG_FILE),
                )
            except Exception as e:
                log.error("設定ファイルの読み込みに失敗しました", error=str(e), path=str(CONFIG_FILE))

        env_key = os.getenv("OPENAI_API_KEY")
        if version_mismatch:
            migrated = UserConfig(api_key=decrypted_key, app_version=APP_VERSION)
            try:
                ConfigManager.save(migrated)
            except (OSError, RuntimeError) as save_err:
                log.warning("移行後の設定保存に失敗しました", error=str(save_err), path=str(CONFIG_FILE))
            if env_key:
                migrated._persisted_api_key = decrypted_key
                migrated._api_key_from_env = True
                migrated.api_key = env_key
            return migrated

        if env_key:
            config_data["api_key"] = env_key

        # 環境のリセット（初期表示モード・高コストモデル防止）
        config_data["app_version"] = APP_VERSION
        config_data["view_mode"] = AppConfigDefaults.DEFAULT_VIEW_MODE
        config_data["model"] = AppConfigDefaults.DEFAULT_MODEL
        config_data["reasoning_effort"] = AppConfigDefaults.DEFAULT_REASONING
        config_data["system_prompt_mode"] = MODE_FINANCIAL
        config_data["last_response_id"] = None
        config_data["last_response_model"] = None

        try:
            loaded_cfg = UserConfig(**config_data)
        except ValidationError as e:
            log.error("設定のバリデーションに失敗しました", error=str(e))
            preserved_key = config_data.get("api_key")
            if isinstance(preserved_key, str) and preserved_key:
                try:
                    loaded_cfg = UserConfig(api_key=preserved_key)
                except ValidationError:
                    loaded_cfg = UserConfig()
            else:
                loaded_cfg = UserConfig()

        if env_key:
            loaded_cfg._persisted_api_key = decrypted_key
            loaded_cfg._api_key_from_env = True
        return loaded_cfg

    @staticmethod
    def save(config: UserConfig) -> None:
        """ユーザー設定を設定ファイル (config.json) にアトミックに永続化します。"""
        ensure_storage_initialized()
        tmp_path: Path | None = None
        try:
            data = config.model_dump(exclude={"api_key"})
            key_to_persist = config._persisted_api_key if config._api_key_from_env else config.api_key
            if key_to_persist:
                encrypted = SecurityManager.encrypt(key_to_persist)
                if not encrypted:
                    raise RuntimeError("APIキーの暗号化に失敗しました")
                data["encrypted_api_key"] = encrypted

            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=DATA_DIR,
                prefix="config.json.",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                tmp_path = Path(tmp_file.name)
                json.dump(data, tmp_file, indent=4)
            os.replace(tmp_path, CONFIG_FILE)

            log.info("設定が正常に保存されました。", path=str(CONFIG_FILE))
        except (OSError, RuntimeError) as e:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
            log.error("設定の保存に失敗しました", error=str(e), path=str(CONFIG_FILE))
            raise
