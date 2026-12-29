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

"""構造化レポート（シンプルモード）共通のスキーマ構築・整形・部分JSON復元基盤。"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from src.models import ResponseFormatJsonSchema, ResponseTextConfig

_INCOMPLETE_UNICODE_ESCAPE_RE: Final[re.Pattern[str]] = re.compile(r"(?<!\\)(?:\\\\)*\\u[0-9a-fA-F]{0,3}$")


@dataclass(frozen=True)
class StructuredReportSpec:
    """シンプルモードの構造化レポート1種別分のディスパッチ仕様。"""

    mode_name: str
    report_type: str
    build_prompt: Callable[[str, str | None], str]
    build_text_config: Callable[[], ResponseTextConfig]
    matches_dict: Callable[[dict[str, Any]], bool]
    format_markdown: Callable[[dict[str, Any]], str]
    extract_partial_markdown: Callable[[str, Callable[[str], str]], str | None]


def as_clean_str(value: Any) -> str:
    """文字列値を前後空白除去して返し、非文字列は空文字を返します。"""
    return value.strip() if isinstance(value, str) else ""


def build_strict_text_config(schema_name: str, schema: dict[str, Any]) -> ResponseTextConfig:
    """strict Structured Outputs 用の ResponseTextConfig を構築します。"""
    fmt = ResponseFormatJsonSchema.model_validate(
        {
            "type": "json_schema",
            "name": schema_name,
            "strict": True,
            "schema": schema,
        }
    )
    return ResponseTextConfig(format=fmt)


def build_table_section_schema(
    *,
    section_desc: str,
    table_desc: str,
    strengths_desc: str,
    risks_desc: str,
) -> dict[str, Any]:
    """表・強み・リスクの3要素を持つ strict JSON Schema オブジェクトを生成します。"""
    return {
        "type": "object",
        "description": section_desc,
        "properties": {
            "summary_table_markdown": {
                "type": "string",
                "description": table_desc,
            },
            "surface_strengths": {
                "type": "string",
                "description": strengths_desc,
            },
            "reality_and_risks": {
                "type": "string",
                "description": risks_desc,
            },
        },
        "required": ["summary_table_markdown", "surface_strengths", "reality_and_risks"],
        "additionalProperties": False,
    }


def append_table_section(
    lines: list[str],
    *,
    heading: str,
    section: Any,
    strengths_heading: str,
    risks_heading: str,
) -> None:
    """表・強み・リスク構造のセクションをMarkdown行リストへ追記します。"""
    if not isinstance(section, dict):
        return
    table = as_clean_str(section.get("summary_table_markdown"))
    strengths = as_clean_str(section.get("surface_strengths"))
    risks = as_clean_str(section.get("reality_and_risks"))
    if not (table or strengths or risks):
        return
    lines.append(heading)
    if table:
        lines.append(table)
    if strengths:
        lines.append(strengths_heading)
        lines.append(strengths)
    if risks:
        lines.append(risks_heading)
        lines.append(risks)


class _PartialJsonParser:
    """ストリーミング途中の不完全なJSONから受信済みフィールドを安全に復元する単一パスパーサー。"""

    def __init__(self, text: str, unescape_fn: Callable[[str], str]) -> None:
        self._text = text
        self._len = len(text)
        self._pos = 0
        self._unescape = unescape_fn

    def _skip_ws(self) -> None:
        while self._pos < self._len and self._text[self._pos] in " \t\r\n":
            self._pos += 1

    def _parse_string(self) -> str:
        if self._pos >= self._len or self._text[self._pos] != '"':
            return ""
        self._pos += 1
        start = self._pos
        closed = False
        while self._pos < self._len:
            ch = self._text[self._pos]
            if ch == "\\":
                self._pos += 2
                continue
            if ch == '"':
                raw = self._text[start : self._pos]
                self._pos += 1
                closed = True
                break
            self._pos += 1
        else:
            raw = self._text[start:]

        if not closed:
            trailing_bs = len(raw) - len(raw.rstrip("\\"))
            if trailing_bs % 2 == 1:
                raw = raw[:-1]
            else:
                inc_match = _INCOMPLETE_UNICODE_ESCAPE_RE.search(raw)
                if inc_match:
                    tail = inc_match.group(0)
                    idx = tail.rfind("\\u")
                    if idx >= 0:
                        raw = raw[: inc_match.start() + idx]
        return self._unescape(raw)

    def _parse_object(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if self._pos >= self._len or self._text[self._pos] != "{":
            return result
        self._pos += 1
        while self._pos < self._len:
            self._skip_ws()
            if self._pos >= self._len:
                break
            if self._text[self._pos] == "}":
                self._pos += 1
                break
            if self._text[self._pos] != '"':
                break
            key = self._parse_string()
            self._skip_ws()
            if self._pos >= self._len or self._text[self._pos] != ":":
                break
            self._pos += 1
            self._skip_ws()
            if self._pos >= self._len:
                break
            val = self._parse_value()
            result[key] = val
            self._skip_ws()
            if self._pos < self._len and self._text[self._pos] == ",":
                self._pos += 1
                continue
            if self._pos < self._len and self._text[self._pos] == "}":
                self._pos += 1
                break
        return result

    def _parse_array(self) -> list[Any]:
        items: list[Any] = []
        if self._pos >= self._len or self._text[self._pos] != "[":
            return items
        self._pos += 1
        while self._pos < self._len:
            self._skip_ws()
            if self._pos >= self._len:
                break
            if self._text[self._pos] == "]":
                self._pos += 1
                break
            items.append(self._parse_value())
            self._skip_ws()
            if self._pos < self._len and self._text[self._pos] == ",":
                self._pos += 1
                continue
            if self._pos < self._len and self._text[self._pos] == "]":
                self._pos += 1
                break
        return items

    def _parse_value(self) -> Any:
        self._skip_ws()
        if self._pos >= self._len:
            return None
        ch = self._text[self._pos]
        if ch == '"':
            return self._parse_string()
        if ch == "{":
            return self._parse_object()
        if ch == "[":
            return self._parse_array()
        start = self._pos
        while self._pos < self._len and self._text[self._pos] not in ",}] \t\r\n":
            self._pos += 1
        return self._text[start : self._pos]

    def parse_root(self) -> dict[str, Any]:
        self._skip_ws()
        if self._pos < self._len and self._text[self._pos] == "{":
            return self._parse_object()
        return {}


def parse_partial_json_object(raw_text: str, unescape_fn: Callable[[str], str]) -> dict[str, Any]:
    """不完全なJSONオブジェクト文字列から受信済みフィールドを辞書として安全に復元します。"""
    return _PartialJsonParser(raw_text, unescape_fn).parse_root()
