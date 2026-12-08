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

"""レポートおよびエラーログのファイル保存 I/O アダプタ。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from src.core.docx_exporter import export_markdown_to_docx
from src.core.utils import clean_citation_markers


def build_report_filename(fmt: Literal["docx", "txt"], now: datetime | None = None) -> str:
    """出力形式に応じたタイムスタンプ付きレポートファイル名を生成します。"""
    current = (now or datetime.now(UTC)).astimezone()
    timestamp = current.strftime("%Y%m%d_%H%M%S")
    return f"report_log_{timestamp}.{fmt}"


def save_report_file(content: str, output_path: Path, fmt: Literal["docx", "txt"]) -> Path:
    """レポート本文をクリーンアップし、Word (.docx) またはテキスト (.txt) として保存します。"""
    cleaned_export = clean_citation_markers(content.strip()) or ""
    if fmt == "docx":
        return export_markdown_to_docx(cleaned_export, output_path)
    output_path.write_text(cleaned_export, encoding="utf-8")
    return output_path


def save_error_log_file(title: str, message: str, output_path: Path, now: datetime | None = None) -> Path:
    """エラーダイアログの内容をタイムスタンプ付きUTF-8テキストファイルとして保存します。"""
    now_str = (now or datetime.now(UTC)).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    output_path.write_text(f"[{now_str}] {title}\n{message}", encoding="utf-8")
    return output_path
