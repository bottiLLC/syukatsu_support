"""システムプロンプト定義および管理モジュール。

外部JSONファイル (./data/system_prompts.json) と同期し、分析モード別のシステムプロンプトを管理します。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final

import structlog

from src.core.utils import get_resource_path

log = structlog.get_logger()

# --- Analysis Mode Constants ---
MODE_FINANCIAL: Final[str] = "財務分析"
MODE_HUMAN_CAPITAL: Final[str] = "人的資本分析"
MODE_GAKUCHIKA: Final[str] = "ガクチカ添削"
MODE_ENTRY_SHEET: Final[str] = "志望動機検討"
MODE_NO_PROMPT: Final[str] = "システムプロンプトなし"

SHARED_BASE_PROMPT: Final[str] = (
    "Output in Japanese using strict GitHub Flavored Markdown (headings, bullets, tables; no unformatted plain text). "
    "When referencing documents, cite exact sources as [P.<num> <Exact Japanese Section Name>] at sentence end; "
    "never emit internal citation tokens (e.g., filecite, turn*file*). "
    "Be evidence-based, dense, and free of filler."
)

# 旧分析モード名との後方互換マッピング
LEGACY_MODE_MAPPING: Final[MappingProxyType[str, str]] = MappingProxyType(
    {
        "有価証券報告書 -財務分析-": MODE_FINANCIAL,
        "有価証券報告書 -人的資本分析-": MODE_HUMAN_CAPITAL,
    }
)


class PromptManager:
    """外部 JSON ファイルとプロンプトを同期・管理するクラス。"""

    def __init__(self, filepath: str = "data/system_prompts.json") -> None:
        """PromptManager を初期化し、プロンプトデータをロードします。

        Args:
            filepath: システムプロンプト定義ファイルの相対パス
        """
        primary_path = get_resource_path(filepath)
        fallback_path = get_resource_path("system_prompts.json")

        if primary_path.exists():
            self.filepath: Path = primary_path
        elif fallback_path.exists():
            self.filepath = fallback_path
        else:
            self.filepath = primary_path

        self._prompts: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        """設定ファイルからプロンプトを読み込み、旧キーがあれば透過的に正規化します。"""
        if self.filepath.exists():
            try:
                with self.filepath.open("r", encoding="utf-8") as f:
                    raw_prompts: Any = json.load(f)
                if not isinstance(raw_prompts, dict):
                    log.error("Prompt JSON root must be an object", path=str(self.filepath))
                else:
                    migrated: dict[str, str] = {}
                    for k, v in raw_prompts.items():
                        norm_k = LEGACY_MODE_MAPPING.get(str(k), str(k))
                        migrated[norm_k] = str(v)
                    self._prompts = migrated
                    return
            except (OSError, json.JSONDecodeError) as e:
                log.error("Failed to read prompt JSON", error=str(e), path=str(self.filepath))
        else:
            log.warning("Prompt JSON file not found", path=str(self.filepath))

        # 本番ファイルが存在しない場合の最小限のフェイルセーフ
        self._prompts = {
            MODE_FINANCIAL: "Prompt configuration file not found.",
            MODE_NO_PROMPT: "",
        }

    def get_prompt(self, mode_name: str) -> str:
        """指定された分析モードのプロンプト文字列を返します。旧名称キーにも自動対応します。

        Args:
            mode_name: 分析モードの名称

        Returns:
            str: 該当するシステムプロンプト文字列
        """
        norm_name = LEGACY_MODE_MAPPING.get(mode_name, mode_name)
        return self._prompts.get(norm_name, "")

    def get_all_modes(self) -> list[str]:
        """利用可能な全分析モードのリストを返します。

        Returns:
            list[str]: 分析モード名のリスト
        """
        return list(self._prompts.keys())

    @property
    def prompts(self) -> dict[str, str]:
        """保持している全プロンプトの辞書を返します。"""
        return self._prompts
