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

"""シンプルモード「人的資本分析」構造化出力スキーマとレンダラーの単体テスト。"""

from __future__ import annotations

import json
from typing import Any

from src.core.human_capital_report_schema import (
    HUMAN_CAPITAL_SCHEMA_NAME,
    HumanCapitalAnalysisReport,
    build_human_capital_analysis_text_config,
    format_human_capital_report_markdown,
    get_human_capital_analysis_json_schema,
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


def _sample_human_capital_dict() -> dict[str, Any]:
    return {
        "report_type": "human_capital_analysis",
        "company_name": "アマノ株式会社",
        "fiscal_period": "第100期",
        "security_code": "6436",
        "entity_type": "事業会社",
        "headcount_summary": "連結 5,500名 / 提出会社単体 1,900名",
        "assumed_candidate_track": "研究開発",
        "section_1_workforce_and_salary": {
            "summary_table_markdown": "| 区分 | 人数 | 平均年間給与 |\n| --- | ---: | ---: |\n| 単体 | 1,900 | 720万円 |",
            "surface_strengths": "安定した平均勤続年数と賞与水準。",
            "reality_and_risks": "給与増減は賞与変動や年齢構成の影響を含む。",
        },
        "section_2_diversity_and_promotion": {
            "summary_table_markdown": "| 指標 | 値 |\n| --- | ---: |\n| 女性管理職比率 | 8.2% |",
            "surface_strengths": "男性育休取得率は上昇傾向。",
            "reality_and_risks": "管理職層の偏りと育休平均日数の非開示。",
        },
        "section_3_wlb_and_retention": {
            "summary_table_markdown": "| 指標 | 値 |\n| --- | ---: |\n| 月間残業時間 | 非開示（有報KPI対象外） |",
            "surface_strengths": "離職率は低水準で安定。",
            "reality_and_risks": "残業・エンゲージメントの非開示により透明性に課題。",
        },
        "section_4_human_capital_strategy": {
            "summary_table_markdown": "| 施策 | 実績 |\n| --- | ---: |\n| 研修投資額 | 非開示 |",
            "surface_strengths": "DX人材育成とリスキリングを掲げる。",
            "reality_and_risks": "一人当たり教育投資額の裏付けが乏しい。",
        },
        "section_5_culture_and_career_fit": {
            "culture_persona": "主: 🏢 年功・終身雇用型 JTC / 副: 🛋️ ホワイトぬるま湯注意型",
            "surface_strengths": "腰を据えて技術や業務を学べる環境。",
            "reality_and_risks": "20代で早期の市場価値向上を狙う層には物足りない可能性。",
        },
        "section_6_hr_reverse_questions": {
            "reverse_questions": [
                {
                    "target_audience": "OB/OG訪問・座談会向け",
                    "title": "若手の実残業と育休取得日数",
                    "spoken_script": "有報で離職率の低さを拝見し、長く働ける環境に魅力を感じました。現場での繁忙期の残業や男性育休の取得日数について教えていただけますか。",
                    "hidden_probe": "非開示のWLB実態と名ばかり育休の有無。",
                    "decoding_answer": "具体的な日数・部署差が出れば安心材料。抽象論のみなら注意。",
                },
                {
                    "target_audience": "人事・最終面接向け",
                    "title": "DX人材育成と投資優先度",
                    "spoken_script": "人材戦略でDX人材育成を掲げられていますが、有報では教育投資額の記載が見当たりませんでした。若手研究員に対する具体的な育成支援をご教示ください。",
                    "hidden_probe": "人的資本投資の本気度とKPI運用。",
                    "decoding_answer": "予算・評価連動が語られれば好材料。精神論のみなら警戒。",
                },
            ],
        },
    }


def test_human_capital_json_schema_is_strict_compliant() -> None:
    """人的資本分析の JSON Schema が OpenAI strict Structured Outputs の全制約を満たすことを検証します。"""
    schema = get_human_capital_analysis_json_schema()
    assert schema["type"] == "object"
    assert next(iter(schema["properties"].keys())) == "report_type"
    assert schema["properties"]["report_type"]["enum"] == ["human_capital_analysis"]
    _assert_strict_schema_node(schema)

    rq = schema["properties"]["section_6_hr_reverse_questions"]["properties"]["reverse_questions"]
    assert rq["minItems"] == 2
    assert rq["maxItems"] == 2


def test_build_human_capital_analysis_text_config_and_payload_dump() -> None:
    """build_human_capital_analysis_text_config が有効な Responses API ペイロードにシリアライズされることを検証します。"""
    text_cfg = build_human_capital_analysis_text_config()
    payload = ResponseRequestPayload(model="gpt-6.2-sol", input="analyze", text=text_cfg)
    dumped = payload.model_dump(exclude_none=True, by_alias=True)

    fmt = dumped["text"]["format"]
    assert fmt["type"] == "json_schema"
    assert fmt["name"] == HUMAN_CAPITAL_SCHEMA_NAME
    assert fmt["strict"] is True
    assert fmt["schema"]["type"] == "object"


def test_format_human_capital_report_markdown_fixed_title_and_sections() -> None:
    """完全な人的資本分析構造化データが指定タイトルおよび固定見出しへ整形されることを検証します。"""
    report = HumanCapitalAnalysisReport.model_validate(_sample_human_capital_dict())
    md = format_human_capital_report_markdown(report)

    assert md.startswith("# アマノ株式会社 第100期 人的資本分析\n")
    for heading in [
        "## 0. レポート概要",
        "## 1. 人員構成・非正規比率と給与の実態",
        "## 2. 多様性・インクルージョンと昇進ボトルネック",
        "## 3. 働きやすさ・定着率と組織の健全性",
        "## 4. 人的資本戦略と人材投資の本気度（ROI）",
        "## 5. 企業カルチャー診断と20代キャリアの適合性",
        "## 6. 本音を引き出す戦略的逆質問",
        "### 💡 【表向きの魅力／公式アピール】",
        "### ⚠️ 【現場の実態／就活生の注意点】",
        "### カルチャーペルソナ診断",
        "### 逆質問 1（OB/OG訪問・座談会向け）: 若手の実残業と育休取得日数",
        "### 逆質問 2（人事・最終面接向け）: DX人材育成と投資優先度",
    ]:
        assert heading in md


def test_extract_markdown_content_handles_complete_and_streaming_human_capital_json() -> None:
    """extract_markdown_content が人的資本分析JSON（完全体・ストリーミング断片）を正しく復元することを検証します。"""
    sample = _sample_human_capital_dict()
    full_json = json.dumps(sample, ensure_ascii=False)
    full_md = extract_markdown_content(full_json)
    assert full_md.startswith("# アマノ株式会社 第100期 人的資本分析")
    assert "## 6. 本音を引き出す戦略的逆質問" in full_md

    # ストリーミング開始直後（section_1 未到達でも report_type で人的資本分析と判別しタイトル表示）
    partial_1 = '{"report_type": "human_capital_analysis", "company_name": "アマノ株式会社", "fiscal_period": "第100期'
    md_1 = extract_markdown_content(partial_1)
    assert md_1.startswith("# アマノ株式会社 第100期 人的資本分析")

    # 逆質問配列の途中チャンクでもクラッシュしないこと
    partial_2 = (
        '{"report_type": "human_capital_analysis", "company_name": "アマノ株式会社", "fiscal_period": "第100期", '
        '"section_6_hr_reverse_questions": {"reverse_questions": '
        '[{"target_audience": "OB/OG訪問・座談会向け", "title": "実態確認", "spoken_script": "質問\\u30'
    )
    md_2 = extract_markdown_content(partial_2)
    assert "### 逆質問 1（OB/OG訪問・座談会向け）: 実態確認" in md_2
    assert "質問" in md_2
