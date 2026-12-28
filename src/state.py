"""アプリケーション状態およびビジネスロジック管理モジュール。

UIフレームワークから独立して、アプリケーションの全状態とユースケース連携を管理します。
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog

from src.application.usecases.llm_usecase import LLMUseCase
from src.application.usecases.rag_usecase import RAGUseCase
from src.core.errors import mask_secrets, translate_api_error
from src.core.pricing import CostCalculator, calculate_max_output_tokens
from src.core.prompts import MODE_NO_PROMPT, NO_PROMPT_RESET_INSTRUCTION, SHARED_BASE_PROMPT, PromptManager
from src.core.utils import extract_vector_store_id
from src.infrastructure.openai_client import OpenAIClient
from src.infrastructure.security import ConfigManager
from src.models import (
    AnalysisMethod,
    AppConfigDefaults,
    FileSearchTool,
    InputFileContent,
    InputMessage,
    InputTextContent,
    PromptCacheBreakpoint,
    PromptCacheOptions,
    ReasoningOptions,
    ResponseRequestPayload,
    StreamCancelled,
    StreamError,
    StreamIncomplete,
    StreamResponseCreated,
    StreamStatusNotice,
    StreamTextDelta,
    StreamUsage,
    UserConfig,
    ViewMode,
    supports_explicit_prompt_cache,
    supports_reasoning_none,
)

log = structlog.get_logger()

# Reactive UI Callback Types
StateChangeCallback = Callable[[], Awaitable[None] | None]
TextDeltaCallback = Callable[[str, str], Awaitable[None] | None]
DialogCallback = Callable[[str, str], Awaitable[None] | None]
VectorStoresCallback = Callable[[list[str]], Awaitable[None] | None]


def build_input_messages(
    user_input: str,
    system_prompt: str,
    *,
    prev_response_id: str | None,
    last_sent_developer_prompt: str | None,
    file_id: str | None = None,
    sent_file_ids: frozenset[str] = frozenset(),
    enable_explicit_cache_breakpoint: bool = False,
) -> tuple[list[InputMessage], str | None, str | None]:
    """Prompt Caching 最適化のため developer ロールと重複抑止付き入力メッセージ配列を構築します。

    Args:
        user_input: ユーザーの入力テキスト
        system_prompt: 選択中または編集されたシステムプロンプト
        prev_response_id: 前回ターンのレスポンスID（初回ターンは None）
        last_sent_developer_prompt: 現在の会話チェーンで最後に送信した developer プロンプト
        file_id: 直接分析時に添付する OpenAI File ID
        sent_file_ids: 現在の会話チェーンで送信済みの File ID 集合
        enable_explicit_cache_breakpoint: GPT-5.6+ 向けに明示的キャッシュブレークポイントを付与するか

    Returns:
        tuple[list[InputMessage], str | None, str | None]:
            構築されたメッセージリスト、今回送信した developer プロンプト（未送信時は None）、
            および今回添付した File ID（未添付時は None）
    """
    messages: list[InputMessage] = []
    normalized_prompt = system_prompt.strip()
    sent_developer_prompt: str | None = None
    attached_file_id: str | None = None
    bp = PromptCacheBreakpoint(mode="explicit") if enable_explicit_cache_breakpoint else None

    if prev_response_id is None:
        if file_id is not None:
            if normalized_prompt:
                messages.append(
                    InputMessage(
                        role="developer",
                        content=[InputTextContent(type="input_text", text=SHARED_BASE_PROMPT)],
                    )
                )
            messages.append(
                InputMessage(
                    role="user",
                    content=[
                        InputFileContent(type="input_file", file_id=file_id),
                        InputTextContent(
                            type="input_text",
                            text="Reference document attached.",
                            prompt_cache_breakpoint=bp,
                        ),
                    ],
                )
            )
            attached_file_id = file_id
            if normalized_prompt:
                messages.append(
                    InputMessage(
                        role="developer",
                        content=[InputTextContent(type="input_text", text=normalized_prompt)],
                    )
                )
                sent_developer_prompt = normalized_prompt
            messages.append(InputMessage(role="user", content=[InputTextContent(type="input_text", text=user_input)]))
        else:
            if normalized_prompt:
                combined_dev = f"{SHARED_BASE_PROMPT}\n\n{normalized_prompt}"
                messages.append(
                    InputMessage(
                        role="developer",
                        content=[
                            InputTextContent(
                                type="input_text",
                                text=combined_dev,
                                prompt_cache_breakpoint=bp,
                            )
                        ],
                    )
                )
                sent_developer_prompt = normalized_prompt
            messages.append(InputMessage(role="user", content=[InputTextContent(type="input_text", text=user_input)]))
        return messages, sent_developer_prompt, attached_file_id

    if normalized_prompt:
        if normalized_prompt != last_sent_developer_prompt:
            # Turn 1 が「システムプロンプトなし」(last_sent_developer_prompt is None) だった場合は SHARED_BASE_PROMPT を補完
            dev_text = (
                f"{SHARED_BASE_PROMPT}\n\n{normalized_prompt}"
                if last_sent_developer_prompt is None
                else normalized_prompt
            )
            messages.append(
                InputMessage(
                    role="developer",
                    content=[InputTextContent(type="input_text", text=dev_text)],
                )
            )
            sent_developer_prompt = normalized_prompt
    elif last_sent_developer_prompt:
        # 前ターンでモード別プロンプトが有効だった状態から「システムプロンプトなし」へ切り替えられた場合
        messages.append(
            InputMessage(
                role="developer",
                content=[InputTextContent(type="input_text", text=NO_PROMPT_RESET_INSTRUCTION)],
            )
        )
        sent_developer_prompt = ""

    should_attach_file = bool(file_id) and file_id not in sent_file_ids
    user_contents: list[InputTextContent | InputFileContent] = []
    if should_attach_file and file_id is not None:
        user_contents.append(InputFileContent(type="input_file", file_id=file_id))
        attached_file_id = file_id
    user_contents.append(InputTextContent(type="input_text", text=user_input))
    messages.append(InputMessage(role="user", content=user_contents))

    return messages, sent_developer_prompt, attached_file_id


class AppState:
    """アプリケーションのグローバルな状態とすべてのユースケース（機能）を管理するクラス。"""

    def __init__(self) -> None:
        """AppState インスタンスを初期化し、設定とプロンプトをロードします。"""
        # --- State Variables ---
        self.config: UserConfig = ConfigManager.load()
        self.is_processing: bool = False
        self.status_message: str = "待機中"
        self.cost_info: str = "Cost: $0.00000"
        self._uploaded_file_cache: dict[tuple[str, int, int], str] = {}
        self._last_sent_developer_prompt: str | None = None
        self._sent_file_ids: set[str] = set()
        self._active_response_id: str | None = None
        self._cancelled_response_id: str | None = None
        self.reloadable_response_id: str | None = None
        self.reloadable_response_model: str | None = None
        self._pending_developer_prompt: str | None = None
        self._pending_file_id: str | None = None
        self._cancel_dispatched: bool = False

        # --- Prompt Management ---
        self.prompt_manager: PromptManager = PromptManager()
        self.available_prompt_modes: list[str] = self.prompt_manager.get_all_modes()

        # UI Callbacks for Reactive Updates
        self.on_state_change: StateChangeCallback | None = None
        self.on_text_delta: TextDeltaCallback | None = None
        self.on_clear_text: StateChangeCallback | None = None
        self.on_error: DialogCallback | None = None
        self.on_info: DialogCallback | None = None
        self.on_vs_updated: VectorStoresCallback | None = None

        # --- Internal ---
        self.client: OpenAIClient | None = None
        self.llm_usecase: LLMUseCase | None = None
        self.rag_usecase: RAGUseCase | None = None
        self.cancel_event: asyncio.Event = asyncio.Event()
        self._background_tasks: set[asyncio.Task[Any]] = set()
        self._vs_refresh_seq: int = 0
        self._submitting_preset: bool = False

        if self.config.api_key:
            self.init_client()

    async def _notify(self) -> None:
        """状態変更イベントをUIコールバックへ通知します。"""
        if self.on_state_change:
            res = self.on_state_change()
            if asyncio.iscoroutine(res):
                await res

    async def _notify_text(self, text: str, tag: str) -> None:
        """テキスト差分イベントをUIログへ通知します。"""
        if self.on_text_delta:
            res = self.on_text_delta(text, tag)
            if asyncio.iscoroutine(res):
                await res

    async def _notify_error(self, title: str, msg: str) -> None:
        """エラーダイアログ表示イベントをUIへ通知します。"""
        if self.on_error:
            res = self.on_error(title, msg)
            if asyncio.iscoroutine(res):
                await res

    async def _notify_info(self, title: str, msg: str) -> None:
        """情報ダイアログ表示イベントをUIへ通知します。"""
        if self.on_info:
            res = self.on_info(title, msg)
            if asyncio.iscoroutine(res):
                await res

    def init_client(self) -> None:
        """APIキーに基づいて OpenAIClient および各ユースケースを初期化します。"""
        if self.config.api_key:
            self.client = OpenAIClient(self.config.api_key)
            self.llm_usecase = LLMUseCase(self.client)
            self.rag_usecase = RAGUseCase(self.client)
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None
            if loop is not None:
                task = loop.create_task(self.refresh_vector_stores())
                self._background_tasks.add(task)
                task.add_done_callback(self._background_tasks.discard)

    def save_config(self) -> None:
        """現在のユーザー設定を永続化ファイルに保存します（失敗時は例外を送出）。"""
        ConfigManager.save(self.config)

    def _save_config_best_effort(self) -> None:
        """非クリティカルな設定変更を保存し、一時的な書き込み失敗はログ記録にとどめます。"""
        try:
            self.save_config()
        except (OSError, RuntimeError) as e:
            log.warning("設定のバックグラウンド保存に失敗しました", error=str(e))

    async def update_api_key(self, api_key: str, silent: bool = False) -> None:
        """OpenAI APIキーを検証・保存し、クライアントを再初期化します。"""
        if self.is_processing:
            if not silent:
                await self._notify_error(
                    "処理中です",
                    "分析の実行中はAPIキーを変更できません。完了または停止後に変更してください。",
                )
            return
        cleaned_key = api_key.strip().replace("　", "")
        if not cleaned_key:
            if not silent:
                await self._notify_error(
                    "APIキー入力エラー",
                    "APIキーが入力されていません。有効なOpenAI APIキーを入力してください。",
                )
            return

        try:
            cleaned_key.encode("ascii")
        except UnicodeEncodeError:
            await self._notify_error(
                "APIキー入力エラー",
                "入力されたAPIキーに全角文字が含まれています。\nAPIキーはすべて半角英数字・記号で入力してください。",
            )
            return

        prev_key = self.config.api_key
        prev_from_env = self.config._api_key_from_env
        prev_persisted = self.config._persisted_api_key
        self.config.api_key = cleaned_key
        self.config._api_key_from_env = False
        self.config._persisted_api_key = cleaned_key
        try:
            self.save_config()
        except (OSError, RuntimeError) as e:
            self.config.api_key = prev_key
            self.config._api_key_from_env = prev_from_env
            self.config._persisted_api_key = prev_persisted
            await self._notify_error(
                "設定保存エラー",
                f"APIキーの保存に失敗しました:\n{translate_api_error(e)}",
            )
            return
        if cleaned_key != prev_key:
            self._uploaded_file_cache.clear()
            self.reset_conversation_chain()
            self._active_response_id = None
        self.init_client()
        await self._notify()
        if not silent:
            await self._notify_info("設定完了", "APIキーを登録し保存しました。")

    def reset_conversation_chain(self, *, clear_reloadable: bool = True) -> None:
        """会話継続用のチェーン状態（および任意で再読み込み用ID）をリセットします。"""
        self.config.last_response_id = None
        self.config.last_response_model = None
        self._last_sent_developer_prompt = None
        self._sent_file_ids.clear()
        self._pending_developer_prompt = None
        self._pending_file_id = None
        if clear_reloadable:
            self.reloadable_response_id = None
            self.reloadable_response_model = None

    def get_system_prompt(self, mode_name: str) -> str:
        """指定された分析モードのシステムプロンプトを取得します。"""
        return self.prompt_manager.get_prompt(mode_name)

    async def refresh_vector_stores(self) -> None:
        """接続された OpenAI アカウントから Vector Store 一覧を取得・更新します。"""
        if not self.rag_usecase:
            return
        self._vs_refresh_seq += 1
        seq = self._vs_refresh_seq
        try:
            stores = await self.rag_usecase.list_vector_stores()
            if seq != self._vs_refresh_seq:
                return
            values = [f"{s.name} ({s.id})" if getattr(s, "name", None) else getattr(s, "id", "") for s in stores]
            if self.on_vs_updated:
                res = self.on_vs_updated(values)
                if asyncio.iscoroutine(res):
                    await res
        except Exception as e:
            log.error("Failed to fetch vector stores", error=str(e))

    async def shutdown(self, *, cancel_timeout: float = 2.0) -> None:
        """ウィンドウ終了・切断時に進行中の生成およびバックグラウンドタスクをタイムアウト付きで中断します。"""
        if self.is_processing:
            try:
                await asyncio.wait_for(self.cancel_generation(), timeout=cancel_timeout)
            except (TimeoutError, Exception) as err:
                log.warning("終了時の生成キャンセルがタイムアウトまたは失敗しました", error=str(err))
        tasks = list(self._background_tasks)
        self._background_tasks.clear()
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            try:
                await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=1.0)
            except TimeoutError:
                log.warning("終了時のバックグラウンドタスク待機がタイムアウトしました")

    async def set_view_mode(self, mode: ViewMode) -> None:
        """UI表示モードを切り替えて設定を保存します。"""
        self.config.view_mode = mode
        self._save_config_best_effort()
        await self._notify()

    async def set_active_pdf(self, path: str | None) -> None:
        """分析対象の有価証券報告書 (PDF) のパスを設定・保存します。"""
        if path is None:
            if self.config.active_pdf_path is not None:
                self.reset_conversation_chain()
            self.config.active_pdf_path = None
            self._save_config_best_effort()
            await self._notify()
            return

        p = Path(path)
        is_valid_pdf = p.suffix.lower() == ".pdf"
        if is_valid_pdf and p.is_file():
            try:
                with p.open("rb") as f:
                    header = f.read(5)
                is_valid_pdf = header == b"%PDF-"
            except OSError:
                is_valid_pdf = False

        if not is_valid_pdf:
            await self._notify_error(
                "ファイル形式エラー",
                "EDINET(https://disclosure2.edinet-fsa.go.jp/)からダウンロードしたPDFの有価証券報告書を選択してください。",
            )
            return

        if path != self.config.active_pdf_path:
            self.reset_conversation_chain()
        self.config.active_pdf_path = path
        self._save_config_best_effort()
        await self._notify()

    async def set_analysis_method(self, method: AnalysisMethod) -> None:
        """分析方式（直接分析またはRAG）を切り替えて設定を保存します。"""
        if method != self.config.analysis_method:
            self.reset_conversation_chain()
        self.config.analysis_method = method
        self.config.use_file_search = method == AnalysisMethod.RAG
        self._save_config_best_effort()
        await self._notify()

    async def clear_context(self) -> None:
        """会話コンテキストIDおよびログ表示を消去して初期状態に復帰します。"""
        if self.is_processing:
            return
        self.reset_conversation_chain()
        self._active_response_id = None
        self._save_config_best_effort()
        self.cost_info = "Cost: $0.00000"
        self.status_message = "コンテキストを消去しました。"
        if self.on_clear_text:
            res = self.on_clear_text()
            if asyncio.iscoroutine(res):
                await res
        await self._notify()

    async def cancel_generation(self) -> None:
        """実行中の分析ストリーミング処理を中断し、バックグラウンド生成をキャンセルします。"""
        if self.is_processing and not self._cancel_dispatched:
            self._cancel_dispatched = True
            target_response_id = self._active_response_id
            client = self.client
            self.cancel_event.set()
            try:
                await self._notify_text("\n[SYSTEM] ユーザーによって中断されました。\n", "error")
            except Exception as err:
                log.warning("キャンセル通知のUI反映に失敗しました", error=str(err))
            finally:
                if client and target_response_id and self._cancelled_response_id != target_response_id:
                    self._cancelled_response_id = target_response_id
                    await client.cancel_response(target_response_id)

    async def handle_preset_submit(self, mode_name: str) -> None:
        """シンプルモードのプリセットボタンからワンクリックで定型分析を実行します。"""
        if self.is_processing or self._submitting_preset:
            return
        self._submitting_preset = True
        try:
            if self.prompt_manager.load_error:
                await self._notify_error("プロンプト読み込みエラー", self.prompt_manager.load_error)
                return

            if not self.config.active_pdf_path:
                await self._notify_error(
                    "PDFファイル未選択",
                    "分析対象の有価証券報告書 (PDF) が選択されていません。\n先に「STEP 2」でPDFファイルを指定してください。",
                )
                return

            if not Path(self.config.active_pdf_path).exists():
                await self._notify_error(
                    "ファイルエラー",
                    f"指定された有価証券報告書PDFが存在しません:\n{self.config.active_pdf_path}",
                )
                return

            sys_prompt = self.get_system_prompt(mode_name)
            if not sys_prompt:
                await self._notify_error("モードエラー", f"分析モード「{mode_name}」のプロンプトが見つかりません。")
                return

            if not self.config.api_key:
                await self._notify_error(
                    "APIキーが未登録です",
                    "OpenAI APIキーが設定されていません。\n画面の「OpenAI APIキー」設定よりAPIキーを入力・登録してください。",
                )
                return

            # かんたんモードではボタン押下ごとに新規チャット（過去のコンテキストおよびログ表示の消去）を開始
            await self.clear_context()

            # シンプルモード初期値の適用
            if self.config.view_mode == ViewMode.SIMPLE:
                self.config.model = AppConfigDefaults.DEFAULT_MODEL
                self.config.reasoning_effort = AppConfigDefaults.DEFAULT_REASONING

            user_query = (
                "Analyze the attached Annual Securities Report (PDF) per the developer instructions "
                "and write the report in Japanese with exact page and section citations."
            )
            await self.handle_submit(user_query, sys_prompt, show_user_prompt=False)
        finally:
            self._submitting_preset = False

    async def handle_submit(
        self,
        user_input: str,
        system_prompt: str,
        show_user_prompt: bool = True,
    ) -> None:
        """ユーザーリクエストを検証し、LLM分析ストリーミングを実行・監視します。"""
        if self.is_processing or not user_input.strip():
            return

        if not self.config.api_key or not self.client:
            await self._notify_error(
                "APIキーが未登録です",
                "OpenAI APIキーが設定されていません。\n画面の「OpenAI APIキー」設定よりAPIキーを入力・登録してください。",
            )
            return

        if (
            self.prompt_manager.load_error
            and not system_prompt.strip()
            and self.config.system_prompt_mode != MODE_NO_PROMPT
        ):
            await self._notify_error("プロンプト読み込みエラー", self.prompt_manager.load_error)
            return

        if self.config.reasoning_effort == "none" and not supports_reasoning_none(self.config.model):
            await self._notify_error(
                "設定エラー",
                f"{self.config.model} では推論強度「none」は使用できません。",
            )
            return

        # 1. ツール構成 (RAG または直接分析)
        tools: list[Any] | None = None
        vs_id: str | None = None
        is_simple = self.config.view_mode == ViewMode.SIMPLE
        use_rag = (not is_simple) and (self.config.analysis_method == AnalysisMethod.RAG or self.config.use_file_search)

        if use_rag:
            vs_val = self.config.current_vector_store_id
            vs_id = extract_vector_store_id(vs_val)
            if not vs_id:
                await self._notify_error("RAGエラー", "Vector Storeが選択されていません。")
                return

            tools = [FileSearchTool(type="file_search", vector_store_ids=[vs_id])]

        # 2. リクエスト入力の構築 (PDF直接添付またはテキスト、developerロール最適化)
        prev_id = self.config.last_response_id if self.config.last_response_id != "None" else None
        file_id: str | None = None
        pdf_path: Path | None = None
        cache_key: tuple[str, int, int] | None = None

        if not use_rag and self.config.active_pdf_path:
            pdf_path = Path(self.config.active_pdf_path)
            if not pdf_path.exists():
                await self._notify_error(
                    "ファイルエラー",
                    f"指定された有価証券報告書PDFが存在しません:\n{self.config.active_pdf_path}",
                )
                return

            pdf_stat = pdf_path.stat()
            cache_key = (str(pdf_path.resolve()), pdf_stat.st_mtime_ns, pdf_stat.st_size)
            file_id = self._uploaded_file_cache.get(cache_key)

        self.cancel_event.clear()
        self._cancel_dispatched = False
        self.is_processing = True
        self._active_response_id = None
        self._cancelled_response_id = None
        try:
            if pdf_path is not None and cache_key is not None and not file_id:
                self.status_message = "有報PDFをアップロード中..."
                await self._notify()
                try:
                    file_obj = await self.client.upload_file(str(pdf_path), purpose="assistants")
                    file_id = file_obj.id
                    self._uploaded_file_cache[cache_key] = file_id
                except Exception as e:
                    await self._notify_error(
                        "PDFアップロード失敗",
                        f"OpenAIへのファイルアップロードに失敗しました:\n{translate_api_error(e)}",
                    )
                    self.status_message = "エラー発生"
                    return

                if self.cancel_event.is_set():
                    return

            explicit_cache = supports_explicit_prompt_cache(self.config.model)
            req_input, sent_developer_prompt, attached_file_id = build_input_messages(
                user_input,
                system_prompt,
                prev_response_id=prev_id,
                last_sent_developer_prompt=self._last_sent_developer_prompt,
                file_id=file_id,
                sent_file_ids=frozenset(self._sent_file_ids),
                enable_explicit_cache_breakpoint=explicit_cache,
            )

            if file_id:
                prompt_cache_key = f"syukatsu:pdf:{file_id}"
            elif use_rag and vs_id:
                prompt_cache_key = f"syukatsu:rag:{vs_id}"
            else:
                prompt_cache_key = "syukatsu:chat"

            self.status_message = f"{self.config.model} ({self.config.reasoning_effort}) で分析中..."
            await self._notify()

            try:
                max_output_tokens = calculate_max_output_tokens(self.config.model)
                payload = ResponseRequestPayload(
                    model=self.config.model,
                    input=req_input,
                    reasoning=ReasoningOptions(effort=self.config.reasoning_effort),
                    previous_response_id=prev_id,
                    prompt_cache_key=prompt_cache_key,
                    # Turn 1 の明示的 prompt_cache_breakpoint と Turn 2 以降の自動キャッシュを両立させる
                    # 意図的なハイブリッド設定（mode="explicit" は自動キャッシュを無効化するため変更禁止）
                    prompt_cache_options=PromptCacheOptions(mode="implicit", ttl="30m") if explicit_cache else None,
                    tools=tools,
                    background=True,
                    stream=True,
                    max_output_tokens=max_output_tokens,
                )
            except Exception as e:
                await self._notify_error("設定エラー", f"不正な設定値です: {mask_secrets(str(e))}")
                self.status_message = "エラー発生"
                return

            if not self.llm_usecase:
                return

            if show_user_prompt:
                timestamp = datetime.now(UTC).astimezone().strftime("%H:%M")
                await self._notify_text(f"\n[USER] {timestamp}\n{user_input}\n", "user")

            prev_last_id = self.config.last_response_id
            prev_last_model = self.config.last_response_model
            prev_dev = self._last_sent_developer_prompt
            prev_files = set(self._sent_file_ids)
            created_response_id: str | None = None
            completed = False

            stream = self.llm_usecase.execute_analysis_stream(payload, self.cancel_event)
            async for event in stream:
                if isinstance(event, StreamTextDelta):
                    await self._notify_text(event.delta, "ai")
                elif isinstance(event, StreamStatusNotice):
                    await self._notify_text(event.message, "status")
                elif isinstance(event, StreamResponseCreated):
                    self._active_response_id = event.response_id
                    created_response_id = event.response_id
                    if self.cancel_event.is_set():
                        if self.client and self._cancelled_response_id != created_response_id:
                            self._cancelled_response_id = created_response_id
                            await self.client.cancel_response(created_response_id)
                        break
                    self.reloadable_response_id = event.response_id
                    self.reloadable_response_model = self.config.model
                    self._pending_developer_prompt = sent_developer_prompt
                    self._pending_file_id = attached_file_id
                    await self._notify()
                elif isinstance(event, StreamUsage):
                    completed = True
                    self.config.last_response_id = created_response_id or self.reloadable_response_id
                    self.config.last_response_model = self.config.model
                    if sent_developer_prompt is not None:
                        self._last_sent_developer_prompt = sent_developer_prompt
                    if attached_file_id is not None:
                        self._sent_file_ids.add(attached_file_id)
                    self._pending_developer_prompt = None
                    self._pending_file_id = None
                    self._save_config_best_effort()
                    self.cost_info = CostCalculator.calculate(self.config.model, event)
                    await self._notify_text(f"\n\n[{self.cost_info}]\n", "info")
                    await self._notify()
                elif isinstance(event, StreamIncomplete):
                    if event.usage is not None:
                        self.cost_info = CostCalculator.calculate(self.config.model, event.usage)
                        await self._notify_text(f"\n\n[{self.cost_info}]\n", "info")
                    reason_label = event.reason or "不明"
                    await self._notify_text(
                        f"\n[注意] 出力が途中で終了しました（理由: {reason_label}）。\n",
                        "error",
                    )
                elif isinstance(event, StreamCancelled):
                    await self._notify_text(
                        "\n[キャンセル] サーバー側で生成がキャンセルされました。\n",
                        "error",
                    )
                elif isinstance(event, StreamError):
                    await self._notify_text(event.message, "error")

            if not completed:
                if (
                    self.cancel_event.is_set()
                    and created_response_id
                    and self.client
                    and self._cancelled_response_id != created_response_id
                ):
                    self._cancelled_response_id = created_response_id
                    await self.client.cancel_response(created_response_id)
                self.config.last_response_id = prev_last_id
                self.config.last_response_model = prev_last_model
                self._last_sent_developer_prompt = prev_dev
                self._sent_file_ids = prev_files
                if self.cancel_event.is_set():
                    self.reloadable_response_id = None
                    self.reloadable_response_model = None
                    self._pending_developer_prompt = None
                    self._pending_file_id = None
        finally:
            self._active_response_id = None
            self.is_processing = False
            self.status_message = "待機中"
            await self._notify()

    async def reload_last_response(self) -> None:
        """直前のレスポンスIDを用いてサーバー保存済みの結果を追加課金なしで再取得・再開します。"""
        if self.is_processing:
            return

        if not self.config.api_key or not self.llm_usecase:
            await self._notify_error(
                "APIキーが未登録です",
                "OpenAI APIキーが設定されていません。\n画面の「OpenAI APIキー」設定よりAPIキーを入力・登録してください。",
            )
            return

        response_id = self.reloadable_response_id or (
            self.config.last_response_id if self.config.last_response_id != "None" else None
        )
        if not response_id:
            await self._notify_info("再読み込み不可", "再読み込み可能な前回のレスポンスIDがありません。")
            return

        self.is_processing = True
        self._active_response_id = response_id
        self._cancelled_response_id = None
        self.status_message = "直前の回答を再読み込み中（追加課金なし）..."
        self.cancel_event.clear()
        self._cancel_dispatched = False
        await self._notify()

        def _commit_reloaded_chain(model_name: str) -> None:
            self.config.last_response_id = response_id
            self.config.last_response_model = model_name
            if self._pending_developer_prompt is not None:
                self._last_sent_developer_prompt = self._pending_developer_prompt
            if self._pending_file_id is not None:
                self._sent_file_ids.add(self._pending_file_id)
            self._pending_developer_prompt = None
            self._pending_file_id = None
            self._save_config_best_effort()

        def _clear_reloadable_state() -> None:
            self.reloadable_response_id = None
            self.reloadable_response_model = None
            self._pending_developer_prompt = None
            self._pending_file_id = None

        try:
            retrieved = await self.llm_usecase.retrieve_response(response_id)
            if self.cancel_event.is_set():
                if self.client and self._cancelled_response_id != response_id:
                    self._cancelled_response_id = response_id
                    await self.client.cancel_response(response_id)
                _clear_reloadable_state()
                return
            model_for_cost = self.reloadable_response_model or self.config.last_response_model or self.config.model

            if retrieved.status == "completed":
                await self._notify_text(retrieved.output_text, "ai_replace")
                if retrieved.usage:
                    self.cost_info = CostCalculator.calculate(model_for_cost, retrieved.usage)
                    await self._notify_text(f"\n\n[{self.cost_info}]\n", "info")
                _commit_reloaded_chain(model_for_cost)
                await self._notify_text(
                    "\n[再読み込み完了] サーバー保存済みの回答を追加課金なしで復元しました。\n",
                    "info",
                )
            elif retrieved.status in {"queued", "in_progress"}:
                self.status_message = "バックグラウンド生成の続きを受信中（追加課金なし）..."
                await self._notify()
                await self._notify_text("", "ai_replace")
                stream_cancelled = False
                stream = self.llm_usecase.resume_response_stream(
                    response_id,
                    starting_after=None,
                    cancel_event=self.cancel_event,
                )
                async for event in stream:
                    if isinstance(event, StreamTextDelta):
                        await self._notify_text(event.delta, "ai")
                    elif isinstance(event, StreamStatusNotice):
                        await self._notify_text(event.message, "status")
                    elif isinstance(event, StreamIncomplete):
                        if event.usage is not None:
                            self.cost_info = CostCalculator.calculate(model_for_cost, event.usage)
                            await self._notify_text(f"\n\n[{self.cost_info}]\n", "info")
                        reason_label = event.reason or "不明"
                        await self._notify_text(
                            f"\n[注意] 出力が途中で終了しました（理由: {reason_label}）。\n",
                            "error",
                        )
                    elif isinstance(event, StreamCancelled):
                        stream_cancelled = True
                        await self._notify_text(
                            "\n[キャンセル] サーバー側で生成がキャンセルされました。\n",
                            "error",
                        )
                    elif isinstance(event, StreamUsage):
                        self.cost_info = CostCalculator.calculate(model_for_cost, event)
                        _commit_reloaded_chain(model_for_cost)
                        await self._notify_text(f"\n\n[{self.cost_info}]\n", "info")
                        await self._notify()
                    elif isinstance(event, StreamError):
                        await self._notify_text(event.message, "error")
                if self.cancel_event.is_set() or stream_cancelled:
                    if self.cancel_event.is_set() and self.client and self._cancelled_response_id != response_id:
                        self._cancelled_response_id = response_id
                        await self.client.cancel_response(response_id)
                    _clear_reloadable_state()
            elif retrieved.status == "cancelled":
                _clear_reloadable_state()
                if retrieved.output_text:
                    await self._notify_text(retrieved.output_text, "ai_replace")
                detail = retrieved.error_message or retrieved.status
                await self._notify_text(f"\n[再読み込み結果] ステータス: {detail}\n", "error")
            elif retrieved.status == "incomplete":
                if retrieved.output_text:
                    await self._notify_text(retrieved.output_text, "ai_replace")
                if retrieved.usage:
                    self.cost_info = CostCalculator.calculate(model_for_cost, retrieved.usage)
                    await self._notify_text(f"\n\n[{self.cost_info}]\n", "info")
                reason = retrieved.incomplete_reason or "不明"
                await self._notify_text(
                    f"\n[注意] サーバー側の生成は途中で終了しています（理由: {reason}）。\n",
                    "error",
                )
            else:
                if retrieved.output_text:
                    await self._notify_text(retrieved.output_text, "ai_replace")
                detail = retrieved.error_message or retrieved.status
                await self._notify_text(f"\n[再読み込み結果] ステータス: {detail}\n", "error")
        except Exception as e:
            await self._notify_error(
                "再読み込みエラー", f"レスポンスの再読み込みに失敗しました:\n{translate_api_error(e)}"
            )
        finally:
            self._active_response_id = None
            self.is_processing = False
            self.status_message = "待機中"
            await self._notify()
