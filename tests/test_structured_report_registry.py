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

"""構造化レポートレジストリと共通スキーマ対称性の単体テスト。"""

from __future__ import annotations

from src.core.prompts import MODE_ENTRY_SHEET, MODE_FINANCIAL, MODE_HUMAN_CAPITAL, MODE_NO_PROMPT
from src.core.structured_report_registry import (
    STRUCTURED_REPORT_SPECS,
    extract_partial_structured_report_markdown,
    format_structured_report_dict,
    get_structured_report_spec,
)
from src.core.utils import _unescape_json_string


def test_registry_lookup_and_unknown_mode() -> None:
    """レジストリが3モードの仕様を返し、未登録モードには None を返すことを検証します。"""
    for mode in (MODE_FINANCIAL, MODE_HUMAN_CAPITAL, MODE_ENTRY_SHEET):
        spec = get_structured_report_spec(mode)
        assert spec is not None
        assert spec.mode_name == mode

    assert get_structured_report_spec(MODE_NO_PROMPT) is None
    assert get_structured_report_spec("存在しないモード") is None


def test_all_registered_schemas_have_report_type_first() -> None:
    """全3スキーマの先頭プロパティが report_type であり、enum が仕様と一致することを検証します。"""
    for spec in STRUCTURED_REPORT_SPECS:
        text_cfg = spec.build_text_config()
        schema = text_cfg.format.schema_
        props = schema["properties"]
        assert next(iter(props.keys())) == "report_type"
        assert props["report_type"]["enum"] == [spec.report_type]


def test_registry_dispatch_and_legacy_financial_compatibility() -> None:
    """完全辞書・部分JSONの双方で3種別が正しく振り分けられ、旧財務分析JSONも互換維持されることを検証します。"""
    legacy_fin = {
        "company_name": "アマノ株式会社",
        "fiscal_period": "第100期",
        "section_1_business_model": {
            "summary_table_markdown": "| A | B |",
            "surface_strengths": "強み",
            "reality_and_risks": "リスク",
        },
    }
    formatted_legacy = format_structured_report_dict(legacy_fin)
    assert formatted_legacy is not None
    assert formatted_legacy.startswith("# アマノ株式会社 第100期 財務分析")

    assert format_structured_report_dict({"unrelated": True}) is None

    for report_type, expected_suffix in (
        ("financial_analysis", "財務分析"),
        ("human_capital_analysis", "人的資本分析"),
        ("entry_sheet_motivation", "志望動機検討"),
    ):
        chunk = f'{{"report_type": "{report_type}", "company_name": "テスト株式会社", "fiscal_period": "第1期'
        partial = extract_partial_structured_report_markdown(chunk, _unescape_json_string)
        assert partial is not None
        assert partial.startswith(f"# テスト株式会社 第1期 {expected_suffix}")

    assert extract_partial_structured_report_markdown('{"other": "value"}', _unescape_json_string) is None
