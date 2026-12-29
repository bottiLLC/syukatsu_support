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

"""シンプルモード「財務分析」向けの構造化出力スキーマと決定的Markdownレンダラー。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.core.structured_report_base import (
    append_table_section,
    as_clean_str,
    build_strict_text_config,
    build_table_section_schema,
    parse_partial_json_object,
)
from src.models import ResponseTextConfig

FINANCIAL_ANALYSIS_SCHEMA_NAME: Final[str] = "financial_analysis_report"
_STRENGTHS_HEADING: Final[str] = "### 💡 【表向きの強み／好材料】"
_RISKS_HEADING: Final[str] = "### ⚠️ 【実態とリスク／就活生の注意点】"


class FinancialTableSection(BaseModel):
    """コンパクト表・強み・リスクを持つ財務分析セクション。"""

    model_config = ConfigDict(extra="forbid")

    summary_table_markdown: str
    surface_strengths: str
    reality_and_risks: str


class FinancialRiskSection(BaseModel):
    """表を伴わない事業リスクセクション。"""

    model_config = ConfigDict(extra="forbid")

    surface_strengths: str
    reality_and_risks: str


class ReverseQuestionItem(BaseModel):
    """最終面接向けの逆質問1件。"""

    model_config = ConfigDict(extra="forbid")

    title: str
    spoken_script: str
    strategic_intent: str
    expected_answer_and_followup: str


class FinancialVerdictSection(BaseModel):
    """総合評価および逆質問セクション。"""

    model_config = ConfigDict(extra="forbid")

    business_phase_and_fit: str
    reverse_questions: list[ReverseQuestionItem] = Field(min_length=2, max_length=2)


class FinancialAnalysisReport(BaseModel):
    """シンプルモード「財務分析」の構造化出力ルートモデル。"""

    model_config = ConfigDict(extra="forbid")

    report_type: Literal["financial_analysis"] = "financial_analysis"
    company_name: str
    fiscal_period: str
    security_code: str
    fiscal_term_dates: str
    accounting_standard: str
    reporting_basis: str
    currency_unit: str
    assumed_candidate_track: str
    section_1_business_model: FinancialTableSection
    section_2_profitability: FinancialTableSection
    section_3_financial_stability: FinancialTableSection
    section_4_strategy_allocation: FinancialTableSection
    section_5_business_risks: FinancialRiskSection
    section_6_verdict_and_questions: FinancialVerdictSection


def _table_section_schema(section_desc: str, table_desc: str) -> dict[str, Any]:
    return build_table_section_schema(
        section_desc=section_desc,
        table_desc=table_desc,
        strengths_desc="表向きの強み・好材料（本文のみ。見出しラベルや絵文字プレフィックスは含めない）。",
        risks_desc="実態とリスク・就活生の注意点（本文のみ。見出しラベルや絵文字プレフィックスは含めない）。",
    )


def get_financial_analysis_json_schema() -> dict[str, Any]:
    """OpenAI Responses API strict Structured Outputs 準拠の JSON Schema を返します。"""
    properties: dict[str, Any] = {
        "report_type": {
            "type": "string",
            "enum": ["financial_analysis"],
            "description": "レポート種別識別子（固定値: financial_analysis）。",
        },
        "company_name": {
            "type": "string",
            "description": "提出会社名（正式名称。例: アマノ株式会社）",
        },
        "fiscal_period": {
            "type": "string",
            "description": "有価証券報告書の期表記のみ（例: 第100期）。日付範囲は含めない。",
        },
        "security_code": {
            "type": "string",
            "description": "証券コード（例: 6436）。非上場の場合は「非上場」。",
        },
        "fiscal_term_dates": {
            "type": "string",
            "description": "対象事業年度の期間（例: 2024年4月1日〜2025年3月31日）。",
        },
        "accounting_standard": {
            "type": "string",
            "description": "会計基準（日本基準 / IFRS / 米国基準 等）。",
        },
        "reporting_basis": {
            "type": "string",
            "description": "連結・単体の別（例: 連結優先 / 単体のみ）。",
        },
        "currency_unit": {
            "type": "string",
            "description": "金額単位（例: 百万円 / 億円）。",
        },
        "assumed_candidate_track": {
            "type": "string",
            "description": "想定志望職種・関心領域（未記入時は「総合職（新卒）」）。",
        },
        "section_1_business_model": _table_section_schema(
            "Section 1: ビジネスモデルとセグメントの実態",
            "セグメント別売上高・利益・利益率・構成比（調整額を別行）のコンパクトなMarkdown表。",
        ),
        "section_2_profitability": _table_section_schema(
            "Section 2: 収益性と稼ぐ力の質",
            "複数期の主要PL指標（売上高・粗利率・販管費率・営業利益・営業利益率・純利益・受注残高）のMarkdown表。",
        ),
        "section_3_financial_stability": _table_section_schema(
            "Section 3: 財務安全性と資本効率",
            "自己資本比率・現預金・有利子負債・のれん無形資産・ROE・営業/投資/財務CFのMarkdown表。",
        ),
        "section_4_strategy_allocation": _table_section_schema(
            "Section 4: 成長戦略と資本配分の実態",
            "セグメント別の設備投資・研究開発費・既存利益構成比（開示範囲）のMarkdown表。",
        ),
        "section_5_business_risks": {
            "type": "object",
            "description": "Section 5: 事業リスクと新卒キャリアへの影響",
            "properties": {
                "surface_strengths": {
                    "type": "string",
                    "description": "会社が掲げるリスク対応・強み（本文のみ。見出しラベルや絵文字プレフィックスは含めない）。",
                },
                "reality_and_risks": {
                    "type": "string",
                    "description": "固有の構造リスク2〜3点と3〜5年後の新卒キャリアへの具体的影響（本文のみ）。",
                },
            },
            "required": ["surface_strengths", "reality_and_risks"],
            "additionalProperties": False,
        },
        "section_6_verdict_and_questions": {
            "type": "object",
            "description": "Section 6: 総合評価と最終面接向け・逆質問",
            "properties": {
                "business_phase_and_fit": {
                    "type": "string",
                    "description": "現在の事業フェーズと、向いている人材・ミスマッチになりやすい人材。",
                },
                "reverse_questions": {
                    "type": "array",
                    "description": "財務上の緊張・矛盾に切り込む最終面接向けの逆質問（2問）。",
                    "minItems": 2,
                    "maxItems": 2,
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {
                                "type": "string",
                                "description": "逆質問の論点を表す簡潔な見出し。",
                            },
                            "spoken_script": {
                                "type": "string",
                                "description": "面接でそのまま話せるスクリプト（150〜220字、Fact→Context→Question）。",
                            },
                            "strategic_intent": {
                                "type": "string",
                                "description": "質問の狙い（どの財務的矛盾・論点を確認するか）。",
                            },
                            "expected_answer_and_followup": {
                                "type": "string",
                                "description": "役員の想定回答と、好印象を残す切り返しコメント。",
                            },
                        },
                        "required": [
                            "title",
                            "spoken_script",
                            "strategic_intent",
                            "expected_answer_and_followup",
                        ],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["business_phase_and_fit", "reverse_questions"],
            "additionalProperties": False,
        },
    }
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties.keys()),
        "additionalProperties": False,
    }


def build_financial_analysis_text_config() -> ResponseTextConfig:
    """シンプルモード「財務分析」用の ResponseTextConfig を構築します。"""
    return build_strict_text_config(FINANCIAL_ANALYSIS_SCHEMA_NAME, get_financial_analysis_json_schema())


def is_financial_analysis_report_dict(data: dict[str, Any]) -> bool:
    """辞書が財務分析の構造化レポート形式かどうかを判定します（旧report_type無し形式も互換対応）。"""
    return data.get("report_type") == "financial_analysis" or (
        "company_name" in data and "fiscal_period" in data and "section_1_business_model" in data
    )


def format_financial_report_markdown(report: FinancialAnalysisReport | dict[str, Any]) -> str:
    """完全またはストリーミング途中の財務分析構造化データを定型Markdownに整形します。"""
    data = report.model_dump() if isinstance(report, FinancialAnalysisReport) else report
    lines: list[str] = []

    company = as_clean_str(data.get("company_name"))
    period = as_clean_str(data.get("fiscal_period"))
    if company or period:
        title_parts = [part for part in (company, period, "財務分析") if part]
        lines.append(f"# {' '.join(title_parts)}")

    code = as_clean_str(data.get("security_code"))
    term_dates = as_clean_str(data.get("fiscal_term_dates"))
    std = as_clean_str(data.get("accounting_standard"))
    basis = as_clean_str(data.get("reporting_basis"))
    unit = as_clean_str(data.get("currency_unit"))
    track = as_clean_str(data.get("assumed_candidate_track"))

    meta_lines: list[str] = []
    if company or code:
        company_disp = company or "-"
        code_disp = code or "-"
        meta_lines.append(f"- **企業名・証券コード**: {company_disp}（{code_disp}）")
    if period or term_dates:
        period_disp = f"{period}（{term_dates}）" if period and term_dates else (period or term_dates)
        meta_lines.append(f"- **対象期間**: {period_disp}")
    if std or basis or unit:
        info_parts = [p for p in (std, basis, f"単位: {unit}" if unit else "") if p]
        meta_lines.append(f"- **会計基準・対象・単位**: {' / '.join(info_parts)}")
    if track:
        meta_lines.append(f"- **想定志望職種**: {track}")

    if meta_lines:
        lines.append("## 0. レポート概要")
        lines.append("\n".join(meta_lines))

    for heading, key in (
        ("## 1. ビジネスモデルとセグメントの実態", "section_1_business_model"),
        ("## 2. 収益性と稼ぐ力の質", "section_2_profitability"),
        ("## 3. 財務安全性と資本効率", "section_3_financial_stability"),
        ("## 4. 成長戦略と資本配分の実態", "section_4_strategy_allocation"),
    ):
        append_table_section(
            lines,
            heading=heading,
            section=data.get(key),
            strengths_heading=_STRENGTHS_HEADING,
            risks_heading=_RISKS_HEADING,
        )

    sec5 = data.get("section_5_business_risks")
    if isinstance(sec5, dict):
        s5_strengths = as_clean_str(sec5.get("surface_strengths"))
        s5_risks = as_clean_str(sec5.get("reality_and_risks"))
        if s5_strengths or s5_risks:
            lines.append("## 5. 事業リスクと新卒キャリアへの影響")
            if s5_strengths:
                lines.append(_STRENGTHS_HEADING)
                lines.append(s5_strengths)
            if s5_risks:
                lines.append(_RISKS_HEADING)
                lines.append(s5_risks)

    sec6 = data.get("section_6_verdict_and_questions")
    if isinstance(sec6, dict):
        phase_fit = as_clean_str(sec6.get("business_phase_and_fit"))
        questions = sec6.get("reverse_questions")
        has_questions = isinstance(questions, list) and any(isinstance(q, dict) and q for q in questions)
        if phase_fit or has_questions:
            lines.append("## 6. 総合評価と最終面接向け・逆質問")
            if phase_fit:
                lines.append("### 企業フェーズと向いている人材・ミスマッチ")
                lines.append(phase_fit)
            if isinstance(questions, list):
                for idx, item in enumerate(questions, start=1):
                    if not isinstance(item, dict):
                        continue
                    q_title = as_clean_str(item.get("title"))
                    script = as_clean_str(item.get("spoken_script"))
                    intent = as_clean_str(item.get("strategic_intent"))
                    followup = as_clean_str(item.get("expected_answer_and_followup"))
                    if not (q_title or script or intent or followup):
                        continue
                    lines.append(f"### 逆質問 {idx}: {q_title}" if q_title else f"### 逆質問 {idx}")
                    q_bullets: list[str] = []
                    if script:
                        q_bullets.append(f"- **話し方スクリプト**: {script}")
                    if intent:
                        q_bullets.append(f"- **質問の狙い**: {intent}")
                    if followup:
                        q_bullets.append(f"- **役員の想定回答と切り返し**: {followup}")
                    if q_bullets:
                        lines.append("\n".join(q_bullets))

    return "\n\n".join(lines)


def extract_partial_financial_report_markdown(raw_text: str, unescape_fn: Callable[[str], str]) -> str | None:
    """財務分析JSONストリーム断片を解析し、現時点までに受信したMarkdown文字列を返します。"""
    trimmed = raw_text.lstrip()
    if not trimmed.startswith("{"):
        return None
    if '"financial_analysis"' not in trimmed and '"company_name"' not in trimmed:
        return None
    partial_data = parse_partial_json_object(trimmed, unescape_fn)
    return format_financial_report_markdown(partial_data)
