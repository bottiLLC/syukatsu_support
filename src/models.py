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

"""データモデルおよびPydanticスキーマ定義モジュール。

アプリケーション全体で使用される設定 (UserConfig)、OpenAI Responses API リクエストモデル、
およびストリーミングイベントの型定義を集約します。
"""

from __future__ import annotations

from enum import StrEnum
from types import MappingProxyType
from typing import Any, Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

from src import APP_VERSION

ReasoningEffort = Literal["none", "low", "medium", "high", "xhigh", "max"]
PromptCacheMode = Literal["implicit", "explicit"]
PromptCacheTTL = Literal["30m", "12h"]


def supports_explicit_prompt_cache(model: str) -> bool:
    """Return True if the model supports explicit prompt_cache_breakpoint and prompt_cache_options."""
    return model.startswith(("gpt-5.6", "gpt-6"))


ADVANCED_MODELS: Final[tuple[str, ...]] = (
    "gpt-6.3-astra",
    "gpt-6.2-sol",
    "gpt-6.1-terra",
    "gpt-6-luna",
)
HIGH_COST_MODELS: Final[frozenset[str]] = frozenset({"gpt-6.3-astra"})
REASONING_NONE_SUPPORTED_MODELS: Final[frozenset[str]] = frozenset({"gpt-6.1-terra", "gpt-6-luna"})


def supports_reasoning_none(model: str) -> bool:
    """Return True if the model supports reasoning.effort == 'none'."""
    return model in REASONING_NONE_SUPPORTED_MODELS


class ViewMode(StrEnum):
    """UI表示モード定義。"""

    SIMPLE = "simple"
    ADVANCED = "advanced"


class AnalysisMethod(StrEnum):
    """分析実行方式の定義。"""

    DIRECT = "direct"  # 単一有報PDFの直接全文分析（No-RAG）
    RAG = "rag"  # Vector Storeを用いた横断検索分析


# --- Constants / App Config Defaults ---


class AppConfigDefaults:
    """アプリケーション設定のデフォルト値を定義する定数クラス。"""

    DEFAULT_MODEL: str = "gpt-6.2-sol"
    DEFAULT_REASONING: ReasoningEffort = "high"
    DEFAULT_VIEW_MODE: ViewMode = ViewMode.SIMPLE
    DEFAULT_MAX_OUTPUT_TOKENS: int = 128_000


# --- Application Configuration Models ---


class UserConfig(BaseModel):
    """実行時のユーザー設定を表すPydanticモデル。"""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    _api_key_from_env: bool = PrivateAttr(default=False)
    _persisted_api_key: str | None = PrivateAttr(default=None)

    app_version: str = Field(
        default=APP_VERSION,
        description="設定ファイル生成時のアプリバージョン。",
    )
    api_key: str | None = Field(default=None, description="復号化されたOpenAI APIキー。")
    view_mode: ViewMode = Field(
        default=AppConfigDefaults.DEFAULT_VIEW_MODE,
        description="UI表示モード（シンプル/詳細）。",
    )
    model: str = Field(default=AppConfigDefaults.DEFAULT_MODEL, description="選択されたOpenAIモデルのID。")
    reasoning_effort: ReasoningEffort = Field(
        default=AppConfigDefaults.DEFAULT_REASONING,
        description="モデルの推論強度（reasoning effort）。",
    )
    system_prompt_mode: str = Field(
        default="財務分析",
        description="現在選択されている分析戦略モード。",
    )
    last_response_id: str | None = Field(
        default=None,
        description="コンテキストの継続性を保つための最後のレスポンスID。",
    )
    last_response_model: str | None = Field(
        default=None,
        description="最後のレスポンス生成に使用したモデルID（再読み込み時のコスト計算用）。",
    )

    # Input File & Analysis Method Configuration
    active_pdf_path: str | None = Field(
        default=None,
        description="選択中の有価証券報告書 (PDF) のローカル絶対パス。",
    )
    target_job_role: str = Field(
        default="",
        description="シンプルモードで指定する志望職種・関心領域（任意入力）。",
    )
    analysis_method: AnalysisMethod = Field(
        default=AnalysisMethod.DIRECT,
        description="分析実行方式（直接分析またはRAG）。",
    )

    # RAG Configuration
    current_vector_store_id: str | None = Field(default=None, description="現在選択されているVector StoreのID。")
    use_file_search: bool = Field(default=False, description="File Search (RAG) ツールを有効にするかどうか。")

    @model_validator(mode="after")
    def validate_model_and_reasoning(self) -> Self:
        """モデルと推論強度の整合性を検証します。'none' は対応モデルのみ利用可能です。"""
        if self.reasoning_effort == "none" and not supports_reasoning_none(self.model):
            supported = ", ".join(sorted(REASONING_NONE_SUPPORTED_MODELS))
            raise ValueError(
                f"モデル '{self.model}' では推論強度 'none' は利用できません。'none' は {supported} のみ対応しています。"
            )
        return self


# --- OpenAI API Request Models (Responses API) ---


class PromptCacheBreakpoint(BaseModel):
    """Explicit prompt cache breakpoint marker for Responses API content blocks."""

    model_config = ConfigDict(extra="forbid")
    mode: Literal["explicit"] = "explicit"
    ttl: PromptCacheTTL | None = None


class PromptCacheOptions(BaseModel):
    """Request-level prompt caching options for GPT-5.6 and later models."""

    model_config = ConfigDict(extra="forbid")
    mode: PromptCacheMode = "implicit"
    ttl: PromptCacheTTL = "30m"


class InputTextContent(BaseModel):
    """テキスト入力コンテンツを表すスキーマ。"""

    model_config = ConfigDict(extra="forbid")
    type: Literal["input_text"] = "input_text"
    text: str
    prompt_cache_breakpoint: PromptCacheBreakpoint | None = None


class InputFileContent(BaseModel):
    """ファイル入力コンテンツを表すスキーマ（Responses API）。"""

    model_config = ConfigDict(extra="forbid")
    type: Literal["input_file"] = "input_file"
    file_id: str


class InputMessage(BaseModel):
    """会話メッセージ入力（ロールとコンテンツ）を表すスキーマ。"""

    model_config = ConfigDict(extra="forbid")
    role: Literal["developer", "user", "assistant"]
    content: list[InputTextContent | InputFileContent]

    @model_validator(mode="after")
    def validate_developer_content(self) -> Self:
        """developer ロールにはテキストコンテンツのみ許可することを検証します。"""
        if self.role == "developer" and any(isinstance(c, InputFileContent) for c in self.content):
            raise ValueError("developer ロールのメッセージにはファイルコンテンツを含められません。")
        return self


class FileSearchTool(BaseModel):
    """OpenAI File Search ツール設定スキーマ。"""

    model_config = ConfigDict(extra="forbid")
    type: Literal["file_search"] = "file_search"
    vector_store_ids: list[str] = Field(default_factory=list)


class ReasoningOptions(BaseModel):
    """推論強度オプションスキーマ。"""

    model_config = ConfigDict(extra="forbid")
    effort: ReasoningEffort = "medium"


# --- Structured Outputs Schema ---

MARKDOWN_OUTPUT_SCHEMA: Final[MappingProxyType[str, Any]] = MappingProxyType(
    {
        "type": "object",
        "properties": {
            "markdown_content": {
                "type": "string",
                "description": "Japanese Markdown report body.",
            }
        },
        "required": ["markdown_content"],
        "additionalProperties": False,
    }
)


class ResponseFormatJsonSchema(BaseModel):
    """Responses API の JSON Schema 設定。"""

    model_config = ConfigDict(extra="forbid")
    type: Literal["json_schema"] = "json_schema"
    name: str = "markdown_response"
    strict: bool = True
    schema_: dict[str, Any] = Field(default_factory=lambda: dict(MARKDOWN_OUTPUT_SCHEMA), alias="schema")


class ResponseTextConfig(BaseModel):
    """Responses API の text 設定。"""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    format: ResponseFormatJsonSchema = Field(default_factory=ResponseFormatJsonSchema)


class ResponseRequestPayload(BaseModel):
    """client.responses.create 用メインリクエストペイロード。"""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    model: str
    input: list[InputMessage] | str
    reasoning: ReasoningOptions | None = None
    tools: list[FileSearchTool] | None = None
    previous_response_id: str | None = None
    prompt_cache_key: str | None = None
    prompt_cache_options: PromptCacheOptions | None = None
    background: bool = True
    stream: bool = True
    text: ResponseTextConfig | None = Field(default_factory=ResponseTextConfig)
    max_output_tokens: int | None = Field(
        default=AppConfigDefaults.DEFAULT_MAX_OUTPUT_TOKENS,
        ge=16,
        description="最大出力トークン数（モデル上限128,000 / GPT-6.2 Sol 300円・Astra 1,500円上限、1ドル160円換算）。",
    )

    @field_validator("input", mode="before")
    @classmethod
    def normalize_input(cls, v: Any) -> list[dict[str, Any]] | Any:
        """文字列入力を正規化されたメッセージ構造に変換します。"""
        if isinstance(v, str):
            return [
                {
                    "role": "user",
                    "content": [{"type": "input_text", "text": v}],
                }
            ]
        return v

    @model_validator(mode="after")
    def validate_model_and_reasoning(self) -> Self:
        """モデルと推論強度の整合性を検証します。'none' は対応モデルのみ利用可能です。"""
        if self.reasoning and self.reasoning.effort == "none" and not supports_reasoning_none(self.model):
            supported = ", ".join(sorted(REASONING_NONE_SUPPORTED_MODELS))
            raise ValueError(
                f"モデル '{self.model}' では推論強度 'none' は利用できません。'none' は {supported} のみ対応しています。"
            )
        return self


# --- Stream Response Event Models ---


class StreamTextDelta(BaseModel):
    """テキスト差分ストリーミングイベントスキーマ。"""

    model_config = ConfigDict(extra="forbid")
    delta: str


class StreamResponseCreated(BaseModel):
    """レスポンス生成開始イベントスキーマ。"""

    model_config = ConfigDict(extra="forbid")
    response_id: str


class StreamUsage(BaseModel):
    """トークン使用量イベントスキーマ。"""

    model_config = ConfigDict(extra="forbid")
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    cached_tokens: int = Field(default=0, ge=0)
    cache_write_tokens: int = Field(default=0, ge=0)
    cache_write_30m_tokens: int = Field(default=0, ge=0)
    cache_write_12h_tokens: int = Field(default=0, ge=0)


class StreamError(BaseModel):
    """エラーイベントスキーマ。"""

    model_config = ConfigDict(extra="forbid")
    message: str
    is_terminal_failure: bool = False


class StreamStatusNotice(BaseModel):
    """ストリーム状態通知イベントスキーマ（UI本文には混入させない案内・復旧メッセージ）。"""

    model_config = ConfigDict(extra="forbid")
    message: str


class StreamIncomplete(BaseModel):
    """出力途中終了イベントスキーマ（response.incomplete）。"""

    model_config = ConfigDict(extra="forbid")
    reason: str | None = None
    usage: StreamUsage | None = None


class StreamCancelled(BaseModel):
    """キャンセル終了イベントスキーマ（response.cancelled）。"""

    model_config = ConfigDict(extra="forbid")
    reason: str | None = None


class RetrievedResponse(BaseModel):
    """responses.retrieve により再取得したレスポンスのスキーマ。"""

    model_config = ConfigDict(extra="forbid")
    response_id: str
    status: str
    output_text: str = ""
    usage: StreamUsage | None = None
    incomplete_reason: str | None = None
    error_message: str | None = None


StreamResult = (
    StreamTextDelta
    | StreamResponseCreated
    | StreamUsage
    | StreamError
    | StreamStatusNotice
    | StreamIncomplete
    | StreamCancelled
)
