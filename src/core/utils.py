"""ユーティリティおよびリソースパス解決モジュール。

PyInstaller実行時と通常開発時のパス解決、およびテキスト正規化関数を提供します。
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import sys
from pathlib import Path
from typing import Final

from src.core.entry_sheet_report_schema import (
    extract_partial_entry_sheet_report_markdown,
    format_entry_sheet_report_markdown,
    is_entry_sheet_report_dict,
)
from src.core.financial_report_schema import (
    extract_partial_financial_report_markdown,
    format_financial_report_markdown,
    is_financial_analysis_report_dict,
)
from src.core.human_capital_report_schema import (
    extract_partial_human_capital_report_markdown,
    format_human_capital_report_markdown,
    is_human_capital_analysis_report_dict,
)

# OpenAI Vector Store (file_search) および Web検索の内部引用マーカー正規表現
# 例: turn1file2, fileciteturn2file0, 【turn1file2】, [turn1file2], 【4:0†source】
# 通常の有報引用形式（[P.45 【連結損益計算書】] 等）は安全に保持
_CITATION_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?:【[^】]*?(?:turn\d+|filecite|\d+:\d+†)[^】]*?】"
    r"|\[\s*(?:turn\d+(?:file|search)\d+|filecite[a-zA-Z0-9]*)(?:(?:\s*[,;]\s*|\s+)(?:turn\d+(?:file|search)\d+|filecite[a-zA-Z0-9]*))*\s*\]"
    r"|filecite[a-zA-Z0-9]*"
    r"|turn\d+(?:file|search)\d+)"
)


def is_frozen() -> bool:
    """PyInstaller等でパッケージ化された実行ファイル環境かどうかを判定します。"""
    return bool(getattr(sys, "frozen", False))


def is_msix_packaged() -> bool:
    """Windows の MSIX / AppX パッケージコンテナ内で実行されているかを判定します。"""
    if os.name != "nt":
        return False
    try:
        kernel32 = getattr(ctypes, "windll", None)
        if kernel32 is None:
            return False
        length = ctypes.c_uint32(0)
        result = int(kernel32.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None))
        # ERROR_SUCCESS (0) または ERROR_INSUFFICIENT_BUFFER (122) ならパッケージIDが存在する
        return result in (0, 122)
    except Exception:
        return False


def get_app_data_dir() -> Path:
    """実行環境に応じた書き込み可能なアプリケーションデータディレクトリを返します。"""
    if is_frozen():
        local_app_data = os.environ.get("LOCALAPPDATA")
        if os.name == "nt" or local_app_data:
            base = Path(local_app_data) if local_app_data else (Path.home() / "AppData" / "Local")
        elif sys.platform == "darwin":
            base = Path.home() / "Library" / "Application Support"
        else:
            xdg_data = os.environ.get("XDG_DATA_HOME")
            base = Path(xdg_data) if xdg_data else (Path.home() / ".local" / "share")
        return base / "BottiLLC" / "SyukatsuSupport"
    return Path(__file__).resolve().parent.parent.parent / "data"


def get_log_dir() -> Path:
    """実行環境に応じた書き込み可能なログディレクトリを返します。"""
    return get_app_data_dir() / "logs"


def get_api_key_storage_label() -> str:
    """UIの保存先注記に表示する、実行環境に応じたAPIキー保存先ラベルを返します。"""
    if is_frozen():
        return "本PC内のアプリ専用領域"
    return "本PC内（./data）"


def get_resource_path(relative_path: str | Path) -> Path:
    """PyInstaller実行時と通常開発時のリソース絶対パスを取得します。

    Args:
        relative_path: プロジェクトルートからの相対パス (例: "system_prompts.json")

    Returns:
        Path: 解決された絶対パス
    """
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = (Path(meipass) / relative_path).resolve()
        if candidate.exists():
            return candidate

    if is_frozen():
        exe_candidate = (Path(sys.executable).resolve().parent / relative_path).resolve()
        if exe_candidate.exists():
            return exe_candidate
        if meipass:
            return (Path(meipass) / relative_path).resolve()

    base_path = Path(__file__).resolve().parent.parent.parent
    return (base_path / relative_path).resolve()


_VS_TRAILING_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"\(([^()]+)\)$")


def extract_vector_store_id(value: str | None) -> str | None:
    """Vector Store 表示文字列（'Name (vs_...)'）または生IDから末尾のIDを厳密に抽出します。"""
    if not value:
        return None
    trimmed = value.strip()
    if not trimmed:
        return None
    match = _VS_TRAILING_ID_PATTERN.search(trimmed)
    return match.group(1) if match else trimmed


def clean_citation_markers(text: str | None) -> str | None:
    """LLMが内部的に出力した引用タグ（turn1file2, filecite 等）を正規表現で削除します。

    Args:
        text: 削除対象のテキスト (None許容)

    Returns:
        str | None: 内部引用タグが除去されたテキスト
    """
    if text is None:
        return None
    if not text:
        return ""
    return _CITATION_PATTERN.sub("", text)


_JSON_ESCAPE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r'\\(?:u([dD][89abAB][0-9a-fA-F]{2})\\u([dD][c-fC-F][0-9a-fA-F]{2})|(["\\/bfnrt]|u[0-9a-fA-F]{4}))'
)
_LONE_SURROGATE_PATTERN: Final[re.Pattern[str]] = re.compile(r"[\ud800-\udfff]")
_INCOMPLETE_UNICODE_ESCAPE_PATTERN: Final[re.Pattern[str]] = re.compile(r"(?<!\\)(?:\\\\)*\\u[0-9a-fA-F]{0,3}$")
_JSON_ESCAPE_MAP: Final[dict[str, str]] = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}


def _unescape_json_string(value: str) -> str:
    """JSON文字列のエスケープシーケンスを単一パスでアンエスケープします。"""

    def _replace(match: re.Match[str]) -> str:
        hi = match.group(1)
        lo = match.group(2)
        if hi is not None and lo is not None:
            return chr(0x10000 + ((int(hi, 16) - 0xD800) << 10) + (int(lo, 16) - 0xDC00))
        token = match.group(3)
        if token.startswith("u"):
            cp = int(token[1:], 16)
            if 0xD800 <= cp <= 0xDFFF:
                return ""
            return chr(cp)
        return _JSON_ESCAPE_MAP[token]

    return _JSON_ESCAPE_PATTERN.sub(_replace, value)


def extract_markdown_content(raw_text: str | None) -> str:
    """JSON形式の構造化出力から markdown_content を抽出し、未完了のストリーミング断片も適切に復元します。

    Args:
        raw_text: モデルからの出力文字列 (JSONまたはプレーンテキスト)

    Returns:
        str: 抽出・復元されたMarkdownテキスト
    """
    if not raw_text:
        return ""

    trimmed = raw_text.strip()

    # 1. 完全なJSONのパース
    try:
        data = json.loads(trimmed)
        if isinstance(data, dict):
            if "markdown_content" in data:
                return _LONE_SURROGATE_PATTERN.sub("", str(data["markdown_content"]))
            if is_entry_sheet_report_dict(data):
                return _LONE_SURROGATE_PATTERN.sub("", format_entry_sheet_report_markdown(data))
            if is_human_capital_analysis_report_dict(data):
                return _LONE_SURROGATE_PATTERN.sub("", format_human_capital_report_markdown(data))
            if is_financial_analysis_report_dict(data):
                return _LONE_SURROGATE_PATTERN.sub("", format_financial_report_markdown(data))
    except Exception:
        pass

    # 2. ストリーミング中の部分文字列抽出
    match = re.search(r'"markdown_content"\s*:\s*"', raw_text)
    if match:
        content_part = raw_text[match.end() :]
        # 閉じ引用符（エスケープされていない二重引用符）を探索
        end_match = re.search(r'(?<!\\)(?:\\\\)*"', content_part)
        if end_match:
            # 閉じ引用符の手前までがコンテンツ
            content_part = content_part[: end_match.end() - 1]
        else:
            trailing_backslashes = len(content_part) - len(content_part.rstrip("\\"))
            if trailing_backslashes % 2 == 1:
                # ストリーミング途中でエスケープ未完の末尾 \ のみ一時除去
                content_part = content_part[:-1]
            else:
                # ストリーミング途中で未完結の末尾 \u... エスケープを一時除去
                inc_match = _INCOMPLETE_UNICODE_ESCAPE_PATTERN.search(content_part)
                if inc_match:
                    raw_tail = inc_match.group(0)
                    backslash_prefix_len = raw_tail.rfind("\\u")
                    if backslash_prefix_len >= 0:
                        content_part = content_part[: inc_match.start() + backslash_prefix_len]

        # JSON文字列エスケープシーケンスの単一パス・アンエスケープ
        return _LONE_SURROGATE_PATTERN.sub("", _unescape_json_string(content_part))

    if trimmed.startswith("{"):
        partial_es_md = extract_partial_entry_sheet_report_markdown(raw_text, _unescape_json_string)
        if partial_es_md is not None:
            return _LONE_SURROGATE_PATTERN.sub("", partial_es_md)
        partial_hc_md = extract_partial_human_capital_report_markdown(raw_text, _unescape_json_string)
        if partial_hc_md is not None:
            return _LONE_SURROGATE_PATTERN.sub("", partial_hc_md)
        partial_md = extract_partial_financial_report_markdown(raw_text, _unescape_json_string)
        if partial_md is not None:
            return _LONE_SURROGATE_PATTERN.sub("", partial_md)
        return ""

    return _LONE_SURROGATE_PATTERN.sub("", raw_text)
