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

import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from src.core.docx_exporter import export_markdown_to_docx
from src.core.utils import clean_citation_markers


def _write_text_atomic(text: str, output_path: Path) -> Path:
    """親ディレクトリを自動作成し、一時ファイル経由で UTF-8 テキストをアトミックに保存します。"""
    target = Path(output_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target.parent,
            prefix=f".{target.stem}_",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            tmp_file.write(text)
        os.replace(tmp_path, target)
    except Exception:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise
    return target


def build_report_filename(fmt: Literal["docx", "txt"], now: datetime | None = None) -> str:
    """出力形式に応じたタイムスタンプ付きレポートファイル名を生成します。"""
    current = (now or datetime.now(UTC)).astimezone()
    timestamp = current.strftime("%Y%m%d_%H%M%S")
    return f"report_log_{timestamp}.{fmt}"


def save_report_file(content: str, output_path: Path, fmt: Literal["docx", "txt"]) -> Path:
    """レポート本文をクリーンアップし、Word (.docx) またはテキスト (.txt) としてアトミックに保存します。"""
    cleaned_export = clean_citation_markers(content.strip()) or ""
    if fmt == "docx":
        return export_markdown_to_docx(cleaned_export, output_path)
    return _write_text_atomic(cleaned_export, output_path)


def save_error_log_file(title: str, message: str, output_path: Path, now: datetime | None = None) -> Path:
    """エラーダイアログの内容をタイムスタンプ付きUTF-8テキストファイルとしてアトミックに保存します。"""
    now_str = (now or datetime.now(UTC)).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    return _write_text_atomic(f"[{now_str}] {title}\n{message}", output_path)
