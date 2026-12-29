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

"""シンプルモード「志望動機検討」構造化出力スキーマとレンダラーの単体テスト。"""

from __future__ import annotations

import json
from typing import Any

from src.core.entry_sheet_report_schema import (
    ENTRY_SHEET_SCHEMA_NAME,
    EntrySheetMotivationReport,
    build_entry_sheet_analysis_text_config,
    format_entry_sheet_report_markdown,
    get_entry_sheet_analysis_json_schema,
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


def _sample_entry_sheet_dict() -> dict[str, Any]:
    return {
        "report_type": "entry_sheet_motivation",
        "company_name": "アマノ株式会社",
        "fiscal_period": "第100期",
        "security_code": "6436",
        "core_business_identity": "就業情報システム・駐車場システムの大手メーカー。",
        "assumed_candidate_context": "法人営業 / 関係者を巻き込む調整力",
        "section_1_urgency_vision_vs_friction": {
            "contrast_table_markdown": "| 理想 | 現場の壁 | 若手の役割 |\n| --- | --- | --- |\n| クラウド化 | 既存顧客の移行抵抗 | 導入伴走 |",
            "vision_ideal": "リカーリング型ビジネスへの転換を推進。",
            "frontline_friction": "既存の買い切り顧客に対する価値説明が泥臭い課題。",
        },
        "section_2_why_this_company": {
            "unique_asset_x_bottleneck": "強固な国内導入基盤 × クラウド移行の現場摩擦。",
            "recommended_strength_profiles": "ステークホルダー調整力・仮説検証力。",
        },
        "section_3_strategic_vocabulary": {
            "vocabulary_table_markdown": "| NGワード | キラーワード |\n| --- | --- |\n| DX推進 | リカーリング比率向上 |",
            "ng_phrases_critique": "『DXで社会貢献』は他社にも転用可能なため評価されない。",
            "killer_terms_usage": "『リカーリング比率向上』を導入後の伴走営業と結びつけて記述。",
        },
        "section_4_es_blueprints": {
            "role_blueprints": "Track A（法人営業）: 既存資産への敬意→現場摩擦の自分事化→調整力の証明→3年目の貢献。",
            "es_draft_400_chars": "私は御社の強固な顧客基盤を活かし、クラウド移行の現場伴走を通じて価値を広げたいです。（約400字サンプル）",
            "interview_drill_defense": "競合との違いは国内設置台数の厚み。まずは泥臭い保守・更新提案から徹底する。",
        },
        "section_5_hypothesis_reverse_questions": {
            "reverse_questions": [
                {
                    "title": "既存顧客のクラウド移行で若手がつまずく点",
                    "spoken_script": "有報でクラウド転換の重要性を拝見しました。既存顧客への移行提案では、運用面の不安解消が鍵という仮説を持っていますが、現場で最も効く工夫をご教示いただけますか。",
                    "impression_created": "現場目線の仮説思考と謙虚な学習姿勢を示せる。",
                    "bridge_to_self_pr": "私自身も[ガクチカ経験]で相手の不安を言語化してきたので、入社後も実践したいです。",
                },
                {
                    "title": "活躍する若手営業の共通点",
                    "spoken_script": "対処すべき課題としてソリューション提案力強化が掲げられています。入社1〜3年目で成果を伸ばす若手の方に共通する行動習慣を伺えますでしょうか。",
                    "impression_created": "入社後の再現性と成長意欲の高さを印象づける。",
                    "bridge_to_self_pr": "伺った習慣は自分の[強み]とも重なるため、配属初日から泥臭く取り組みます。",
                },
            ],
        },
    }


def test_entry_sheet_json_schema_is_strict_compliant() -> None:
    """志望動機検討の JSON Schema が OpenAI strict Structured Outputs の全制約を満たすことを検証します。"""
    schema = get_entry_sheet_analysis_json_schema()
    assert schema["type"] == "object"
    assert next(iter(schema["properties"].keys())) == "report_type"
    assert schema["properties"]["report_type"]["enum"] == ["entry_sheet_motivation"]
    _assert_strict_schema_node(schema)

    rq = schema["properties"]["section_5_hypothesis_reverse_questions"]["properties"]["reverse_questions"]
    assert rq["minItems"] == 2
    assert rq["maxItems"] == 2


def test_build_entry_sheet_analysis_text_config_and_payload_dump() -> None:
    """build_entry_sheet_analysis_text_config が有効な Responses API ペイロードにシリアライズされることを検証します。"""
    text_cfg = build_entry_sheet_analysis_text_config()
    payload = ResponseRequestPayload(model="gpt-6.2-sol", input="analyze", text=text_cfg)
    dumped = payload.model_dump(exclude_none=True, by_alias=True)

    fmt = dumped["text"]["format"]
    assert fmt["type"] == "json_schema"
    assert fmt["name"] == ENTRY_SHEET_SCHEMA_NAME
    assert fmt["strict"] is True
    assert fmt["schema"]["type"] == "object"


def test_format_entry_sheet_report_markdown_fixed_title_and_sections() -> None:
    """完全な志望動機検討構造化データが指定タイトルおよび固定見出しへ整形されることを検証します。"""
    report = EntrySheetMotivationReport.model_validate(_sample_entry_sheet_dict())
    md = format_entry_sheet_report_markdown(report)

    assert md.startswith("# アマノ株式会社 第100期 志望動機検討\n")
    for heading in [
        "## 0. レポート・志望者コンテキスト",
        "## 1. 経営のリアルな危機感：理想（✨）vs 現場の壁（🔥）",
        "### ✨ 【企業が掲げる理想・中長期ビジョン】",
        "### 🔥 【現場で直面する泥臭い壁・リアルな課題】",
        "## 2. 他社と差別化する「なぜ御社か」の中核ロジック",
        "### 独自資産 × 変革ボトルネックの差別化方程式",
        "### 相性の良い強みタイプとリスク反転アプローチ",
        "## 3. 戦略ボキャブラリー：NGワード（⚠️）vs 有報キラーワード（🎯）",
        "### ⚠️ 【落ちる就活生の抽象ワードとNG理由】",
        "### 🎯 【有報発の戦略キラーワードとES組み込み例】",
        "## 4. 職種別・志望動機設計図と400字ES骨格・深掘り対策",
        "### 職種別・4ステップ志望動機設計図",
        "### 400字ES完成イメージ",
        "### 面接官の深掘りツッコミ対策",
        "## 5. 志望度を印象づける仮説検証型の逆質問",
        "### 逆質問 1: 既存顧客のクラウド移行で若手がつまずく点",
        "### 逆質問 2: 活躍する若手営業の共通点",
    ]:
        assert heading in md


def test_extract_markdown_content_handles_complete_and_streaming_entry_sheet_json() -> None:
    """extract_markdown_content が志望動機検討JSON（完全体・ストリーミング断片）を正しく復元することを検証します。"""
    sample = _sample_entry_sheet_dict()
    full_json = json.dumps(sample, ensure_ascii=False)
    full_md = extract_markdown_content(full_json)
    assert full_md.startswith("# アマノ株式会社 第100期 志望動機検討")
    assert "## 5. 志望度を印象づける仮説検証型の逆質問" in full_md

    # ストリーミング開始直後から report_type で志望動機検討と判別しタイトル表示
    partial_1 = '{"report_type": "entry_sheet_motivation", "company_name": "アマノ株式会社", "fiscal_period": "第100期'
    md_1 = extract_markdown_content(partial_1)
    assert md_1.startswith("# アマノ株式会社 第100期 志望動機検討")

    # 逆質問配列の途中チャンクでもクラッシュしないこと
    partial_2 = (
        '{"report_type": "entry_sheet_motivation", "company_name": "アマノ株式会社", "fiscal_period": "第100期", '
        '"section_5_hypothesis_reverse_questions": {"reverse_questions": '
        '[{"title": "仮説検証", "spoken_script": "質問\\u30'
    )
    md_2 = extract_markdown_content(partial_2)
    assert "### 逆質問 1: 仮説検証" in md_2
    assert "質問" in md_2
