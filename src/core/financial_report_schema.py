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

import re
from collections.abc import Callable
from typing import Any, Final

from pydantic import BaseModel, ConfigDict, Field

from src.models import ResponseFormatJsonSchema, ResponseTextConfig

FINANCIAL_ANALYSIS_SCHEMA_NAME: Final[str] = "financial_analysis_report"

_INCOMPLETE_UNICODE_ESCAPE_RE: Final[re.Pattern[str]] = re.compile(r"(?<!\\)(?:\\\\)*\\u[0-9a-fA-F]{0,3}$")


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
    return {
        "type": "object",
        "description": section_desc,
        "properties": {
            "summary_table_markdown": {
                "type": "string",
                "description": table_desc,
            },
            "surface_strengths": {
                "type": "string",
                "description": "表向きの強み・好材料（本文のみ。見出しラベルや絵文字プレフィックスは含めない）。",
            },
            "reality_and_risks": {
                "type": "string",
                "description": "実態とリスク・就活生の注意点（本文のみ。見出しラベルや絵文字プレフィックスは含めない）。",
            },
        },
        "required": ["summary_table_markdown", "surface_strengths", "reality_and_risks"],
        "additionalProperties": False,
    }


def get_financial_analysis_json_schema() -> dict[str, Any]:
    """OpenAI Responses API strict Structured Outputs 準拠の JSON Schema を返します。"""
    properties: dict[str, Any] = {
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
    fmt = ResponseFormatJsonSchema.model_validate(
        {
            "type": "json_schema",
            "name": FINANCIAL_ANALYSIS_SCHEMA_NAME,
            "strict": True,
            "schema": get_financial_analysis_json_schema(),
        }
    )
    return ResponseTextConfig(format=fmt)


def is_financial_analysis_report_dict(data: dict[str, Any]) -> bool:
    """辞書が財務分析の構造化レポート形式かどうかを判定します。"""
    return "company_name" in data and "fiscal_period" in data and "section_1_business_model" in data


def _as_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _append_table_section(lines: list[str], heading: str, section: Any) -> None:
    if not isinstance(section, dict):
        return
    table = _as_str(section.get("summary_table_markdown"))
    strengths = _as_str(section.get("surface_strengths"))
    risks = _as_str(section.get("reality_and_risks"))
    if not (table or strengths or risks):
        return
    lines.append(heading)
    if table:
        lines.append(table)
    if strengths:
        lines.append("### 💡 【表向きの強み／好材料】")
        lines.append(strengths)
    if risks:
        lines.append("### ⚠️ 【実態とリスク／就活生の注意点】")
        lines.append(risks)


def format_financial_report_markdown(report: FinancialAnalysisReport | dict[str, Any]) -> str:
    """完全またはストリーミング途中の財務分析構造化データを定型Markdownに整形します。"""
    data = report.model_dump() if isinstance(report, FinancialAnalysisReport) else report
    lines: list[str] = []

    company = _as_str(data.get("company_name"))
    period = _as_str(data.get("fiscal_period"))
    if company or period:
        title_parts = [part for part in (company, period, "財務分析") if part]
        lines.append(f"# {' '.join(title_parts)}")

    code = _as_str(data.get("security_code"))
    term_dates = _as_str(data.get("fiscal_term_dates"))
    std = _as_str(data.get("accounting_standard"))
    basis = _as_str(data.get("reporting_basis"))
    unit = _as_str(data.get("currency_unit"))
    track = _as_str(data.get("assumed_candidate_track"))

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

    _append_table_section(lines, "## 1. ビジネスモデルとセグメントの実態", data.get("section_1_business_model"))
    _append_table_section(lines, "## 2. 収益性と稼ぐ力の質", data.get("section_2_profitability"))
    _append_table_section(lines, "## 3. 財務安全性と資本効率", data.get("section_3_financial_stability"))
    _append_table_section(lines, "## 4. 成長戦略と資本配分の実態", data.get("section_4_strategy_allocation"))

    sec5 = data.get("section_5_business_risks")
    if isinstance(sec5, dict):
        s5_strengths = _as_str(sec5.get("surface_strengths"))
        s5_risks = _as_str(sec5.get("reality_and_risks"))
        if s5_strengths or s5_risks:
            lines.append("## 5. 事業リスクと新卒キャリアへの影響")
            if s5_strengths:
                lines.append("### 💡 【表向きの強み／好材料】")
                lines.append(s5_strengths)
            if s5_risks:
                lines.append("### ⚠️ 【実態とリスク／就活生の注意点】")
                lines.append(s5_risks)

    sec6 = data.get("section_6_verdict_and_questions")
    if isinstance(sec6, dict):
        phase_fit = _as_str(sec6.get("business_phase_and_fit"))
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
                    q_title = _as_str(item.get("title"))
                    script = _as_str(item.get("spoken_script"))
                    intent = _as_str(item.get("strategic_intent"))
                    followup = _as_str(item.get("expected_answer_and_followup"))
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


class _PartialJsonParser:
    """ストリーミング途中の不完全なJSONから受信済みフィールドを安全に復元する単一パスパーサー。"""

    def __init__(self, text: str, unescape_fn: Callable[[str], str]) -> None:
        self._text = text
        self._len = len(text)
        self._pos = 0
        self._unescape = unescape_fn

    def _skip_ws(self) -> None:
        while self._pos < self._len and self._text[self._pos] in " \t\r\n":
            self._pos += 1

    def _parse_string(self) -> str:
        if self._pos >= self._len or self._text[self._pos] != '"':
            return ""
        self._pos += 1
        start = self._pos
        closed = False
        while self._pos < self._len:
            ch = self._text[self._pos]
            if ch == "\\":
                self._pos += 2
                continue
            if ch == '"':
                raw = self._text[start : self._pos]
                self._pos += 1
                closed = True
                break
            self._pos += 1
        else:
            raw = self._text[start:]

        if not closed:
            trailing_bs = len(raw) - len(raw.rstrip("\\"))
            if trailing_bs % 2 == 1:
                raw = raw[:-1]
            else:
                inc_match = _INCOMPLETE_UNICODE_ESCAPE_RE.search(raw)
                if inc_match:
                    tail = inc_match.group(0)
                    idx = tail.rfind("\\u")
                    if idx >= 0:
                        raw = raw[: inc_match.start() + idx]
        return self._unescape(raw)

    def _parse_object(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if self._pos >= self._len or self._text[self._pos] != "{":
            return result
        self._pos += 1
        while self._pos < self._len:
            self._skip_ws()
            if self._pos >= self._len:
                break
            if self._text[self._pos] == "}":
                self._pos += 1
                break
            if self._text[self._pos] != '"':
                break
            key = self._parse_string()
            self._skip_ws()
            if self._pos >= self._len or self._text[self._pos] != ":":
                break
            self._pos += 1
            self._skip_ws()
            if self._pos >= self._len:
                break
            val = self._parse_value()
            result[key] = val
            self._skip_ws()
            if self._pos < self._len and self._text[self._pos] == ",":
                self._pos += 1
                continue
            if self._pos < self._len and self._text[self._pos] == "}":
                self._pos += 1
                break
        return result

    def _parse_array(self) -> list[Any]:
        items: list[Any] = []
        if self._pos >= self._len or self._text[self._pos] != "[":
            return items
        self._pos += 1
        while self._pos < self._len:
            self._skip_ws()
            if self._pos >= self._len:
                break
            if self._text[self._pos] == "]":
                self._pos += 1
                break
            items.append(self._parse_value())
            self._skip_ws()
            if self._pos < self._len and self._text[self._pos] == ",":
                self._pos += 1
                continue
            if self._pos < self._len and self._text[self._pos] == "]":
                self._pos += 1
                break
        return items

    def _parse_value(self) -> Any:
        self._skip_ws()
        if self._pos >= self._len:
            return None
        ch = self._text[self._pos]
        if ch == '"':
            return self._parse_string()
        if ch == "{":
            return self._parse_object()
        if ch == "[":
            return self._parse_array()
        start = self._pos
        while self._pos < self._len and self._text[self._pos] not in ",}] \t\r\n":
            self._pos += 1
        return self._text[start : self._pos]

    def parse_root(self) -> dict[str, Any]:
        self._skip_ws()
        if self._pos < self._len and self._text[self._pos] == "{":
            return self._parse_object()
        return {}


def parse_partial_json_object(raw_text: str, unescape_fn: Callable[[str], str]) -> dict[str, Any]:
    """不完全なJSONオブジェクト文字列から受信済みフィールドを辞書として安全に復元します。"""
    return _PartialJsonParser(raw_text, unescape_fn).parse_root()


def extract_partial_financial_report_markdown(raw_text: str, unescape_fn: Callable[[str], str]) -> str | None:
    """財務分析JSONストリーム断片を解析し、現時点までに受信したMarkdown文字列を返します。"""
    trimmed = raw_text.lstrip()
    if not trimmed.startswith("{") or '"company_name"' not in trimmed:
        return None
    partial_data = parse_partial_json_object(trimmed, unescape_fn)
    return format_financial_report_markdown(partial_data)
