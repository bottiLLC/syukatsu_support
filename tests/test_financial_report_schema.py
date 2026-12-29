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

"""シンプルモード「財務分析」構造化出力スキーマとレンダラーの単体テスト。"""

from __future__ import annotations

import json
from typing import Any

from src.core.financial_report_schema import (
    FINANCIAL_ANALYSIS_SCHEMA_NAME,
    FinancialAnalysisReport,
    build_financial_analysis_text_config,
    format_financial_report_markdown,
    get_financial_analysis_json_schema,
)
from src.core.utils import extract_markdown_content
from src.models import ResponseRequestPayload

_UNSUPPORTED_KEYWORDS = {"allOf", "not", "if", "then", "else", "patternProperties"}


def _assert_strict_schema_node(node: dict[str, Any], path: str = "$") -> None:
    for banned in _UNSUPPORTED_KEYWORDS:
        assert banned not in node, f"Unsupported keyword '{banned}' at {path}"

    node_type = node.get("type")
    if node_type == "object":
        props = node.get("properties")
        assert isinstance(props, dict) and len(props) > 0, f"Object missing properties at {path}"
        assert node.get("additionalProperties") is False, f"additionalProperties must be False at {path}"
        required = node.get("required")
        assert isinstance(required, list), f"required must be list at {path}"
        assert set(required) == set(props.keys()), f"required must list all properties at {path}"
        for prop_name, prop_schema in props.items():
            assert isinstance(prop_schema, dict)
            _assert_strict_schema_node(prop_schema, f"{path}.{prop_name}")
    elif node_type == "array":
        items = node.get("items")
        assert isinstance(items, dict), f"Array missing items schema at {path}"
        _assert_strict_schema_node(items, f"{path}[]")


def _sample_report_dict() -> dict[str, Any]:
    return {
        "company_name": "アマノ株式会社",
        "fiscal_period": "第100期",
        "security_code": "6436",
        "fiscal_term_dates": "2024年4月1日〜2025年3月31日",
        "accounting_standard": "日本基準",
        "reporting_basis": "連結優先",
        "currency_unit": "百万円",
        "assumed_candidate_track": "研究開発",
        "section_1_business_model": {
            "summary_table_markdown": "| セグメント | 売上高 | 営業利益 |\n| --- | ---: | ---: |\n| 情報システム | 100 | 20 |",
            "surface_strengths": "安定したストック収益が利益を下支え。",
            "reality_and_risks": "主力のハード機器の成長鈍化リスク。",
        },
        "section_2_profitability": {
            "summary_table_markdown": "| 指標 | 前期 | 当期 |\n| --- | ---: | ---: |\n| 営業利益率 | 12.0% | 13.5% |",
            "surface_strengths": "価格転嫁と製品ミックス改善が寄与。",
            "reality_and_risks": "為替の追い風が剥落した際の反動減。",
        },
        "section_3_financial_stability": {
            "summary_table_markdown": "| 指標 | 値 |\n| --- | ---: |\n| 自己資本比率 | 72.0% |",
            "surface_strengths": "実質無借金で財務基盤は極めて堅牢。",
            "reality_and_risks": "現預金積み上げによる資本効率の停滞。",
        },
        "section_4_strategy_allocation": {
            "summary_table_markdown": "| 区分 | 投資額 |\n| --- | ---: |\n| 研究開発 | 50 |",
            "surface_strengths": "クラウド領域への投資を拡大。",
            "reality_and_risks": "売上規模に比した成長投資の比率がまだ限定的。",
        },
        "section_5_business_risks": {
            "surface_strengths": "サプライチェーン複線化を推進。",
            "reality_and_risks": "半導体調達制約と人材獲得競争。",
        },
        "section_6_verdict_and_questions": {
            "business_phase_and_fit": "成熟キャッシュカウの変革期。自律的に課題解決できる人材が適合。",
            "reverse_questions": [
                {
                    "title": "資本配分と新規投資の優先順位",
                    "spoken_script": "御社の第100期有報で自己資本比率72%という高い安全性を拝見しました。既存事業とクラウド投資の優先順位について伺えますでしょうか。",
                    "strategic_intent": "現金保有と成長投資のバランス確認。",
                    "expected_answer_and_followup": "段階的投資との回答を想定。現場でのKPI運用を掘り下げる。",
                },
                {
                    "title": "研究開発テーマの事業化速度",
                    "spoken_script": "研究開発投資が堅調に推移する一方で、売上構成比の転換速度が課題と捉えております。若手研究員に期待される役割をご教示ください。",
                    "strategic_intent": "R&D成果の収益化スピードを確認。",
                    "expected_answer_and_followup": "顧客起点の開発重視との回答を想定。具体的な連携事例を確認する。",
                },
            ],
        },
    }


def test_financial_analysis_json_schema_is_strict_compliant() -> None:
    """財務分析の JSON Schema が OpenAI strict Structured Outputs の全制約を満たすことを検証します。"""
    schema = get_financial_analysis_json_schema()
    assert schema["type"] == "object"
    _assert_strict_schema_node(schema)

    sec6 = schema["properties"]["section_6_verdict_and_questions"]["properties"]
    rq = sec6["reverse_questions"]
    assert rq["minItems"] == 2
    assert rq["maxItems"] == 2


def test_build_financial_analysis_text_config_and_payload_dump() -> None:
    """build_financial_analysis_text_config が有効な Responses API ペイロードにシリアライズされることを検証します。"""
    text_cfg = build_financial_analysis_text_config()
    payload = ResponseRequestPayload(model="gpt-6.2-sol", input="analyze", text=text_cfg)
    dumped = payload.model_dump(exclude_none=True, by_alias=True)

    fmt = dumped["text"]["format"]
    assert fmt["type"] == "json_schema"
    assert fmt["name"] == FINANCIAL_ANALYSIS_SCHEMA_NAME
    assert fmt["strict"] is True
    assert fmt["schema"]["type"] == "object"


def test_format_financial_report_markdown_fixed_title_and_sections() -> None:
    """完全な財務分析構造化データが指定タイトルおよび固定見出しへ整形されることを検証します。"""
    report = FinancialAnalysisReport.model_validate(_sample_report_dict())
    md = format_financial_report_markdown(report)

    assert md.startswith("# アマノ株式会社 第100期 財務分析\n")
    for heading in [
        "## 0. レポート概要",
        "## 1. ビジネスモデルとセグメントの実態",
        "## 2. 収益性と稼ぐ力の質",
        "## 3. 財務安全性と資本効率",
        "## 4. 成長戦略と資本配分の実態",
        "## 5. 事業リスクと新卒キャリアへの影響",
        "## 6. 総合評価と最終面接向け・逆質問",
        "### 💡 【表向きの強み／好材料】",
        "### ⚠️ 【実態とリスク／就活生の注意点】",
        "### 企業フェーズと向いている人材・ミスマッチ",
        "### 逆質問 1: 資本配分と新規投資の優先順位",
        "### 逆質問 2: 研究開発テーマの事業化速度",
    ]:
        assert heading in md


def test_extract_markdown_content_handles_complete_and_streaming_financial_json() -> None:
    """extract_markdown_content が財務分析の構造化JSON（完全体・ストリーミング断片）を正しく復元することを検証します。"""
    sample = _sample_report_dict()
    full_json = json.dumps(sample, ensure_ascii=False)
    full_md = extract_markdown_content(full_json)
    assert full_md.startswith("# アマノ株式会社 第100期 財務分析")
    assert "## 6. 総合評価と最終面接向け・逆質問" in full_md

    # ストリーミング途中（タイトル途中）
    partial_1 = '{"company_name": "アマノ株式会社", "fiscal_period": "第100'
    md_1 = extract_markdown_content(partial_1)
    assert md_1.startswith("# アマノ株式会社 第100 財務分析")

    # ストリーミング途中（エスケープ・Unicode・末尾未完エスケープ・逆質問途中）
    partial_2 = (
        '{"company_name": "アマノ株式会社", "fiscal_period": "第100期", '
        '"section_1_business_model": {"summary_table_markdown": "| A | B |\\n| --- | --- |\\n| \\u3042 | \\"x\\" |", '
        '"surface_strengths": "強みテスト\\'
    )
    md_2 = extract_markdown_content(partial_2)
    assert "# アマノ株式会社 第100期 財務分析" in md_2
    assert "## 1. ビジネスモデルとセグメントの実態" in md_2
    assert '| あ | "x" |' in md_2
    assert "強みテスト" in md_2

    # 逆質問配列の途中チャンクでもクラッシュしないこと
    partial_3 = (
        '{"company_name": "アマノ株式会社", "fiscal_period": "第100期", '
        '"section_6_verdict_and_questions": {"business_phase_and_fit": "変革期", '
        '"reverse_questions": [{"title": "質問A", "spoken_script": "スクリプト\\u30'
    )
    md_3 = extract_markdown_content(partial_3)
    assert "### 逆質問 1: 質問A" in md_3
    assert "スクリプト" in md_3
