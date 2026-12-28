"""Prompt Caching と developer プロンプト3状態管理に基づく純粋な入力メッセージ構築モジュール。"""

from __future__ import annotations

from src.core.prompts import NO_PROMPT_RESET_INSTRUCTION, SHARED_BASE_PROMPT
from src.models import InputFileContent, InputMessage, InputTextContent, PromptCacheBreakpoint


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
