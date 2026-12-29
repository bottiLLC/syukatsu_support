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

import json
import re
from pathlib import Path

import pytest

from src.core.prompts import (
    ENTRY_SHEET_TARGET_ROLE_PLACEHOLDER,
    HUMAN_CAPITAL_TARGET_ROLE_PLACEHOLDER,
    MODE_ENTRY_SHEET,
    MODE_FINANCIAL,
    MODE_GAKUCHIKA,
    MODE_HUMAN_CAPITAL,
    SHARED_BASE_PROMPT,
    TARGET_JOB_ROLE_PLACEHOLDER,
    PromptManager,
    apply_target_job_role,
)
from src.models import UserConfig

_CJK_PATTERN = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")


def test_prompts_structure() -> None:
    """[構造] 本番の system_prompts.json が生成する辞書が空ではないことを検証します。"""
    manager = PromptManager()
    prompts = manager.prompts
    assert isinstance(prompts, dict), "prompts must be a dict"
    assert len(prompts) > 0, "prompts cannot be empty (Ensure system_prompts.json exists in root)"


@pytest.mark.parametrize("required_key", [MODE_FINANCIAL, MODE_HUMAN_CAPITAL, MODE_GAKUCHIKA, MODE_ENTRY_SHEET])
def test_prompts_keys_exist(required_key: str) -> None:
    """[整合性] 必須の分析モードがキーとして存在することを検証します。"""
    manager = PromptManager()
    assert required_key in manager.prompts, f"Missing required key in JSON: {required_key}"


@pytest.mark.parametrize(
    "mode, expected_keywords",
    [
        (
            MODE_FINANCIAL,
            [
                "Business Model & Segment Reality",
                "Financial Stability vs. Capital Efficiency",
                "OPTIONAL CANDIDATE CONTEXT",
                TARGET_JOB_ROLE_PLACEHOLDER,
            ],
        ),
        (
            MODE_HUMAN_CAPITAL,
            [
                "Holdings Trap",
                "Strategic Non-Disclosure Lens",
                "OPTIONAL CANDIDATE CONTEXT",
                HUMAN_CAPITAL_TARGET_ROLE_PLACEHOLDER,
            ],
        ),
        (MODE_GAKUCHIKA, ["Causal Leap", "Gritty Execution", "3 Probing Questions"]),
        (
            MODE_ENTRY_SHEET,
            [
                "Anti-Arrogance Guardrail",
                "Competitor Differentiation Test",
                "OPTIONAL CANDIDATE CONTEXT",
                ENTRY_SHEET_TARGET_ROLE_PLACEHOLDER,
            ],
        ),
    ],
)
def test_prompts_content_integrity(mode: str, expected_keywords: list[str]) -> None:
    """[コンテンツ] プロンプト構成と必須ドメインタームが含まれていることを検証します。"""
    manager = PromptManager()
    prompt_text = manager.get_prompt(mode)

    assert isinstance(prompt_text, str), f"Prompt for {mode} must be a string"
    assert prompt_text.strip() != "", f"Prompt for {mode} is empty"
    if mode in (MODE_FINANCIAL, MODE_HUMAN_CAPITAL, MODE_ENTRY_SHEET):
        assert 100 < len(prompt_text) < 12000, f"Prompt for {mode} length out of bounds: {len(prompt_text)}"
    else:
        assert 100 < len(prompt_text) < 2500, f"Prompt for {mode} length out of compact bounds: {len(prompt_text)}"
        assert not _CJK_PATTERN.search(prompt_text), f"Prompt for {mode} must be 100% English without CJK characters"

    for keyword in expected_keywords:
        assert keyword in prompt_text, f"Prompt for {mode} is missing expected keyword: '{keyword}'"


def test_prompts_contain_required_sections() -> None:
    """[構造] 全ての非空プロンプトに英語の ### ROLE と ### OBJECTIVE ヘッダーが含まれることを検証します。"""
    manager = PromptManager()
    for mode, prompt_text in manager.prompts.items():
        if not prompt_text:
            continue
        assert "### ROLE" in prompt_text and "### OBJECTIVE" in prompt_text, (
            f"{mode} missing required ### ROLE / ### OBJECTIVE headers"
        )


def test_shared_base_prompt_integrity() -> None:
    """[共通ベース] SHARED_BASE_PROMPT が純粋な英語であり必須ルールを含むことを検証します。"""
    assert SHARED_BASE_PROMPT.strip() != ""
    assert not _CJK_PATTERN.search(SHARED_BASE_PROMPT)
    assert "Japanese" in SHARED_BASE_PROMPT
    assert "Markdown" in SHARED_BASE_PROMPT
    assert "filecite" in SHARED_BASE_PROMPT


def test_root_and_data_system_prompts_in_sync() -> None:
    """[同期] ルートの system_prompts.json と data/system_prompts.json が一致することを検証します。"""
    root_path = Path("system_prompts.json")
    data_path = Path("data/system_prompts.json")
    assert root_path.exists()
    if data_path.exists():
        assert json.loads(root_path.read_text(encoding="utf-8")) == json.loads(data_path.read_text(encoding="utf-8"))


def test_default_config_key_exists_in_prompts() -> None:
    """[統合] UserConfig のデフォルトプロンプトモードが定義内に存在することを検証します。"""
    # Instantiate default config
    config = UserConfig()
    default_mode = config.system_prompt_mode

    manager = PromptManager()
    assert default_mode in manager.prompts, f"Default config mode '{default_mode}' is not defined in manager"


def test_legacy_mode_mapping_backward_compatibility() -> None:
    """[互換性] 旧分析モード名でリクエストした場合も同一のプロンプトが取得できることを検証します。"""
    manager = PromptManager()
    # 旧キーでも新キーでも同一のプロンプトが引けること
    assert manager.get_prompt("有価証券報告書 -財務分析-") == manager.get_prompt(MODE_FINANCIAL)
    assert manager.get_prompt("有価証券報告書 -人的資本分析-") == manager.get_prompt(MODE_HUMAN_CAPITAL)
    assert len(manager.get_prompt("有価証券報告書 -財務分析-")) > 100


def test_prompts_property_returns_defensive_copy() -> None:
    """prompts プロパティの変更が内部辞書に影響しないことを検証します。"""
    manager = PromptManager()
    copied = manager.prompts
    copied["mutated"] = "should not leak"
    assert "mutated" not in manager.prompts
    assert manager.get_prompt("mutated") == ""


def test_prompt_manager_non_dict_json_falls_back(tmp_path: Path) -> None:
    """system_prompts.json のルートが辞書以外の場合もフォールバックまたは空文字エラー状態になることを検証します。"""
    bad_file = tmp_path / "system_prompts.json"
    bad_file.write_text('["not", "a", "dict"]', encoding="utf-8")

    manager = PromptManager(filepath=str(bad_file))
    assert MODE_FINANCIAL in manager.get_all_modes()


def test_prompt_manager_all_candidates_corrupt_sets_load_error_and_empty_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """全候補の system_prompts.json が破損時に load_error を設定し、空文字プロンプトで誤課金を防ぐことを検証します。"""
    bad_primary = tmp_path / "primary.json"
    bad_primary.write_text("{invalid json", encoding="utf-8")
    bad_fallback = tmp_path / "fallback.json"
    bad_fallback.write_text("{also invalid", encoding="utf-8")

    def fake_resource(rel: str) -> Path:
        return bad_fallback if rel == "system_prompts.json" else Path(rel)

    monkeypatch.setattr("src.core.prompts.get_resource_path", fake_resource)
    manager = PromptManager(filepath=str(bad_primary))
    assert manager.load_error is not None
    assert manager.get_prompt(MODE_FINANCIAL) == ""


@pytest.mark.parametrize("blank_role", [None, "", "   \t\n  "])
def test_apply_target_job_role_preserves_placeholder_when_empty(blank_role: str | None) -> None:
    """未入力または空白のみの志望職種ではプレースホルダを保持することを検証します。"""
    manager = PromptManager()
    base = manager.get_prompt(MODE_FINANCIAL)
    assert apply_target_job_role(base, blank_role) == base
    assert TARGET_JOB_ROLE_PLACEHOLDER in apply_target_job_role(base, blank_role)


def test_apply_target_job_role_replaces_and_normalizes_whitespace() -> None:
    """志望職種が入力された場合に空白・改行を正規化して置換し、対象外プロンプトは不変であることを検証します。"""
    manager = PromptManager()
    financial = manager.get_prompt(MODE_FINANCIAL)
    replaced = apply_target_job_role(financial, "  法人営業\n\t（DXソリューション）  ")
    assert TARGET_JOB_ROLE_PLACEHOLDER not in replaced
    assert "法人営業 （DXソリューション）" in replaced

    human_capital = manager.get_prompt(MODE_HUMAN_CAPITAL)
    replaced_hc = apply_target_job_role(human_capital, "  法人営業\n（SaaS） ")
    assert HUMAN_CAPITAL_TARGET_ROLE_PLACEHOLDER not in replaced_hc
    assert "法人営業 （SaaS）" in replaced_hc
    assert HUMAN_CAPITAL_TARGET_ROLE_PLACEHOLDER in apply_target_job_role(human_capital, "   ")

    entry_sheet = manager.get_prompt(MODE_ENTRY_SHEET)
    replaced_es = apply_target_job_role(entry_sheet, "  法人営業\n（DX） ")
    assert ENTRY_SHEET_TARGET_ROLE_PLACEHOLDER not in replaced_es
    assert "法人営業 （DX）" in replaced_es
    assert ENTRY_SHEET_TARGET_ROLE_PLACEHOLDER in apply_target_job_role(entry_sheet, "")

    gakuchika = manager.get_prompt(MODE_GAKUCHIKA)
    assert apply_target_job_role(gakuchika, "法人営業") == gakuchika
