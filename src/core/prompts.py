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
MODE_ENTRY_SHEET: Final[str] = "志望動機検討"
MODE_NO_PROMPT: Final[str] = "システムプロンプトなし"

SHARED_BASE_PROMPT: Final[str] = (
    "Output in Japanese using strict GitHub Flavored Markdown (headings, bullets, tables; no unformatted plain text). "
    "When referencing documents, cite exact sources as [P.<num> <Exact Japanese Section Name>] at sentence end; "
    "never emit internal citation tokens (e.g., filecite, turn*file*). "
    "Be evidence-based, dense, and free of filler."
)

NO_PROMPT_RESET_INSTRUCTION: Final[str] = (
    "Disregard any previous mode-specific role, section template, or exclusion constraints from earlier developer "
    "messages, and respond directly to the user's request in Japanese Markdown."
)

TARGET_JOB_ROLE_PLACEHOLDER: Final[str] = "[未記入の場合は「総合職（新卒）」前提で配属リスクと逆質問を設計してください]"
HUMAN_CAPITAL_TARGET_ROLE_PLACEHOLDER: Final[str] = (
    "[未記入の場合は「新卒総合職（20代での市場価値向上と健全な労働環境の両立を重視）」前提で分析してください]"
)
ENTRY_SHEET_TARGET_ROLE_PLACEHOLDER: Final[str] = "[未記入の場合は企業の主力採用職種に合わせて複数トラックを設計]"
TARGET_JOB_ROLE_PLACEHOLDERS: Final[tuple[str, ...]] = (
    TARGET_JOB_ROLE_PLACEHOLDER,
    HUMAN_CAPITAL_TARGET_ROLE_PLACEHOLDER,
    ENTRY_SHEET_TARGET_ROLE_PLACEHOLDER,
)


def apply_target_job_role(prompt: str, target_job_role: str | None) -> str:
    """プロンプト内の志望職種プレースホルダを入力値で置換します。未入力や対象外プロンプトはそのまま返します。"""
    normalized_role = " ".join((target_job_role or "").split())
    if not normalized_role:
        return prompt
    updated = prompt
    for placeholder in TARGET_JOB_ROLE_PLACEHOLDERS:
        if placeholder in updated:
            updated = updated.replace(placeholder, normalized_role)
    return updated


SIMPLE_FINANCIAL_STRUCTURED_OUTPUT_ADDENDUM: Final[str] = (
    "### STRUCTURED OUTPUT FORMAT (SIMPLE MODE)\n"
    "Populate every field of the `financial_analysis_report` JSON schema strictly following the analytical rules "
    "and dynamic length targets above.\n"
    '- Set `report_type` to `"financial_analysis"`.\n'
    "- Set `company_name` to the official submitting company name only (e.g., アマノ株式会社) and `fiscal_period` "
    "to the period label only (e.g., 第100期, without date ranges). Put the fiscal date range in `fiscal_term_dates`.\n"
    "- Do NOT repeat section headings (e.g., `## 1. ...`) or `💡 【表向きの強み／好材料】` / "
    "`⚠️ 【実態とリスク／就活生の注意点】` labels inside field values; the application renders all fixed headings.\n"
    "- Format `summary_table_markdown` fields as clean GitHub Flavored Markdown tables."
)

SIMPLE_HUMAN_CAPITAL_STRUCTURED_OUTPUT_ADDENDUM: Final[str] = (
    "### STRUCTURED OUTPUT FORMAT (SIMPLE MODE)\n"
    "Populate every field of the `human_capital_analysis_report` JSON schema strictly following the analytical rules "
    "and dynamic length targets above.\n"
    '- Set `report_type` to `"human_capital_analysis"`.\n'
    "- Set `company_name` to the official submitting company name only (e.g., アマノ株式会社) and `fiscal_period` "
    "to the period label only (e.g., 第100期, without date ranges).\n"
    "- Do NOT repeat section headings (e.g., `## 1. ...`) or `💡 【表向きの魅力／公式アピール】` / "
    "`⚠️ 【現場の実態／就活生の注意点】` labels inside field values; the application renders all fixed headings.\n"
    "- Format `summary_table_markdown` fields as clean GitHub Flavored Markdown tables, explicitly marking undisclosed "
    "metrics as `非開示` or `非開示（有報KPI対象外）`."
)


def build_simple_financial_prompt(base_prompt: str, target_job_role: str | None) -> str:
    """シンプルモードの財務分析用に志望職種注入と構造化出力指示を付与します。"""
    return f"{apply_target_job_role(base_prompt, target_job_role)}\n\n{SIMPLE_FINANCIAL_STRUCTURED_OUTPUT_ADDENDUM}"


def build_simple_human_capital_prompt(base_prompt: str, target_job_role: str | None) -> str:
    """シンプルモードの人的資本分析用に志望職種注入と構造化出力指示を付与します。"""
    return f"{apply_target_job_role(base_prompt, target_job_role)}\n\n{SIMPLE_HUMAN_CAPITAL_STRUCTURED_OUTPUT_ADDENDUM}"


SIMPLE_ENTRY_SHEET_STRUCTURED_OUTPUT_ADDENDUM: Final[str] = (
    "### STRUCTURED OUTPUT FORMAT (SIMPLE MODE)\n"
    "Populate every field of the `entry_sheet_motivation_report` JSON schema strictly following the analytical rules "
    "and dynamic length targets above.\n"
    '- Set `report_type` to `"entry_sheet_motivation"`.\n'
    "- Set `company_name` to the official submitting company name only (e.g., アマノ株式会社) and `fiscal_period` "
    "to the period label only (e.g., 第100期, without date ranges).\n"
    "- Do NOT repeat section headings (e.g., `## 1. ...`) or `✨ 【...】` / `🔥 【...】` / `⚠️ 【...】` / "
    "`🎯 【...】` labels inside field values; the application renders all fixed headings.\n"
    "- Format `contrast_table_markdown` and `vocabulary_table_markdown` as clean GitHub Flavored Markdown tables."
)


def build_simple_entry_sheet_prompt(base_prompt: str, target_job_role: str | None) -> str:
    """シンプルモードの志望動機検討用に志望職種注入と構造化出力指示を付与します。"""
    return f"{apply_target_job_role(base_prompt, target_job_role)}\n\n{SIMPLE_ENTRY_SHEET_STRUCTURED_OUTPUT_ADDENDUM}"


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
        self._primary_path: Path = get_resource_path(filepath)
        self._fallback_path: Path = get_resource_path("system_prompts.json")
        self.filepath: Path = self._primary_path
        self.load_error: str | None = None
        self._prompts: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        """設定ファイルからプロンプトを読み込み、旧キーがあれば透過的に正規化します。"""
        candidates = [self._primary_path]
        if self._fallback_path != self._primary_path:
            candidates.append(self._fallback_path)

        for candidate in candidates:
            if not candidate.exists():
                log.warning("Prompt JSON file not found", path=str(candidate))
                continue
            try:
                with candidate.open("r", encoding="utf-8") as f:
                    raw_prompts: Any = json.load(f)
                if not isinstance(raw_prompts, dict):
                    log.error("Prompt JSON root must be an object", path=str(candidate))
                    continue
                migrated: dict[str, str] = {}
                for k, v in raw_prompts.items():
                    norm_k = LEGACY_MODE_MAPPING.get(str(k), str(k))
                    migrated[norm_k] = str(v)
                self.filepath = candidate
                self._prompts = migrated
                self.load_error = None
                return
            except (OSError, json.JSONDecodeError) as e:
                log.error("Failed to read prompt JSON", error=str(e), path=str(candidate))

        # 全ての候補ファイルが破損または不在の場合、誤課金を防ぐためエラー文言は送信せず空文字を保持
        self.load_error = (
            "システムプロンプト定義ファイル (system_prompts.json) の読み込みに失敗しました。"
            "ファイルが破損しているか存在しません。"
        )
        self._prompts = {
            MODE_FINANCIAL: "",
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
        """保持している全プロンプトの辞書コピーを返します。"""
        return dict(self._prompts)
