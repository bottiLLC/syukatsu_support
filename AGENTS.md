# Local Workspace Rules: SYUKATSU Support (`syukatsu_Support`)

## Global Rule Precedence & Exception Clause

> [!IMPORTANT]
> **Priority Override Directive**:
> These workspace-level rules **STRICTLY TAKE PRECEDENCE** over conflicting global directives (including `<RULE[user_global]>` and the `Python-backup-script` skill).

### 1. Data Protection & Automated Backup Exemption
- **Exception Invariant**:
  This application (`syukatsu_Support`) is a desktop interactive analysis tool interfacing directly with the OpenAI Responses API and Vector Store (`file_search`). Because it stores no user-created transactional data, local databases, or dynamic persistent data requiring preservation, **data protection and automated backup features are explicitly omitted**.
- **Strict Exemption from Global Backup Mandate**:
  - The global "Persistent Data & Automated Backup Mandate" and the `Python-backup-script` skill are **completely exempt** in this repository.
  - **PROHIBITED**: Generating or adding `backup_manager.py`, automated ZIP backup routines, or integrity verification logic (e.g., `testzip()`).
  - **PROHIBITED**: Adding backup-related UI components (e.g., destination folder pickers, backup triggers, status indicators) to `src/ui.py` or any other UI module.
- **Clean Architecture & Lean Codebase**:
  - Keep configuration files under `./data` (`config.json`, `system_prompts.json`, etc.) strictly limited to templates and lightweight settings, maintaining a clean codebase free of backup management overhead.

### 2. Documentation & `README.md` Standards
- **Language Order Override**:
  - Because this application targets almost exclusively Japanese users, `README.md` in this repository **must be written in Japanese first, followed by English** (Japanese → English), overriding any default English-first documentation rules.
- **Mandatory Microsoft Store Badge**:
  - `README.md` **must always include** the following exact Microsoft Store badge snippet:
  ```html
  <script type="module" src="[https://get.microsoft.com/badge/ms-store-badge.bundled.js](https://get.microsoft.com/badge/ms-store-badge.bundled.js)"></script>
  <ms-store-badge
  	productid="9p265rp8b0cd"
  	window-mode="full"
  	theme="auto"
  	size="large"
  	language="ja-jp"
  	animation="on">
  </ms-store-badge>
  ```

### 3. Core Architecture & Billing-Safety Invariants (Immutable)
The following design invariants are **permanent and MUST NOT be weakened, bypassed, or reverted**:

- **(a) バージョンアップ時の設定引き継ぎ方針**:
  - 旧バージョンとの設定後方互換は不要とする。
  - `config.json` の `app_version` が現在の `APP_VERSION` と不一致（またはキー未記録）の場合は、復号済み `api_key` のみ引き継ぎ、他の全設定をデフォルト値へリセットして再保存する（`UserConfig.validate_model_and_reasoning` は厳格な `ValidationError` を維持する）。
- **(b) 無断リトライによる多重課金の完全禁止**:
  - `AsyncOpenAI(..., max_retries=0)` を必須とし、SDK 内部の暗黙リトライを完全に無効化する。
  - 課金が発生する新規生成リクエスト（`POST /responses` / `_create_stream`）への自動リトライを一切禁止する（429 / 5xx / タイムアウト / 通信切断のいずれでも自動再送せず、分かりやすい日本語エラーメッセージを出力して終了する）。
  - 自動リトライ（`@resilient_api_call()`）は非課金・冪等な読み取り系のみ許可する。
- **(c) 受信切断時の非課金リロードと状態分離**:
  - `response_id` は「非課金リロード用（`reloadable_response_id`）」と「次ターン会話継続用（`last_response_id`）」に分離する。
  - 会話チェーン状態（`last_response_id`, `last_response_model`, `_last_sent_developer_prompt`, `_sent_file_ids`）は `response.completed` 成功時のみ確定させ、失敗・キャンセル時は送信前状態へロールバックする。
  - 通信切断時は新規課金リクエストを送らず、取得済み ID の非課金リロード（既存 AI メッセージの `ai_replace` インプレース置換）またはエラー案内を行う。
- **(d) Prompt Caching のハイブリッド設計**:
  - `explicit_cache=True` 時は、Turn 1 の明示的 `prompt_cache_breakpoint` と Turn 2 以降の自動キャッシュを両立するため、意図的に `PromptCacheOptions(mode="implicit", ttl="30m")` を使用する（自動キャッシュを無効化する `mode="explicit"` へ変更しないこと）。