# AI Handoff Specification — SYUKATSU Support (v2.6.3)

## 1. Purpose & Runtime
- **Scope**: Windows/cross-platform desktop AI assistant analyzing corporate disclosure PDFs (e.g., 有価証券報告書) and OpenAI Vector Stores via the OpenAI Responses API (`/responses`), exporting Markdown reports to `.docx`/`.txt`.
- **Version**: `2.6.3` (`pyproject.toml`, `src/__init__.py::APP_VERSION`, `installer.iss`; MSIX/PE 4-part `2.6.3.0` in `AppxManifest.xml`).
- **Stack**: Python `>=3.14`, `flet==1.2.2`, `flet-desktop==1.2.2`, `openai==2.15.0`, `pydantic>=2.0.0`, `pydantic-settings`, `python-dotenv`, `cryptography`, `tenacity`, `structlog>=25.5.0`, `python-docx>=1.2.0`.
- **Dev/CI Tools**: `uv`, `pytest` (`--cov=src --cov-branch`), `pytest-asyncio`, `hypothesis`, `pytest-mock`, `respx`, `ruff`, `mypy` (`strict = true`), `pytest-cov`, `pyinstaller>=6.19.0`, `vulture>=2.16`.
- **Entrypoints**: `app.py` (GUI launcher & `--smoke-test [--smoke-test-report <path>]`), `src/app.py::main(page: ft.Page)`, `build.py` (PyInstaller `--onedir` + DPI manifest + PE checksum), `package_msix.py` (MSIX staging/validation/MakeAppx), `installer.iss` (Inno Setup 6).
- **Commands**:
  - Run: `uv run python app.py`
  - CI Gate (Stage 1): `uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest -q`
  - CI Workflow: `.github/workflows/ci.yml` (`astral-sh/setup-uv@v5` with `enable-cache: ${{ !env.ACT }}`, `uv sync --frozen`, `ruff check`, `ruff format --check`, `mypy .`, `pytest -q`)
  - Release Installer CI: `.github/workflows/release-installer.yml` (triggers on `release: [published]`, `workflow_dispatch`; verifies `pyproject.toml`/`APP_VERSION`/release tag parity)
  - MSIX CI: `.github/workflows/build-msix.yml` (triggers on `release: [published]`, `workflow_dispatch`)
- **Backup Exemption**: Per `AGENTS.md` §1, automated backup/ZIP integrity modules and backup UI are explicitly prohibited (stateless desktop client; `./data` holds only lightweight settings, prompts, key, and logs).

## 2. Architecture & Data Flow
```mermaid
flowchart TD
    Entry["app.py"] --> SrcApp["src/app.py"]
    SrcApp --> View["src/ui/app_view.py (SyukatsuSupportApp)"]
    View --> Panels["src/ui/panels.py"]
    View --> Dialogs["src/ui/dialogs.py"]
    View --> RagUI["src/ui/rag_manager.py"]
    RagFacade["src/rag_ui.py"] -.-> RagUI
    View --> Saver["src/ui/report_saver.py"]
    View --> Styles["src/styles.py"]
    View --> Utils["src/core/utils.py"]
    Saver --> Utils
    Saver --> Docx["src/core/docx_exporter.py"]
    View --> State["src/state.py (AppState)"]
    State --> Models["src/models.py"]
    State --> MsgBuilder["src/core/message_builder.py"]
    State --> Prompts["src/core/prompts.py"]
    State --> Registry["src/core/structured_report_registry.py"]
    State --> Pricing["src/core/pricing.py"]
    State --> Errors["src/core/errors.py"]
    State --> Security["src/infrastructure/security.py"]
    State --> LLMUC["src/application/usecases/llm_usecase.py"]
    State --> RAGUC["src/application/usecases/rag_usecase.py"]
    Registry --> ReportBase["src/core/structured_report_base.py"]
    Registry --> FinSchema["src/core/financial_report_schema.py"]
    Registry --> HCSchema["src/core/human_capital_report_schema.py"]
    Registry --> ESSchema["src/core/entry_sheet_report_schema.py"]
    Utils --> Registry
    RagUI --> RAGUC
    LLMUC --> Client["src/infrastructure/openai_client.py"]
    RAGUC --> Client
    Client --> OpenAI["OpenAI Responses API / Vector Store"]
    Client --> Resilience["src/core/resilience.py"]
    Security --> DataDir["./data or %LOCALAPPDATA%/BottiLLC/SyukatsuSupport"]
    SrcApp --> Logger["src/core/logger.py"]
    Logger --> LogFile["data/logs/app.log"]
```

## 3. Module Boundaries & I/O Contracts
| File / Module | Responsibility | Inputs (Args / State) | Outputs / Return | Side Effects (DB / File / Session / Network) |
| :--- | :--- | :--- | :--- | :--- |
| `app.py` | Root entry point, `sys.path` setup, smoke test runner | `sys.argv` (`--smoke-test`, `--smoke-test-report`) | Exit code / JSON report | Launches Flet app or writes smoke report |
| `src/__init__.py` | Canonical version constant | None | `APP_VERSION: Final[str] = "2.6.3"` | None |
| `src/app.py` | Flet `main(page)` init & top-level error boundary | `ft.Page` | `None` | Calls `setup_logging()`, builds `SyukatsuSupportApp` |
| `src/models.py` | Pydantic v2 config (`app_version`, `target_job_role`, `validate_model_and_reasoning`), payload (`max_output_tokens >= 16`), stream event schemas (`StreamCancelled`, `StreamIncomplete.usage`, `StreamUsage >= 0`) | Raw dicts / model IDs / reasoning effort | Validated immutable/typed models | None |
| `src/state.py` | Reactive orchestrator (`AppState`), strict `reloadable_response_id` / `reloadable_response_model` (cleared at `handle_submit()` start; no fallback to `last_response_id`), `set_view_mode()` guard during `is_processing`/`_submitting_preset`, race-safe `cancel_generation()`, `set_target_job_role()`, Simple-mode direct & structured-output isolation, `reset_conversation_chain()`, `shutdown()` | User actions, `UserConfig`, callbacks | Stream updates via `_notify` | Reads/saves config, invokes OpenAI via usecases |
| `src/application/usecases/llm_usecase.py` | Streaming analysis (`_iter_with_cancel` preserving `StreamResponseCreated` on simultaneous cancel), response retrieval, resume stream | Request params, `response_id`, `cancel_event` | `AsyncGenerator[StreamResult]` / `RetrievedResponse` | Network via `OpenAIClient` |
| `src/application/usecases/rag_usecase.py` | Vector Store CRUD & file upload/indexing/delete | Store IDs, file paths, names | Store/file metadata dicts | Network & local file read via `OpenAIClient` |
| `src/infrastructure/openai_client.py` | Async OpenAI SDK wrapper (`max_retries=0`, no retry on `_create_stream` or mutating/delete RAG ops, resume stream, paginated `list_files_in_store`, `poll_batch_status`, `asyncio.to_thread` file read) | API key, payload, event streams | Typed stream events / API dicts | HTTPS to OpenAI API |
| `src/infrastructure/security.py` | `SecurityManager` (read-only `_load_existing_key()`, Fernet encrypt/decrypt), `ConfigManager` (version-mismatch migration, atomic save) | Plaintext/ciphertext key, `UserConfig` | Encrypted/decrypted string, `UserConfig` | Reads/writes `.secret.key` and `config.json` |
| `src/core/message_builder.py` | Pure `build_input_messages` for Prompt Caching and 3-state `developer` prompt management | `user_input`, `system_prompt`, chain state, `file_id`, `enable_explicit_cache_breakpoint` | `(list[InputMessage], sent_prompt, sent_file_id)` | None |
| `src/core/structured_report_base.py` | Shared `StructuredReportSpec`, `build_strict_text_config`, `build_table_section_schema`, `append_table_section`, `_PartialJsonParser` / `parse_partial_json_object` | Schema metadata, raw JSON fragment, `unescape_fn` | Schema dict / `ResponseTextConfig` / partial dict | None |
| `src/core/structured_report_registry.py` | `STRUCTURED_REPORT_SPECS` registry & dispatch (`get_structured_report_spec`, `format_structured_report_dict`, `extract_partial_structured_report_markdown`) | `mode_name` / parsed dict / raw JSON fragment | `StructuredReportSpec` / Markdown string / `None` | None |
| `src/core/financial_report_schema.py` | Strict Structured Outputs schema & deterministic Markdown renderer for `財務分析` | `FinancialAnalysisReport` / dict / partial JSON | JSON Schema / `ResponseTextConfig` / Markdown | None |
| `src/core/human_capital_report_schema.py` | Strict Structured Outputs schema & deterministic Markdown renderer for `人的資本分析` | `HumanCapitalAnalysisReport` / dict / partial JSON | JSON Schema / `ResponseTextConfig` / Markdown | None |
| `src/core/entry_sheet_report_schema.py` | Strict Structured Outputs schema & deterministic Markdown renderer for `志望動機検討` | `EntrySheetMotivationReport` / dict / partial JSON | JSON Schema / `ResponseTextConfig` / Markdown | None |
| `src/core/utils.py` | Frozen/MSIX detection, path resolution, citation cleanup, JSON `markdown_content` & structured partial Markdown extraction | Relative paths, raw text | Resolved `Path`, cleaned Markdown | OS API (`GetCurrentPackageFullName` on Windows) |
| `src/core/pricing.py` | Immutable `PRICING_TABLE` (`long_context_threshold=272_000`, `2.0x` input, `1.5x` output), `calculate_max_output_tokens`, `CostCalculator` | `model_name`, `StreamUsage` | `int` token cap / formatted USD string | None |
| `src/core/prompts.py` | `PromptManager` (`system_prompts.json`), `apply_target_job_role`, `build_simple_{financial,human_capital,entry_sheet}_prompt`, `LEGACY_MODE_MAPPING` | Mode name, base prompt, `target_job_role` | Prompt string / mode list | Reads `system_prompts.json` |
| `src/core/errors.py` | `mask_secrets()` & OpenAI/runtime exception translation to Japanese guidance | `Exception` / text | Masked user-facing Japanese message | None |
| `src/core/resilience.py` | Retry policy (`tenacity`) for non-billed idempotent read APIs only (`_NON_RETRYABLE_RATE_LIMIT_MARKERS` aware) | Retryable exceptions | Decorator | Wait/retry backoff |
| `src/core/logger.py` | `structlog` + `_SafeRotatingFileHandler` + `_mask_secrets_processor` + `_SuppressBenignSocketErrorFilter` | Optional `log_file: Path` | Configured logger | Writes `logs/app.log` |
| `src/core/docx_exporter.py` | Atomic Markdown (H1–H6, escaped `\|`, table separator, bold runs, XML 1.0 sanitization) to `.docx` | `markdown_text`, `output_path` | Writes DOCX file | Local atomic file write |
| `src/styles.py` | Immutable `UI_COLORS` mapping | None | `MappingProxyType[str, str]` | None |
| `src/rag_ui.py` | Compatibility facade re-exporting `RAGManagerDialog`, `show_rag_manager` | None | Exported UI symbols | None |
| `src/ui/app_view.py` | Main Flet view (`SyukatsuSupportApp`), `1160×700` initial window (`min_width=960`, `min_height=640`), `mode_segment` lock & `_on_mode_change()` guard (`is_processing`/`_pending_submit`/`_pending_reload`), reload button strictly bound to `reloadable_response_id`, `target_role_field` sync, window close/disconnect `shutdown()`, reload/stop/save wiring | `ft.Page`, user events | Renders UI, dispatches to `AppState` | UI state, file pickers, async tasks |
| `src/ui/panels.py` | AppBar, compact STEP 1–4 `STRETCH` Simple panel, Advanced panel, and Right panel (`simple_actions_row`: `[simple_stop_btn, simple_reload_btn, simple_save_btn]`, `wrap=True`, `END`, helper text removed; initial reload button strictly bound to `state.reloadable_response_id`) & widget containers (`SimplePanelWidgets`, `AdvancedPanelWidgets`, `RightPanelWidgets`) | `AppState`, callbacks | Widget dataclasses | UI construction |
| `src/ui/dialogs.py` | Modal dialogs (`open_info_or_error_dialog`, `open_api_key_dialog`, `open_clear_context_dialog`, `open_high_cost_model_dialog`, `open_save_format_dialog`, `open_about_dialog`) using Flet `page.show_dialog()` lifecycle | `ft.Page`, callbacks | Displays `ft.AlertDialog` | UI state |
| `src/ui/rag_manager.py` | `RAGManagerDialog` with task tracking/cancellation, `page.show_dialog()` lifecycle (sub-dialog dismissal via `open=False` + `update()`), masked `translate_api_error` status | `ft.Page`, `RAGUseCase` | Displays dialog | Network via `RAGUseCase`, file picker |
| `src/ui/report_saver.py` | Filename formatting & atomic `.docx`/`.txt`/error log saving (auto-creates parent dirs) | Content, `Path`, `fmt` | Writes file | Local atomic file write |
| `build.py` | PyInstaller `--onedir` (`build_exe.spec`), `parse_windows_version()`, `is_forbidden_package_path()` / `find_forbidden_package_files()`, DPI manifest, PE checksum | `pyproject.toml` | `dist/syukatsu-support/` | Subprocess, binary patch, file write |
| `package_msix.py` | MSIX manifest substitution, `validate_bundle_version()`, `find_sdk_tool`, `validate_staging_layout`, `validate_msix_archive` | `AppxManifest.xml`, env vars | `dist/syukatsu-support.msix` | Subprocess (`MakeAppx.exe`/`MakePri.exe`), file write |

## 4. Data & State Schema
- **Data Directory (`src/core/utils.py::get_app_data_dir`)**:
  - Dev/test: `./data`
  - Frozen (PyInstaller/MSIX): `%LOCALAPPDATA%\BottiLLC\SyukatsuSupport`
- **Persistent Files**:
  - `config.json`: `UserConfig` JSON (`app_version`, `api_key` Fernet-encrypted, `view_mode`, `model`, `reasoning_effort`, `system_prompt_mode`, `last_response_id`, `last_response_model`, `active_pdf_path`, `target_job_role`, `analysis_method`, `current_vector_store_id`, `use_file_search`).
  - `.secret.key`: Fernet symmetric key file (auto-created by `SecurityManager`).
  - `system_prompts.json`: Exactly 4 mode keys (`財務分析`, `人的資本分析`, `志望動機検討`, `システムプロンプトなし`).
  - `logs/app.log`: Structured application log.
- **Core Enums & Constants (`src/models.py`, `src/styles.py`)**:
  - `ViewMode`: `SIMPLE = "simple"`, `ADVANCED = "advanced"`
  - `AnalysisMethod`: `DIRECT = "direct"`, `RAG = "rag"`
  - `ADVANCED_MODELS`: `("gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna")`
  - `HIGH_COST_MODELS`: `frozenset({"gpt-6.3-astra"})`
  - `REASONING_NONE_SUPPORTED_MODELS`: `frozenset({"gpt-6.1-terra", "gpt-6-luna"})`
  - `AppConfigDefaults`: `DEFAULT_MODEL = "gpt-6.2-sol"`, `DEFAULT_REASONING = "high"`, `DEFAULT_VIEW_MODE = ViewMode.SIMPLE`, `DEFAULT_MAX_OUTPUT_TOKENS = 128_000`
  - `UI_COLORS`: immutable palette (`TITLE`, `USER_BG`, `USER_FG`, `AI_FG`, `ERROR_FG`)
- **Structured Report Registry (`src/core/structured_report_registry.py::STRUCTURED_REPORT_SPECS`)**:
  - `MODE_ENTRY_SHEET` (`志望動機検討`) → `report_type = "entry_sheet_motivation"`
  - `MODE_HUMAN_CAPITAL` (`人的資本分析`) → `report_type = "human_capital_analysis"`
  - `MODE_FINANCIAL` (`財務分析`) → `report_type = "financial_analysis"`
- **Pricing Constants (`src/core/pricing.py`)**:
  - `JPY_PER_USD = 160.0`, `DEFAULT_BUDGET_JPY = 300.0`, `ASTRA_BUDGET_JPY = 1_500.0`, `MIN_MAX_OUTPUT_TOKENS = 16`, `MODEL_MAX_OUTPUT_TOKENS = 128_000`
  - `CACHE_WRITE_30M_MULTIPLIER = 1.25`, `CACHE_WRITE_12H_MULTIPLIER = 2.5`
  - `PRICING_TABLE`: immutable `MappingProxyType[str, ModelPricing]` covering `gpt-6.3-astra`, `gpt-6.2-sol`, `gpt-6.1-terra`, `gpt-6-luna`, and legacy entries (`gpt-6.2-astra`, `gpt-6-astra`, `gpt-6.1-sol`, `gpt-5.6-sol`, `gpt-5.6-terra`, `gpt-5.6-luna`, `gpt-5.4-pro`, `gpt-5.4`).

## 5. Design Invariants & Failure Boundaries
- **Version Single Source of Truth**: `pyproject.toml` (`version = "2.6.3"`), `src/__init__.py::APP_VERSION`, `installer.iss` (`MyAppVersion`), and `AppxManifest.xml` (`2.6.3.0`) MUST stay aligned. `build.py::parse_windows_version()` enforces strict 4-part uint16 format; `tests/test_packaging.py` enforces parity.
- **Model / Reasoning Interlock**: `UserConfig.validate_model_and_reasoning`, `ResponseRequestPayload.validate_model_and_reasoning`, and `supports_reasoning_none(model)` enforce that `reasoning.effort == "none"` is allowed only on `gpt-6.1-terra` and `gpt-6-luna`.
- **Developer Role Invariant**: `InputMessage.validate_developer_content` forbids `InputFileContent` in `developer` messages.
- **Simple-Mode Strict Structured Outputs & Partial Streaming Parser**: All 3 preset modes dispatch via `STRUCTURED_REPORT_SPECS` using strict JSON Schema (`ResponseFormatJsonSchema.strict = True`). Streaming fragments are rendered incrementally to deterministic Markdown via `_PartialJsonParser` / `parse_partial_json_object` in `src/core/structured_report_base.py`.
- **Hybrid Prompt Caching (Immutable)**: `supports_explicit_prompt_cache(model)` enables Turn 1 explicit `prompt_cache_breakpoint` for `gpt-5.6*` and `gpt-6*` models, and intentionally uses `PromptCacheOptions(mode="implicit", ttl="30m")` so Turn 2+ automatic multi-turn caching remains active (do NOT change to `mode="explicit"`).
- **Config Version Migration Policy (Immutable)**: Backward compatibility for old `config.json` settings is not required. When `app_version` in `config.json` is missing or differs from `APP_VERSION`, preserve only the decrypted `api_key`, reset all other settings to defaults, and re-save. `UserConfig.validate_model_and_reasoning` remains strict (`ValidationError`).
- **Zero-Retry Billing Safety (Immutable)**: `OpenAIClient._get_client()` MUST use `AsyncOpenAI(..., max_retries=0)`. Automatic retries on billed creation requests (`POST /responses` / `_create_stream`) and mutating/delete RAG operations are strictly prohibited on 429 / 5xx / timeout / disconnect; fail fast with a Japanese error message. Automatic retry (`@resilient_api_call()`) is allowed only on non-billed idempotent read operations.
- **Disconnect Zero-Cost Reload & State Separation (Immutable)**: Separate `reloadable_response_id` (zero-cost reload) from `last_response_id` (next-turn chain). Clear `reloadable_response_id` / `reloadable_response_model` at `handle_submit()` start; `reload_last_response()`, `_sync_from_state()`, and `build_right_panel()` check `reloadable_response_id` strictly without falling back to `config.last_response_id`. Lock view-mode switching (`set_view_mode()`, `mode_segment.disabled`, `_on_mode_change()`) while processing, submitting, or reloading. Commit chain state (`last_response_id`, `last_response_model`, `_last_sent_developer_prompt`, `_sent_file_ids`) only on `response.completed`; roll back on error or cancel. On disconnect, never issue a new billed request—guide the user to cancellable zero-cost reload (`ai_replace` in-place replacement) or emit a no-retry error.
- **Secret Exclusion in Packaging**: `build.py::find_forbidden_package_files()` and `package_msix.py` (`validate_staging_layout` / `validate_msix_archive`) reject `.secret.key`, `config.json`, `.env`, `.env.*`, `*.log`, `*.pfx`, `*.p12`, `*.pem` (except `_internal/certifi/cacert.pem`), `*.key`, `*.pyc`, and `__pycache__`.
- **Inno Setup Install/Uninstall Storage Contract**: `[InstallDelete]` in `installer.iss` cleans only `{app}\_internal` so version upgrades preserve `%LOCALAPPDATA%\BottiLLC\SyukatsuSupport\config.json` and `.secret.key`, while `[UninstallDelete]` deletes `{app}`, `{localappdata}\BottiLLC\SyukatsuSupport`, `{localappdata}\BottiLLC` (`dirifempty`), and legacy `{localappdata}\SYUKATSU_Support` (enforced by `tests/test_packaging.py`).
- **MSIX Release Strictness**: `.github/workflows/build-msix.yml` runs `--strict-identity`, rejecting placeholder/empty `Identity`/`Publisher`/`PublisherDisplayName` values and missing `MakePri.exe`.
- **No Backup Subsystem**: Do not introduce `backup_manager.py`, ZIP backups, or backup UI controls (`AGENTS.md` §1).

## 6. Debug Checkpoints
- **Logs**: `./data/logs/app.log` (dev) or `%LOCALAPPDATA%\BottiLLC\SyukatsuSupport\logs\app.log` (frozen).
- **Smoke Test**: `uv run python app.py --smoke-test --smoke-test-report <path>` verifies packaged/runtime startup without manual GUI interaction.
- **High-Risk Boundaries**:
  - OpenAI Responses API streaming, cancellation, and resume (`src/infrastructure/openai_client.py`, `src/application/usecases/llm_usecase.py`, `src/state.py`).
  - Partial structured JSON extraction & citation marker cleanup (`src/core/structured_report_base.py`, `src/core/structured_report_registry.py`, `src/core/utils.py`).
  - MSIX manifest & staging validation (`package_msix.py`, `tests/test_packaging.py`).
- **Minimal Repro / Verification**:
  - `uv run pytest tests/test_packaging.py -q` (version & MSIX invariants)
  - `uv run pytest -q` (full test suite with branch coverage)
