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

"""シンプルモード「志望動機検討」向けの構造化出力スキーマと決定的Markdownレンダラー。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field

from src.core.financial_report_schema import parse_partial_json_object
from src.models import ResponseFormatJsonSchema, ResponseTextConfig

ENTRY_SHEET_SCHEMA_NAME: Final[str] = "entry_sheet_motivation_report"


class EntrySheetUrgencySection(BaseModel):
    """理想と現場の壁の対比セクション。"""

    model_config = ConfigDict(extra="forbid")

    contrast_table_markdown: str
    vision_ideal: str
    frontline_friction: str


class EntrySheetWhySection(BaseModel):
    """独自資産×ボトルネックによる差別化ロジックセクション。"""

    model_config = ConfigDict(extra="forbid")

    unique_asset_x_bottleneck: str
    recommended_strength_profiles: str


class EntrySheetVocabularySection(BaseModel):
    """NGワードと有報キラーワード対比セクション。"""

    model_config = ConfigDict(extra="forbid")

    vocabulary_table_markdown: str
    ng_phrases_critique: str
    killer_terms_usage: str


class EntrySheetBlueprintsSection(BaseModel):
    """職種別設計図・400字ES完成イメージ・深掘り対策セクション。"""

    model_config = ConfigDict(extra="forbid")

    role_blueprints: str
    es_draft_400_chars: str
    interview_drill_defense: str


class EntrySheetReverseQuestionItem(BaseModel):
    """仮説検証型の逆質問1件。"""

    model_config = ConfigDict(extra="forbid")

    title: str
    spoken_script: str
    impression_created: str
    bridge_to_self_pr: str


class EntrySheetQuestionsSection(BaseModel):
    """仮説検証型の逆質問セクション（2問固定）。"""

    model_config = ConfigDict(extra="forbid")

    reverse_questions: list[EntrySheetReverseQuestionItem] = Field(min_length=2, max_length=2)


class EntrySheetMotivationReport(BaseModel):
    """シンプルモード「志望動機検討」の構造化出力ルートモデル。"""

    model_config = ConfigDict(extra="forbid")

    report_type: Literal["entry_sheet_motivation"] = "entry_sheet_motivation"
    company_name: str
    fiscal_period: str
    security_code: str
    core_business_identity: str
    assumed_candidate_context: str
    section_1_urgency_vision_vs_friction: EntrySheetUrgencySection
    section_2_why_this_company: EntrySheetWhySection
    section_3_strategic_vocabulary: EntrySheetVocabularySection
    section_4_es_blueprints: EntrySheetBlueprintsSection
    section_5_hypothesis_reverse_questions: EntrySheetQuestionsSection


def get_entry_sheet_analysis_json_schema() -> dict[str, Any]:
    """OpenAI Responses API strict Structured Outputs 準拠の JSON Schema を返します。"""
    properties: dict[str, Any] = {
        "report_type": {
            "type": "string",
            "enum": ["entry_sheet_motivation"],
            "description": "レポート種別識別子（固定値: entry_sheet_motivation）。",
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
        "core_business_identity": {
            "type": "string",
            "description": "中核事業と市場での立ち位置の簡潔な要約。",
        },
        "assumed_candidate_context": {
            "type": "string",
            "description": "想定志望職種・コースおよび強みタイプ（未記入時は主力採用職種前提）。",
        },
        "section_1_urgency_vision_vs_friction": {
            "type": "object",
            "description": "Section 1: 経営のリアルな危機感（理想 vs 現場の壁）",
            "properties": {
                "contrast_table_markdown": {
                    "type": "string",
                    "description": "中長期ビジョン（理想）・重要ボトルネック（現場の壁）・入社1〜3年目の現場像を対比するMarkdown表。",
                },
                "vision_ideal": {
                    "type": "string",
                    "description": "企業が掲げる理想・中長期ビジョンの要点（本文のみ。見出しラベルや絵文字プレフィックスは含めない）。",
                },
                "frontline_friction": {
                    "type": "string",
                    "description": "現場の泥臭い壁と、理念共感・商品ファン型NGの理由（本文のみ）。",
                },
            },
            "required": ["contrast_table_markdown", "vision_ideal", "frontline_friction"],
            "additionalProperties": False,
        },
        "section_2_why_this_company": {
            "type": "object",
            "description": "Section 2: 他社と差別化する「なぜ御社か」の中核ロジック",
            "properties": {
                "unique_asset_x_bottleneck": {
                    "type": "string",
                    "description": "独自資産 × 変革ボトルネック × 当社で解く意義の方程式と競合差別化ロジック。",
                },
                "recommended_strength_profiles": {
                    "type": "string",
                    "description": "リスク反転アプローチと、現フェーズで相性の良い学生の強みタイプ2〜3選。",
                },
            },
            "required": ["unique_asset_x_bottleneck", "recommended_strength_profiles"],
            "additionalProperties": False,
        },
        "section_3_strategic_vocabulary": {
            "type": "object",
            "description": "Section 3: 戦略ボキャブラリー（NGワード vs 有報キラーワード）",
            "properties": {
                "vocabulary_table_markdown": {
                    "type": "string",
                    "description": "NG抽象ワード2〜3個と有報発キラーワード4〜5個を対比するMarkdown表。",
                },
                "ng_phrases_critique": {
                    "type": "string",
                    "description": "落ちる就活生の抽象ワードと人事が見限る理由（本文のみ）。",
                },
                "killer_terms_usage": {
                    "type": "string",
                    "description": "有報引用・戦略的ニュアンス・自然な1文ES組み込み例（本文のみ）。",
                },
            },
            "required": ["vocabulary_table_markdown", "ng_phrases_critique", "killer_terms_usage"],
            "additionalProperties": False,
        },
        "section_4_es_blueprints": {
            "type": "object",
            "description": "Section 4: 職種別・志望動機設計図と400字骨格・深掘り対策",
            "properties": {
                "role_blueprints": {
                    "type": "string",
                    "description": "4ステップ謙虚な貢献ロジックに基づく職種トラック別の志望動機設計図。",
                },
                "es_draft_400_chars": {
                    "type": "string",
                    "description": "そのままカスタマイズできる約400字の日本語ES完成イメージ。",
                },
                "interview_drill_defense": {
                    "type": "string",
                    "description": "「なぜ競合他社ではなく当社か」「最初に引き受ける泥臭い仕事は何か」への深掘り対策。",
                },
            },
            "required": ["role_blueprints", "es_draft_400_chars", "interview_drill_defense"],
            "additionalProperties": False,
        },
        "section_5_hypothesis_reverse_questions": {
            "type": "object",
            "description": "Section 5: 志望度を印象づける仮説検証型の逆質問",
            "properties": {
                "reverse_questions": {
                    "type": "array",
                    "description": "現場実行・若手エースの共通点に切り込む仮説検証型の逆質問（2問）。",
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
                                "description": "面接でそのまま話せるスクリプト（150〜220字、課題引用→仮説→謙虚な質問）。",
                            },
                            "impression_created": {
                                "type": "string",
                                "description": "面接官に与える好印象の理由。",
                            },
                            "bridge_to_self_pr": {
                                "type": "string",
                                "description": "回答を受けた後に自己PRへ繋げる1文コメント。",
                            },
                        },
                        "required": [
                            "title",
                            "spoken_script",
                            "impression_created",
                            "bridge_to_self_pr",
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


def build_entry_sheet_analysis_text_config() -> ResponseTextConfig:
    """シンプルモード「志望動機検討」用の ResponseTextConfig を構築します。"""
    fmt = ResponseFormatJsonSchema.model_validate(
        {
            "type": "json_schema",
            "name": ENTRY_SHEET_SCHEMA_NAME,
            "strict": True,
            "schema": get_entry_sheet_analysis_json_schema(),
        }
    )
    return ResponseTextConfig(format=fmt)


def is_entry_sheet_report_dict(data: dict[str, Any]) -> bool:
    """辞書が志望動機検討の構造化レポート形式かどうかを判定します。"""
    return data.get("report_type") == "entry_sheet_motivation" or "section_1_urgency_vision_vs_friction" in data


def _as_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def format_entry_sheet_report_markdown(report: EntrySheetMotivationReport | dict[str, Any]) -> str:
    """完全またはストリーミング途中の志望動機検討構造化データを定型Markdownに整形します。"""
    data = report.model_dump() if isinstance(report, EntrySheetMotivationReport) else report
    lines: list[str] = []

    company = _as_str(data.get("company_name"))
    period = _as_str(data.get("fiscal_period"))
    if company or period:
        title_parts = [part for part in (company, period, "志望動機検討") if part]
        lines.append(f"# {' '.join(title_parts)}")

    code = _as_str(data.get("security_code"))
    core_biz = _as_str(data.get("core_business_identity"))
    context = _as_str(data.get("assumed_candidate_context"))

    meta_lines: list[str] = []
    if company or code:
        company_disp = company or "-"
        code_disp = code or "-"
        meta_lines.append(f"- **企業名・証券コード**: {company_disp}（{code_disp}）")
    if period:
        meta_lines.append(f"- **対象期**: {period}")
    if core_biz:
        meta_lines.append(f"- **中核事業**: {core_biz}")
    if context:
        meta_lines.append(f"- **想定志望職種・強み**: {context}")

    if meta_lines:
        lines.append("## 0. レポート・志望者コンテキスト")
        lines.append("\n".join(meta_lines))

    sec1 = data.get("section_1_urgency_vision_vs_friction")
    if isinstance(sec1, dict):
        tbl = _as_str(sec1.get("contrast_table_markdown"))
        ideal = _as_str(sec1.get("vision_ideal"))
        friction = _as_str(sec1.get("frontline_friction"))
        if tbl or ideal or friction:
            lines.append("## 1. 経営のリアルな危機感：理想（✨）vs 現場の壁（🔥）")
            if tbl:
                lines.append(tbl)
            if ideal:
                lines.append("### ✨ 【企業が掲げる理想・中長期ビジョン】")
                lines.append(ideal)
            if friction:
                lines.append("### 🔥 【現場で直面する泥臭い壁・リアルな課題】")
                lines.append(friction)

    sec2 = data.get("section_2_why_this_company")
    if isinstance(sec2, dict):
        formula = _as_str(sec2.get("unique_asset_x_bottleneck"))
        strengths = _as_str(sec2.get("recommended_strength_profiles"))
        if formula or strengths:
            lines.append("## 2. 他社と差別化する「なぜ御社か」の中核ロジック")
            if formula:
                lines.append("### 独自資産 × 変革ボトルネックの差別化方程式")
                lines.append(formula)
            if strengths:
                lines.append("### 相性の良い強みタイプとリスク反転アプローチ")
                lines.append(strengths)

    sec3 = data.get("section_3_strategic_vocabulary")
    if isinstance(sec3, dict):
        vtbl = _as_str(sec3.get("vocabulary_table_markdown"))
        ng_txt = _as_str(sec3.get("ng_phrases_critique"))
        killer_txt = _as_str(sec3.get("killer_terms_usage"))
        if vtbl or ng_txt or killer_txt:
            lines.append("## 3. 戦略ボキャブラリー：NGワード（⚠️）vs 有報キラーワード（🎯）")
            if vtbl:
                lines.append(vtbl)
            if ng_txt:
                lines.append("### ⚠️ 【落ちる就活生の抽象ワードとNG理由】")
                lines.append(ng_txt)
            if killer_txt:
                lines.append("### 🎯 【有報発の戦略キラーワードとES組み込み例】")
                lines.append(killer_txt)

    sec4 = data.get("section_4_es_blueprints")
    if isinstance(sec4, dict):
        blueprints = _as_str(sec4.get("role_blueprints"))
        draft = _as_str(sec4.get("es_draft_400_chars"))
        defense = _as_str(sec4.get("interview_drill_defense"))
        if blueprints or draft or defense:
            lines.append("## 4. 職種別・志望動機設計図と400字ES骨格・深掘り対策")
            if blueprints:
                lines.append("### 職種別・4ステップ志望動機設計図")
                lines.append(blueprints)
            if draft:
                lines.append("### 400字ES完成イメージ")
                lines.append(draft)
            if defense:
                lines.append("### 面接官の深掘りツッコミ対策")
                lines.append(defense)

    sec5 = data.get("section_5_hypothesis_reverse_questions")
    if isinstance(sec5, dict):
        questions = sec5.get("reverse_questions")
        has_questions = isinstance(questions, list) and any(isinstance(q, dict) and q for q in questions)
        if has_questions:
            lines.append("## 5. 志望度を印象づける仮説検証型の逆質問")
            if isinstance(questions, list):
                for idx, item in enumerate(questions, start=1):
                    if not isinstance(item, dict):
                        continue
                    q_title = _as_str(item.get("title"))
                    script = _as_str(item.get("spoken_script"))
                    impression = _as_str(item.get("impression_created"))
                    bridge = _as_str(item.get("bridge_to_self_pr"))
                    if not (q_title or script or impression or bridge):
                        continue
                    lines.append(f"### 逆質問 {idx}: {q_title}" if q_title else f"### 逆質問 {idx}")
                    q_bullets: list[str] = []
                    if script:
                        q_bullets.append(f"- **話し方スクリプト**: {script}")
                    if impression:
                        q_bullets.append(f"- **面接官に与える好印象の理由**: {impression}")
                    if bridge:
                        q_bullets.append(f"- **回答を受けた後の繋げ方**: {bridge}")
                    if q_bullets:
                        lines.append("\n".join(q_bullets))

    return "\n\n".join(lines)


def extract_partial_entry_sheet_report_markdown(raw_text: str, unescape_fn: Callable[[str], str]) -> str | None:
    """志望動機検討JSONストリーム断片を解析し、現時点までに受信したMarkdown文字列を返します。"""
    trimmed = raw_text.lstrip()
    if not trimmed.startswith("{"):
        return None
    if '"entry_sheet_motivation"' not in trimmed and '"section_1_urgency_vision_vs_friction"' not in trimmed:
        return None
    partial_data = parse_partial_json_object(trimmed, unescape_fn)
    return format_entry_sheet_report_markdown(partial_data)
