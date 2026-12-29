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

"""シンプルモードの構造化レポート種別レジストリとディスパッチ関数。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Final

from src.core.entry_sheet_report_schema import (
    build_entry_sheet_analysis_text_config,
    extract_partial_entry_sheet_report_markdown,
    format_entry_sheet_report_markdown,
    is_entry_sheet_report_dict,
)
from src.core.financial_report_schema import (
    build_financial_analysis_text_config,
    extract_partial_financial_report_markdown,
    format_financial_report_markdown,
    is_financial_analysis_report_dict,
)
from src.core.human_capital_report_schema import (
    build_human_capital_analysis_text_config,
    extract_partial_human_capital_report_markdown,
    format_human_capital_report_markdown,
    is_human_capital_analysis_report_dict,
)
from src.core.prompts import (
    MODE_ENTRY_SHEET,
    MODE_FINANCIAL,
    MODE_HUMAN_CAPITAL,
    build_simple_entry_sheet_prompt,
    build_simple_financial_prompt,
    build_simple_human_capital_prompt,
)
from src.core.structured_report_base import StructuredReportSpec

# 旧 financial_analysis_report（report_type 無し）の判定が他種別を奪わないよう財務分析を末尾に配置
STRUCTURED_REPORT_SPECS: Final[tuple[StructuredReportSpec, ...]] = (
    StructuredReportSpec(
        mode_name=MODE_ENTRY_SHEET,
        report_type="entry_sheet_motivation",
        build_prompt=build_simple_entry_sheet_prompt,
        build_text_config=build_entry_sheet_analysis_text_config,
        matches_dict=is_entry_sheet_report_dict,
        format_markdown=format_entry_sheet_report_markdown,
        extract_partial_markdown=extract_partial_entry_sheet_report_markdown,
    ),
    StructuredReportSpec(
        mode_name=MODE_HUMAN_CAPITAL,
        report_type="human_capital_analysis",
        build_prompt=build_simple_human_capital_prompt,
        build_text_config=build_human_capital_analysis_text_config,
        matches_dict=is_human_capital_analysis_report_dict,
        format_markdown=format_human_capital_report_markdown,
        extract_partial_markdown=extract_partial_human_capital_report_markdown,
    ),
    StructuredReportSpec(
        mode_name=MODE_FINANCIAL,
        report_type="financial_analysis",
        build_prompt=build_simple_financial_prompt,
        build_text_config=build_financial_analysis_text_config,
        matches_dict=is_financial_analysis_report_dict,
        format_markdown=format_financial_report_markdown,
        extract_partial_markdown=extract_partial_financial_report_markdown,
    ),
)

_SPECS_BY_MODE: Final[dict[str, StructuredReportSpec]] = {spec.mode_name: spec for spec in STRUCTURED_REPORT_SPECS}


def get_structured_report_spec(mode_name: str) -> StructuredReportSpec | None:
    """分析モード名に対応する構造化レポート仕様を返します。"""
    return _SPECS_BY_MODE.get(mode_name)


def format_structured_report_dict(data: dict[str, Any]) -> str | None:
    """構造化レポート辞書を対応する定型Markdownへ整形します。該当しない場合は None を返します。"""
    for spec in STRUCTURED_REPORT_SPECS:
        if spec.matches_dict(data):
            return spec.format_markdown(data)
    return None


def extract_partial_structured_report_markdown(raw_text: str, unescape_fn: Callable[[str], str]) -> str | None:
    """ストリーミング途中の構造化JSON断片を判別し、定型Markdownへ復元します。"""
    for spec in STRUCTURED_REPORT_SPECS:
        partial_md = spec.extract_partial_markdown(raw_text, unescape_fn)
        if partial_md is not None:
            return partial_md
    return None
