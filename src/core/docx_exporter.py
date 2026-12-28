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

"""MarkdownテキストをMicrosoft Word (.docx) 文書へ変換・エクスポートするモジュール。

見出し (H1-H4)、箇条書き、番号付きリスト、強調（太字）、引用、テーブル、
および通常段落を解析し、Word文書スタイルへマッピングして保存します。
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Any, Final

import docx
from docx.document import Document as DocxDocument
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor
from docx.text.paragraph import Paragraph

_HEADING_PATTERN: Final[re.Pattern[str]] = re.compile(r"^(#{1,6})\s+(.+)$")
_BULLET_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[-*・]\s+(.+)$")
_NUMBERED_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d+[.)]\s+(.+)$")
_QUOTE_PATTERN: Final[re.Pattern[str]] = re.compile(r"^>\s*(.*)$")
_HR_PATTERN: Final[re.Pattern[str]] = re.compile(r"^(?:(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,})$")
_BOLD_SPLIT_PATTERN: Final[re.Pattern[str]] = re.compile(r"(\*\*.*?\*\*)")
_UNESCAPED_PIPE_PATTERN: Final[re.Pattern[str]] = re.compile(r"(?<!\\)(?:\\\\)*\|")
_SEP_CELL_PATTERN: Final[re.Pattern[str]] = re.compile(r"^:?-{1,}:?$")


def _add_formatted_runs(paragraph: Paragraph, text: str) -> None:
    """段落に対してインライン装飾（太字）を解析してRunを追加します。

    Args:
        paragraph: 対象のWord段落オブジェクト
        text: 装飾を含むテキスト文字列
    """
    parts = _BOLD_SPLIT_PATTERN.split(text)
    for part in parts:
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) >= 4:
            run = paragraph.add_run(part[2:-2])
            run.bold = True
        else:
            paragraph.add_run(part)


def _parse_table_row(line: str) -> list[str]:
    """Markdownテーブルの行文字列をエスケープ考慮でセル単位のリストに分割します。"""
    trimmed = line.strip()
    if trimmed.startswith("|"):
        trimmed = trimmed[1:]
    if trimmed.endswith("|"):
        prefix = trimmed[:-1]
        trailing_bs = len(prefix) - len(prefix.rstrip("\\"))
        if trailing_bs % 2 == 0:
            trimmed = prefix
    cells: list[str] = []
    buf: list[str] = []
    backslashes = 0
    for ch in trimmed:
        if ch == "\\":
            backslashes += 1
            buf.append(ch)
        elif ch == "|":
            if backslashes % 2 == 1:
                buf.pop()
                buf.append("|")
            else:
                cells.append("".join(buf).strip())
                buf = []
            backslashes = 0
        else:
            backslashes = 0
            buf.append(ch)
    cells.append("".join(buf).strip())
    return cells


def _is_table_separator(line: str) -> bool:
    """Markdownテーブルの区切り行（|---|---| や --- | --- 等）であるかを厳格に判定します。"""
    stripped = line.strip()
    if "|" not in stripped:
        return False
    cells = _parse_table_row(stripped)
    return len(cells) > 0 and all(bool(_SEP_CELL_PATTERN.fullmatch(cell)) for cell in cells)


def _apply_style_font(
    style: Any,
    latin_font: str,
    east_asia_font: str,
    color: RGBColor,
    size: Pt | None = None,
) -> None:
    """Wordスタイルに欧文・東アジアフォントおよび文字色を設定します。"""
    style.font.name = latin_font
    if size is not None:
        style.font.size = size
    style.font.color.rgb = color
    rpr = style._element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    rfonts.set(qn("w:eastAsia"), east_asia_font)


def _render_table(doc: DocxDocument, table_lines: list[str]) -> None:
    """Markdownテーブル行のリストをWordテーブルとしてドキュメントに挿入します。"""
    if len(table_lines) < 2 or not _is_table_separator(table_lines[1]):
        for line in table_lines:
            p = doc.add_paragraph()
            _add_formatted_runs(p, line)
        return

    rows_data = [_parse_table_row(line) for idx, line in enumerate(table_lines) if idx != 1]

    if not rows_data:
        return

    max_cols = max(len(row) for row in rows_data)
    table = doc.add_table(rows=len(rows_data), cols=max_cols)
    table.style = "Table Grid"

    for r_idx, row in enumerate(rows_data):
        for c_idx in range(max_cols):
            cell_text = row[c_idx] if c_idx < len(row) else ""
            cell = table.cell(r_idx, c_idx)
            p = cell.paragraphs[0]
            p.clear()
            _add_formatted_runs(p, cell_text)
            # ヘッダー行は太字に設定
            if r_idx == 0:
                for run in p.runs:
                    run.bold = True

    # テーブルの後に空行を追加
    doc.add_paragraph()


_XML_ILLEGAL_CHARS_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\ufffe\uffff]"
)


def _sanitize_xml_text(text: str) -> str:
    """XML 1.0 で禁止されている制御文字を除去します。"""
    return _XML_ILLEGAL_CHARS_PATTERN.sub("", text)


def export_markdown_to_docx(markdown_text: str, output_path: str | Path) -> Path:
    """Markdown形式のテキストをWord (.docx) ファイルとして出力します。

    Args:
        markdown_text: Markdown形式のレポートテキスト
        output_path: 出力先ファイルパス

    Returns:
        Path: 出力されたdocxファイルの絶対パス
    """
    target_path = Path(output_path).resolve()
    target_path.parent.mkdir(parents=True, exist_ok=True)

    doc = docx.Document()

    _apply_style_font(doc.styles["Normal"], "Segoe UI", "Yu Gothic UI", RGBColor(0x2C, 0x3E, 0x50), Pt(10.5))
    for lvl in range(1, 7):
        _apply_style_font(doc.styles[f"Heading {lvl}"], "Segoe UI", "Yu Gothic UI", RGBColor(0x1B, 0x36, 0x5D))
    if "Quote" in doc.styles:
        _apply_style_font(doc.styles["Quote"], "Segoe UI", "Yu Gothic UI", RGBColor(0x2C, 0x3E, 0x50))

    lines = _sanitize_xml_text(markdown_text).splitlines()
    table_buffer: list[str] = []
    in_code_block = False

    def flush_table() -> None:
        if table_buffer:
            _render_table(doc, table_buffer)
            table_buffer.clear()

    for idx, line in enumerate(lines):
        expanded = line.expandtabs(4)
        leading_spaces = len(expanded) - len(expanded.lstrip(" "))
        nest_level = min(leading_spaces // 2, 2)
        stripped = line.strip()

        if stripped.startswith("```"):
            flush_table()
            in_code_block = not in_code_block
            continue

        if in_code_block:
            code_p = doc.add_paragraph()
            code_run = code_p.add_run(line)
            code_run.font.name = "Consolas"
            code_run.font.size = Pt(9.5)
            continue

        # テーブル行の判定（両端パイプ形式 + 外枠パイプ省略GFM形式）
        is_piped_row = stripped.startswith("|") and stripped.endswith("|")
        has_unescaped_pipe = bool(_UNESCAPED_PIPE_PATTERN.search(stripped))
        is_pipeless_table_start = (
            not table_buffer
            and has_unescaped_pipe
            and idx + 1 < len(lines)
            and not lines[idx + 1].strip().startswith("```")
            and _is_table_separator(lines[idx + 1])
        )
        is_table_continuation = (
            bool(table_buffer)
            and bool(stripped)
            and has_unescaped_pipe
            and not _HEADING_PATTERN.match(stripped)
            and not _HR_PATTERN.match(stripped)
            and not _QUOTE_PATTERN.match(stripped)
        )

        if is_piped_row or is_pipeless_table_start or is_table_continuation:
            table_buffer.append(stripped)
            continue

        flush_table()

        if not stripped:
            continue

        heading_match = _HEADING_PATTERN.match(stripped)
        if heading_match:
            hashes, heading_text = heading_match.groups()
            level = min(len(hashes), 6)
            p = doc.add_heading(level=level)
            _add_formatted_runs(p, heading_text)
            continue

        if _HR_PATTERN.match(stripped):
            doc.add_paragraph()
            continue

        bullet_match = _BULLET_PATTERN.match(stripped)
        if bullet_match:
            bullet_text = bullet_match.group(1)
            bullet_style = "List Bullet" if nest_level == 0 else f"List Bullet {nest_level + 1}"
            p = doc.add_paragraph(style=bullet_style)
            _add_formatted_runs(p, bullet_text)
            continue

        numbered_match = _NUMBERED_PATTERN.match(stripped)
        if numbered_match:
            numbered_text = numbered_match.group(1)
            num_style = "List Number" if nest_level == 0 else f"List Number {nest_level + 1}"
            p = doc.add_paragraph(style=num_style)
            _add_formatted_runs(p, numbered_text)
            continue

        quote_match = _QUOTE_PATTERN.match(stripped)
        if quote_match:
            quote_text = quote_match.group(1)
            p = doc.add_paragraph(style="Quote")
            if quote_text:
                _add_formatted_runs(p, quote_text)
            continue

        p = doc.add_paragraph()
        _add_formatted_runs(p, stripped)

    flush_table()

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=target_path.parent,
            prefix=f".{target_path.stem}_",
            suffix=".docx.tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
        doc.save(str(tmp_path))
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise
    return target_path
