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

"""DOCXエクスポート機能のユニットテストモジュール。"""

from pathlib import Path

import docx

from src.core.docx_exporter import export_markdown_to_docx


def test_export_markdown_to_docx_comprehensive(tmp_path: Path) -> None:
    """Markdownの各種要素（見出し、箇条書き、番号、太字、引用、テーブル）が正しくdocx化されることを検証します。"""
    sample_md = """# 大見出し レポート
## 中見出し セクション
### 小見出し サブセクション

これは通常の段落であり、**重要なキーワード**が含まれます。

- 箇条書きアイテム1
* 箇条書きアイテム2
・ 箇条書きアイテム3

1. 番号付きアイテム1
2. 番号付きアイテム2

> これは重要な引用ブロックです。

| 指標名 | 前期実績 | 当期実績 |
| :--- | :---: | ---: |
| 売上高 | 100億円 | 120億円 |
| 営業利益 | 10億円 | 15億円 |
"""
    output_file = tmp_path / "test_report.docx"
    result_path = export_markdown_to_docx(sample_md, output_file)

    assert result_path.exists()
    assert result_path == output_file.resolve()

    # 出力されたdocxを読み込み、構造を検証
    doc = docx.Document(str(result_path))

    # 見出しと段落テキストの確認
    texts = [p.text for p in doc.paragraphs if p.text]
    assert "大見出し レポート" in texts
    assert "中見出し セクション" in texts
    assert "小見出し サブセクション" in texts
    assert "これは通常の段落であり、重要なキーワードが含まれます。" in texts
    assert "箇条書きアイテム1" in texts
    assert "番号付きアイテム1" in texts
    assert "これは重要な引用ブロックです。" in texts

    # テーブルの検証
    assert len(doc.tables) == 1
    table = doc.tables[0]
    assert len(table.rows) == 3
    assert table.cell(0, 0).text == "指標名"
    assert table.cell(1, 0).text == "売上高"
    assert table.cell(1, 1).text == "100億円"
    assert table.cell(2, 2).text == "15億円"


def test_export_markdown_edge_cases(tmp_path: Path) -> None:
    """太字開始、不揃いなカラム数のテーブル、空行等のエッジケースを検証します。"""
    sample_md = """**先頭太字**のテキストです。

| A | B | C |
|---|---|---|
| 1 | 2 |
"""
    output_file = tmp_path / "edge_case.docx"
    result_path = export_markdown_to_docx(sample_md, output_file)
    assert result_path.exists()

    doc = docx.Document(str(result_path))
    assert len(doc.tables) == 1
    assert doc.tables[0].cell(1, 0).text == "1"
    assert doc.tables[0].cell(1, 2).text == ""


def test_export_markdown_sanitizes_xml_illegal_control_chars(tmp_path: Path) -> None:
    """XML禁止制御文字が含まれていてもクラッシュせずDOCX出力できることを検証します。"""
    sample_md = "先頭\x00テスト\x08文字列\x1b末尾\x1f"
    output_file = tmp_path / "control_chars.docx"
    result_path = export_markdown_to_docx(sample_md, output_file)
    assert result_path.exists()
    doc = docx.Document(str(result_path))
    assert doc.paragraphs[0].text == "先頭テスト文字列末尾"


def test_export_markdown_table_edge_cases_code_block_and_h5_h6(tmp_path: Path) -> None:
    """該当なし行(-)/空行/エスケープパイプ/セル内太字/単独|x|/コードブロック/H5-H6を検証します。"""
    sample_md = """##### 補足見出し5
###### 補足見出し6

| 項目 | 前期 | 当期 |
| --- | --- | --- |
| - | - | - |
| | | |
| **売上高** | A \\| B | 100 |

|絶対値|

```python
# コメントは見出しにしない
- 箇条書きにしない
| a | b |
```
"""
    output_file = tmp_path / "advanced.docx"
    result_path = export_markdown_to_docx(sample_md, output_file)
    doc = docx.Document(str(result_path))

    assert len(doc.tables) == 1
    table = doc.tables[0]
    assert len(table.rows) == 4
    assert table.cell(1, 0).text == "-"
    assert table.cell(2, 0).text == ""
    assert table.cell(3, 0).text == "売上高"
    assert table.cell(3, 0).paragraphs[0].runs[0].bold is True
    assert table.cell(3, 1).text == "A | B"

    para_texts = [p.text for p in doc.paragraphs]
    assert "補足見出し5" in para_texts
    assert "補足見出し6" in para_texts
    assert "|絶対値|" in para_texts
    assert "# コメントは見出しにしない" in para_texts


def test_export_markdown_short_table_separator_allowed_while_data_dash_preserved(tmp_path: Path) -> None:
    """2行目の短いセパレータ (| :-: | -- |) を許容しつつ、3行目以降の | - | - | データ行が保持されることを検証します。"""
    sample_md = """| 項目 | 値 |
| :-: | -- |
| - | - |
"""
    output_file = tmp_path / "short_sep.docx"
    result_path = export_markdown_to_docx(sample_md, output_file)
    doc = docx.Document(str(result_path))

    assert len(doc.tables) == 1
    table = doc.tables[0]
    assert len(table.rows) == 2
    assert table.cell(0, 0).text == "項目"
    assert table.cell(1, 0).text == "-"
    assert table.cell(1, 1).text == "-"


def test_export_markdown_sanitizes_noncharacters_and_lone_surrogates(tmp_path: Path) -> None:
    """\\ufffe / \\uffff / 単独サロゲートを含んでもクラッシュせず DOCX 出力できることを検証します。"""
    sample_md = "先頭\ufffe中間\uffff末尾\ud800ok"
    output_file = tmp_path / "illegal_unicode.docx"
    result_path = export_markdown_to_docx(sample_md, output_file)
    assert result_path.exists()
    doc = docx.Document(str(result_path))
    assert doc.paragraphs[0].text == "先頭中間末尾ok"


def test_export_markdown_empty_quote_and_horizontal_rules(tmp_path: Path) -> None:
    """空の引用行と水平線 (---, ***, ___) が記号文字列にならず適切に変換されることを検証します。"""
    sample_md = """> 1行目
>
> 2行目

---

***

___
"""
    output_file = tmp_path / "quote_hr.docx"
    result_path = export_markdown_to_docx(sample_md, output_file)
    doc = docx.Document(str(result_path))

    quote_paras = [p for p in doc.paragraphs if p.style is not None and p.style.name == "Quote"]
    assert [p.text for p in quote_paras] == ["1行目", "", "2行目"]

    all_texts = [p.text for p in doc.paragraphs]
    assert "---" not in all_texts
    assert "***" not in all_texts
    assert "___" not in all_texts


def test_export_markdown_pipeless_gfm_table_nested_lists_and_heading_east_asia_font(tmp_path: Path) -> None:
    """外枠パイプなしGFMテーブル、階層リスト（List Bullet 2 / List Number 2）、見出し東アジアフォントを検証します。"""
    from docx.oxml.ns import qn

    sample_md = """# 日本語見出し

項目 | 数値
--- | ---
売上 | 100

- 親項目
  - 子項目
1. 親番号
  1. 子番号
"""
    output_file = tmp_path / "gfm_nested.docx"
    result_path = export_markdown_to_docx(sample_md, output_file)
    doc = docx.Document(str(result_path))

    assert len(doc.tables) == 1
    assert doc.tables[0].cell(0, 0).text == "項目"
    assert doc.tables[0].cell(0, 1).text == "数値"
    assert doc.tables[0].cell(1, 0).text == "売上"
    assert doc.tables[0].cell(1, 1).text == "100"

    styles_by_text = {p.text: p.style.name for p in doc.paragraphs if p.text and p.style is not None}
    assert styles_by_text["親項目"] == "List Bullet"
    assert styles_by_text["子項目"] == "List Bullet 2"
    assert styles_by_text["親番号"] == "List Number"
    assert styles_by_text["子番号"] == "List Number 2"

    h1_rpr = doc.styles["Heading 1"]._element.get_or_add_rPr()
    h1_rfonts = h1_rpr.get_or_add_rFonts()
    assert h1_rfonts.get(qn("w:eastAsia")) == "Yu Gothic UI"


def test_parse_table_row_even_and_odd_backslashes_and_quote_font(tmp_path: Path) -> None:
    """偶数バックスラッシュ直後の | はセル区切り、奇数バックスラッシュはリテラル | となり、Quote フォントが設定されることを検証します。"""
    from docx.oxml.ns import qn

    from src.core.docx_exporter import _parse_table_row

    assert _parse_table_row(r"| a\\|b | c\|d | e\\\|f |") == [r"a\\", "b", "c|d", r"e\\|f"]

    sample_md = """| 列1 | 列2 |
| --- | --- |
| 値1\\\\|値2 |

> 引用テキスト
"""
    output_file = tmp_path / "backslash_quote.docx"
    result_path = export_markdown_to_docx(sample_md, output_file)
    doc = docx.Document(str(result_path))

    assert len(doc.tables) == 1
    assert doc.tables[0].cell(1, 0).text == "値1\\\\"
    assert doc.tables[0].cell(1, 1).text == "値2"

    quote_style = doc.styles["Quote"]
    assert quote_style.font.name == "Segoe UI"
    quote_rfonts = quote_style._element.get_or_add_rPr().get_or_add_rFonts()
    assert quote_rfonts.get(qn("w:eastAsia")) == "Yu Gothic UI"
