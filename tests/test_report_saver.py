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

"""レポート・エラーログ保存アダプタの単体テスト。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import docx
import pytest

from src.ui.report_saver import build_report_filename, save_error_log_file, save_report_file


def test_build_report_filename_uses_timestamp_and_extension() -> None:
    """指定日時と出力形式に応じたファイル名が生成されることを検証します。"""
    fixed_dt = datetime(2026, 5, 1, 9, 30, 15, tzinfo=UTC)
    name = build_report_filename("docx", now=fixed_dt)
    assert name.startswith("report_log_")
    assert name.endswith(".docx")


def test_save_report_file_txt_cleans_citations(tmp_path: Path) -> None:
    """テキスト出力時に内部引用マーカーが除去されてUTF-8で保存されることを検証します。"""
    out = tmp_path / "report.txt"
    save_report_file("売上高は増加[turn1file0]しています。", out, "txt")
    assert out.exists()
    assert out.read_text(encoding="utf-8") == "売上高は増加しています。"


def test_save_report_file_docx_creates_valid_word_document(tmp_path: Path) -> None:
    """Word出力時に有効な .docx ファイルが生成されることを検証します。"""
    out = tmp_path / "report.docx"
    save_report_file("# 分析結果\n\n財務状況は堅調です。", out, "docx")
    assert out.exists()
    doc = docx.Document(str(out))
    texts = [p.text for p in doc.paragraphs]
    assert "分析結果" in texts
    assert "財務状況は堅調です。" in texts


def test_save_error_log_file_writes_timestamped_message(tmp_path: Path) -> None:
    """エラーログがタイムスタンプ付きで保存されることを検証します。"""
    out = tmp_path / "error.txt"
    fixed_dt = datetime(2026, 5, 1, 9, 30, 15, tzinfo=UTC)
    save_error_log_file("APIエラー", "認証に失敗しました。", out, now=fixed_dt)
    content = out.read_text(encoding="utf-8")
    assert "APIエラー" in content
    assert "認証に失敗しました。" in content


def test_save_report_and_error_log_create_parent_dirs_and_cleanup_tmp_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """親ディレクトリ自動作成と、書き込み置換失敗時の既存ファイル保護・一時ファイル削除を検証します。"""
    nested_txt = tmp_path / "deep" / "dir" / "report.txt"
    save_report_file("本文テスト", nested_txt, "txt")
    assert nested_txt.read_text(encoding="utf-8") == "本文テスト"

    nested_err = tmp_path / "err" / "dir" / "error.txt"
    save_error_log_file("タイトル", "詳細", nested_err)
    assert nested_err.exists()

    def fail_replace(_src: object, _dst: object) -> None:
        raise PermissionError("locked")

    monkeypatch.setattr("src.ui.report_saver.os.replace", fail_replace)
    with pytest.raises(PermissionError):
        save_report_file("上書き失敗", nested_txt, "txt")

    assert nested_txt.read_text(encoding="utf-8") == "本文テスト"
    assert list(nested_txt.parent.glob("*.tmp")) == []
