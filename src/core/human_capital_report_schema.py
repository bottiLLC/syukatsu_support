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

"""シンプルモード「人的資本分析」向けの構造化出力スキーマと決定的Markdownレンダラー。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.core.financial_report_schema import parse_partial_json_object
from src.models import ResponseFormatJsonSchema, ResponseTextConfig

HUMAN_CAPITAL_SCHEMA_NAME: Final[str] = "human_capital_analysis_report"


class HumanCapitalTableSection(BaseModel):
    """コンパクト表・公式アピール・現場の実態を持つ人的資本分析セクション。"""

    model_config = ConfigDict(extra="forbid")

    summary_table_markdown: str
    surface_strengths: str
    reality_and_risks: str


class HumanCapitalCultureSection(BaseModel):
    """企業カルチャー診断および20代キャリア適合性セクション。"""

    model_config = ConfigDict(extra="forbid")

    culture_persona: str
    surface_strengths: str
    reality_and_risks: str


class HumanCapitalReverseQuestionItem(BaseModel):
    """本音を引き出す戦略的逆質問1件。"""

    model_config = ConfigDict(extra="forbid")

    target_audience: str
    title: str
    spoken_script: str
    hidden_probe: str
    decoding_answer: str


class HumanCapitalQuestionsSection(BaseModel):
    """戦略的逆質問セクション（2問固定）。"""

    model_config = ConfigDict(extra="forbid")

    reverse_questions: list[HumanCapitalReverseQuestionItem] = Field(min_length=2, max_length=2)


class HumanCapitalAnalysisReport(BaseModel):
    """シンプルモード「人的資本分析」の構造化出力ルートモデル。"""

    model_config = ConfigDict(extra="forbid")

    report_type: Literal["human_capital_analysis"] = "human_capital_analysis"
    company_name: str
    fiscal_period: str
    security_code: str
    entity_type: str
    headcount_summary: str
    assumed_candidate_track: str
    section_1_workforce_and_salary: HumanCapitalTableSection
    section_2_diversity_and_promotion: HumanCapitalTableSection
    section_3_wlb_and_retention: HumanCapitalTableSection
    section_4_human_capital_strategy: HumanCapitalTableSection
    section_5_culture_and_career_fit: HumanCapitalCultureSection
    section_6_hr_reverse_questions: HumanCapitalQuestionsSection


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
                "description": "表向きの魅力・公式アピール（本文のみ。見出しラベルや絵文字プレフィックスは含めない）。",
            },
            "reality_and_risks": {
                "type": "string",
                "description": "現場の実態・就活生の注意点（本文のみ。見出しラベルや絵文字プレフィックスは含めない）。",
            },
        },
        "required": ["summary_table_markdown", "surface_strengths", "reality_and_risks"],
        "additionalProperties": False,
    }


def get_human_capital_analysis_json_schema() -> dict[str, Any]:
    """OpenAI Responses API strict Structured Outputs 準拠の JSON Schema を返します。"""
    properties: dict[str, Any] = {
        "report_type": {
            "type": "string",
            "enum": ["human_capital_analysis"],
            "description": "レポート種別識別子（固定値: human_capital_analysis）。",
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
        "entity_type": {
            "type": "string",
            "description": "企業形態（例: 事業会社 / 持株会社（ホールディングス））。",
        },
        "headcount_summary": {
            "type": "string",
            "description": "連結・提出会社単体（および最大人員会社）の従業員数サマリー。",
        },
        "assumed_candidate_track": {
            "type": "string",
            "description": "想定志望職種・重視する軸（未記入時は新卒総合職前提）。",
        },
        "section_1_workforce_and_salary": _table_section_schema(
            "Section 1: 人員構成・非正規比率と給与の実態",
            "連結・提出会社単体（最大人員会社があれば含む）の従業員数・臨時雇用・平均年齢・勤続年数・年間給与・前年差のMarkdown表。",
        ),
        "section_2_diversity_and_promotion": _table_section_schema(
            "Section 2: 多様性・インクルージョンと昇進ボトルネック",
            "女性管理職比率・男性育休取得率（および日数）・男女賃金差異・中途採用比率のMarkdown表（非開示項目は明記）。",
        ),
        "section_3_wlb_and_retention": _table_section_schema(
            "Section 3: 働きやすさ・定着率と組織の健全性",
            "有給取得率・月間残業時間・離職率・エンゲージメントスコア・労働安全衛生指標のMarkdown表（非開示項目は「非開示（有報KPI対象外）」と明記）。",
        ),
        "section_4_human_capital_strategy": _table_section_schema(
            "Section 4: 人的資本戦略と人材投資の本気度（ROI）",
            "人材ポートフォリオ目標・教育研修時間/投資額・社内公募/FA制度実績・専門職報酬等のMarkdown表（非開示項目は明記）。",
        ),
        "section_5_culture_and_career_fit": {
            "type": "object",
            "description": "Section 5: 企業カルチャー診断と20代キャリアの適合性",
            "properties": {
                "culture_persona": {
                    "type": "string",
                    "description": "主・副カルチャーペルソナ分類（JTC / ホワイトぬるま湯 / 自律・モダン / 実力主義・高負荷）と根拠。",
                },
                "surface_strengths": {
                    "type": "string",
                    "description": "このカルチャーが合う人材・表向きの魅力（本文のみ）。",
                },
                "reality_and_risks": {
                    "type": "string",
                    "description": "入社後5年以内にミスマッチや停滞を感じやすい人材・注意点（本文のみ）。",
                },
            },
            "required": ["culture_persona", "surface_strengths", "reality_and_risks"],
            "additionalProperties": False,
        },
        "section_6_hr_reverse_questions": {
            "type": "object",
            "description": "Section 6: 本音を引き出す戦略的逆質問",
            "properties": {
                "reverse_questions": {
                    "type": "array",
                    "description": "OB/OG訪問向け（Question A）と人事・最終面接向け（Question B）の2問。",
                    "minItems": 2,
                    "maxItems": 2,
                    "items": {
                        "type": "object",
                        "properties": {
                            "target_audience": {
                                "type": "string",
                                "description": "対象場面（例: OB/OG訪問・座談会向け / 人事・最終面接向け）。",
                            },
                            "title": {
                                "type": "string",
                                "description": "逆質問の論点を表す簡潔な見出し。",
                            },
                            "spoken_script": {
                                "type": "string",
                                "description": "面接・面談でそのまま話せるスクリプト（150〜220字、前向き・謙虚・有報データに基づく）。",
                            },
                            "hidden_probe": {
                                "type": "string",
                                "description": "質問の裏の狙い（どのリスクや非開示実態を探るか）。",
                            },
                            "decoding_answer": {
                                "type": "string",
                                "description": "回答の見極め基準（安心材料になる回答 vs 警戒すべき回答）。",
                            },
                        },
                        "required": [
                            "target_audience",
                            "title",
                            "spoken_script",
                            "hidden_probe",
                            "decoding_answer",
                        ],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["reverse_questions"],
            "additionalProperties": False,
        },
    }
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties.keys()),
        "additionalProperties": False,
    }


def build_human_capital_analysis_text_config() -> ResponseTextConfig:
    """シンプルモード「人的資本分析」用の ResponseTextConfig を構築します。"""
    fmt = ResponseFormatJsonSchema.model_validate(
        {
            "type": "json_schema",
            "name": HUMAN_CAPITAL_SCHEMA_NAME,
            "strict": True,
            "schema": get_human_capital_analysis_json_schema(),
        }
    )
    return ResponseTextConfig(format=fmt)


def is_human_capital_analysis_report_dict(data: dict[str, Any]) -> bool:
    """辞書が人的資本分析の構造化レポート形式かどうかを判定します。"""
    return data.get("report_type") == "human_capital_analysis" or "section_1_workforce_and_salary" in data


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
        lines.append("### 💡 【表向きの魅力／公式アピール】")
        lines.append(strengths)
    if risks:
        lines.append("### ⚠️ 【現場の実態／就活生の注意点】")
        lines.append(risks)


def format_human_capital_report_markdown(report: HumanCapitalAnalysisReport | dict[str, Any]) -> str:
    """完全またはストリーミング途中の人的資本分析構造化データを定型Markdownに整形します。"""
    data = report.model_dump() if isinstance(report, HumanCapitalAnalysisReport) else report
    lines: list[str] = []

    company = _as_str(data.get("company_name"))
    period = _as_str(data.get("fiscal_period"))
    if company or period:
        title_parts = [part for part in (company, period, "人的資本分析") if part]
        lines.append(f"# {' '.join(title_parts)}")

    code = _as_str(data.get("security_code"))
    entity_type = _as_str(data.get("entity_type"))
    headcount = _as_str(data.get("headcount_summary"))
    track = _as_str(data.get("assumed_candidate_track"))

    meta_lines: list[str] = []
    if company or code:
        company_disp = company or "-"
        code_disp = code or "-"
        meta_lines.append(f"- **企業名・証券コード**: {company_disp}（{code_disp}）")
    if period:
        meta_lines.append(f"- **対象期**: {period}")
    if entity_type:
        meta_lines.append(f"- **企業形態**: {entity_type}")
    if headcount:
        meta_lines.append(f"- **従業員数サマリー**: {headcount}")
    if track:
        meta_lines.append(f"- **想定志望職種・重視する軸**: {track}")

    if meta_lines:
        lines.append("## 0. レポート概要")
        lines.append("\n".join(meta_lines))

    _append_table_section(
        lines,
        "## 1. 人員構成・非正規比率と給与の実態",
        data.get("section_1_workforce_and_salary"),
    )
    _append_table_section(
        lines,
        "## 2. 多様性・インクルージョンと昇進ボトルネック",
        data.get("section_2_diversity_and_promotion"),
    )
    _append_table_section(
        lines,
        "## 3. 働きやすさ・定着率と組織の健全性",
        data.get("section_3_wlb_and_retention"),
    )
    _append_table_section(
        lines,
        "## 4. 人的資本戦略と人材投資の本気度（ROI）",
        data.get("section_4_human_capital_strategy"),
    )

    sec5 = data.get("section_5_culture_and_career_fit")
    if isinstance(sec5, dict):
        persona = _as_str(sec5.get("culture_persona"))
        s5_strengths = _as_str(sec5.get("surface_strengths"))
        s5_risks = _as_str(sec5.get("reality_and_risks"))
        if persona or s5_strengths or s5_risks:
            lines.append("## 5. 企業カルチャー診断と20代キャリアの適合性")
            if persona:
                lines.append("### カルチャーペルソナ診断")
                lines.append(persona)
            if s5_strengths:
                lines.append("### 💡 【表向きの魅力／公式アピール】")
                lines.append(s5_strengths)
            if s5_risks:
                lines.append("### ⚠️ 【現場の実態／就活生の注意点】")
                lines.append(s5_risks)

    sec6 = data.get("section_6_hr_reverse_questions")
    if isinstance(sec6, dict):
        questions = sec6.get("reverse_questions")
        has_questions = isinstance(questions, list) and any(isinstance(q, dict) and q for q in questions)
        if has_questions:
            lines.append("## 6. 本音を引き出す戦略的逆質問")
            if isinstance(questions, list):
                for idx, item in enumerate(questions, start=1):
                    if not isinstance(item, dict):
                        continue
                    audience = _as_str(item.get("target_audience"))
                    q_title = _as_str(item.get("title"))
                    script = _as_str(item.get("spoken_script"))
                    probe = _as_str(item.get("hidden_probe"))
                    decoding = _as_str(item.get("decoding_answer"))
                    if not (audience or q_title or script or probe or decoding):
                        continue
                    heading = f"### 逆質問 {idx}"
                    if audience:
                        heading = f"{heading}（{audience}）"
                    if q_title:
                        heading = f"{heading}: {q_title}"
                    lines.append(heading)
                    q_bullets: list[str] = []
                    if script:
                        q_bullets.append(f"- **話し方スクリプト**: {script}")
                    if probe:
                        q_bullets.append(f"- **質問の裏の狙い**: {probe}")
                    if decoding:
                        q_bullets.append(f"- **回答の見極め基準**: {decoding}")
                    if q_bullets:
                        lines.append("\n".join(q_bullets))

    return "\n\n".join(lines)


def extract_partial_human_capital_report_markdown(raw_text: str, unescape_fn: Callable[[str], str]) -> str | None:
    """人的資本分析JSONストリーム断片を解析し、現時点までに受信したMarkdown文字列を返します。"""
    trimmed = raw_text.lstrip()
    if not trimmed.startswith("{"):
        return None
    if '"human_capital_analysis"' not in trimmed and '"section_1_workforce_and_salary"' not in trimmed:
        return None
    partial_data = parse_partial_json_object(trimmed, unescape_fn)
    return format_human_capital_report_markdown(partial_data)
