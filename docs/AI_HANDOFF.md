# AI Handoff Specification — SYUKATSU Support (v2.5.1)

## 1. Purpose & Runtime
- **Scope**: Windows/cross-platform desktop AI assistant analyzing corporate disclosure PDFs (e.g., 有価証券報告書) and OpenAI Vector Stores via the OpenAI Responses API (`/responses`), exporting Markdown reports to `.docx`/`.txt`.
- **Version**: `2.5.1` (`pyproject.toml`, `src/__init__.py` `APP_VERSION`, `installer.iss`; MSIX/PE 4-part `2.5.1.0` in `AppxManifest.xml`).
- **Stack**: Python `>=3.14`, `flet==1.1.4`, `flet-desktop==1.1.4`, `openai==2.15.0`, `pydantic>=2.0.0`, `cryptography`, `tenacity`, `structlog>=25.5.0`, `python-docx>=1.2.0`.
- **Dev/CI Tools**: `uv`, `pytest` (`--cov=src --cov-branch`), `pytest-asyncio`, `hypothesis`, `respx`, `ruff`, `mypy` (`strict = true`), `pyinstaller>=6.19.0`, `vulture>=2.16`.
- **Entrypoints**: `app.py` (GUI launcher & `--smoke-test [--smoke-test-report <path>]`), `src/app.py` (`main(page: ft.Page)`), `build.py` (PyInstaller `--onedir` + DPI manifest + PE checksum), `package_msix.py` (MSIX staging/validation/MakeAppx), `installer.iss` (Inno Setup 6).
- **Commands**:
  - Run: `uv run python app.py`
  - CI Gate (Stage 1): `uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest -q`
  - CI Workflow: `.github/workflows/ci.yml` (`astral-sh/setup-uv@v5` with `enable-cache: ${{ !env.ACT }}`, `uv sync --frozen`, `ruff`, `mypy .`, `pytest -q`)
  - Release Installer CI: `.github/workflows/release-installer.yml` (triggers on `release: [published]`, `workflow_dispatch`; verifies `pyproject.toml`/`APP_VERSION`/release tag parity)
  - MSIX CI: `.github/workflows/build-msix.yml` (triggers on `release: [published]`, `workflow_dispatch`)
- **Backup Exemption**: Per `AGENTS.md`, automated backup/ZIP integrity modules and backup UI are explicitly prohibited (stateless desktop client; `./data` holds only lightweight settings, prompts, key, and logs).

## 2. Architecture & Data Flow
```mermaid
flowchart TD
    Entry["app.py"] --> SrcApp["src/app.py"]
    SrcApp --> View["src/ui/app_view.py (SyukatsuSupportApp)"]
    View --> Panels["src/ui/panels.py"]
    View --> Dialogs["src/ui/dialogs.py"]
    View --> RagUI["src/ui/rag_manager.py"]
    View --> Saver["src/ui/report_saver.py"]
    View --> State["src/state.py (AppState)"]
    State --> Models["src/models.py"]
    State --> Prompts["src/core/prompts.py"]
    State --> Pricing["src/core/pricing.py"]
    State --> Security["src/infrastructure/security.py"]
    State --> LLMUC["src/application/usecases/llm_usecase.py"]
    State --> RAGUC["src/application/usecases/rag_usecase.py"]
    RagUI --> RAGUC
    LLMUC --> Client["src/infrastructure/openai_client.py"]
    RAGUC --> Client
    Client --> OpenAI["OpenAI Responses API / Vector Store"]
    Client --> Resilience["src/core/resilience.py"]
    State --> Errors["src/core/errors.py"]
    Saver --> Docx["src/core/docx_exporter.py"]
    Security --> DataDir["./data or %LOCALAPPDATA%/BottiLLC/SyukatsuSupport"]
    SrcApp --> Logger["src/core/logger.py"]
    Logger --> LogFile["data/logs/app.log"]
```

## 3. Module Boundaries & I/O Contracts
| File / Module | Responsibility | Inputs (Args / State) | Outputs / Return | Side Effects (DB / File / Session / Network) |
| :--- | :--- | :--- | :--- | :--- |
| `app.py` | Root entry point, `sys.path` setup, smoke test runner | `sys.argv` (`--smoke-test`, `--smoke-test-report`) | Exit code / JSON report | Launches Flet app or writes smoke report |
| `src/__init__.py` | Canonical version constant | None | `APP_VERSION: Final[str] = "2.5.1"` | None |
| `src/app.py` | Flet `main(page)` init & top-level error boundary | `ft.Page` | `None` | Calls `setup_logging()`, builds `SyukatsuSupportApp` |
| `src/models.py` | Pydantic v2 config (`app_version`, `validate_model_and_reasoning`), payload (`max_output_tokens >= 16`), stream event schemas (`StreamCancelled`, `StreamIncomplete.usage`, `StreamUsage >= 0`) | Raw dicts / model IDs / reasoning effort | Validated immutable/typed models | None |
| `src/state.py` | Reactive orchestrator (`AppState`), `build_input_messages`, `reloadable_response_id` / `reloadable_response_model`, race-safe `cancel_generation()`, Simple-mode direct isolation, `reset_conversation_chain()`, `shutdown()` | User actions, `UserConfig`, callbacks | Stream updates via `_notify` | Reads/saves config, invokes OpenAI via usecases |
| `src/application/usecases/llm_usecase.py` | Streaming analysis (`_iter_with_cancel` preserving `StreamResponseCreated` on simultaneous cancel), response retrieval, resume stream (`asyncio.shield` cleanup) | Request params, `response_id` | `AsyncIterator` of stream events / `RetrievedResponse` | Network via `OpenAIClient` |
| `src/application/usecases/rag_usecase.py` | Vector Store CRUD & file upload/indexing/delete (orphan cleanup on `BaseException`, `NotFoundError` idempotency) | Store IDs, file paths, names | Store/file metadata dicts | Network & local file read via `OpenAIClient` |
| `src/infrastructure/openai_client.py` | Async OpenAI SDK wrapper (`max_retries=0`, no retry on `_create_stream` or mutating/delete RAG ops, `resume_response_stream` premature-cutoff detection, paginated `list_files_in_store`, `poll_batch_status` fatal-error fast-fail & `file_counts.failed` check, `asyncio.to_thread` file read) | API key, payload, event streams | Typed stream events / API dicts | HTTPS to OpenAI API |
| `src/infrastructure/security.py` | `SecurityManager` (read-only `_load_existing_key()`, atomic `NamedTemporaryFile`), `ConfigManager` (version-mismatch migration, `.corrupt` quarantine) | Plaintext/ciphertext key, `UserConfig` | Encrypted/decrypted string, `UserConfig` | Reads/writes `.secret.key` and `config.json` |
| `src/core/utils.py` | Frozen/MSIX detection, path resolution, linear-time citation cleanup, odd/even backslash & UTF-16 surrogate-pair safe JSON extraction | Relative paths, raw text | Resolved `Path`, cleaned Markdown | OS API (`GetCurrentPackageFullName` on Windows) |
| `src/core/pricing.py` | Immutable `PRICING_TABLE` (data-driven `long_context_threshold=272_000`, `2.0x` input/cache, `1.5x` output), `calculate_max_output_tokens` (`math.isfinite`, min `16`), `CostCalculator` | `model_name`, `StreamUsage` | `int` token cap / formatted USD string | None |
| `src/core/prompts.py` | `PromptManager` loading `system_prompts.json` (primary → fallback, `load_error` guard) | Mode name | Prompt string / mode list | Reads `system_prompts.json` |
| `src/core/errors.py` | `mask_secrets()` & OpenAI/runtime exception translation (`server_error`, non-contradictory 429) to Japanese guidance | `Exception` | Masked user-facing Japanese message | None |
| `src/core/resilience.py` | Retry policy (`tenacity`) for non-billed idempotent read APIs only (flat `RateLimitError.body` & `organization_spend_limit_exceeded` aware) | Retryable exceptions | Decorator | Wait/retry backoff |
| `src/core/logger.py` | `structlog` + `_SafeRotatingFileHandler` + `_mask_secrets_processor` + resilient console fallback | Optional `log_file: Path` | Configured logger | Writes `logs/app.log` |
| `src/core/docx_exporter.py` | Atomic Markdown (H1–H6, fenced code, escaped `\|`, short 2nd-row sep, bold cells, XML 1.0 + surrogate/nonchar sanitization) to `.docx` | `markdown_text`, `output_path` | Writes DOCX file | Local atomic file write |
| `src/ui/app_view.py` | Main Flet view (`SyukatsuSupportApp`), `asyncio.to_thread` saves, re-entrancy guards, `last_ai_message` turn reset, `simple_api_btn` lock, window close/disconnect `shutdown()` | `ft.Page`, user events | Renders UI, dispatches to `AppState` | UI state, file pickers, async tasks |
| `src/ui/panels.py` | AppBar, Simple/Advanced/Right panel builders | `AppState`, callbacks | Widget dataclasses | UI construction |
| `src/ui/dialogs.py` | Modal dialogs with `on_dismiss` overlay cleanup & double-submit guards | `ft.Page`, callbacks | Displays `ft.AlertDialog` | UI state |
| `src/ui/rag_manager.py` | `RAGManagerDialog` with `current_store_file_count` sync, generation counters, `_is_closed` & task cancellation guards, masked `translate_api_error` status | `ft.Page`, `RAGUseCase` | Displays dialog | Network via `RAGUseCase`, file picker |
| `src/ui/report_saver.py` | Filename formatting & atomic `.docx`/`.txt`/error log saving (auto-creates parent dirs) | Content, `Path`, `fmt` | Writes file | Local atomic file write |
| `build.py` | PyInstaller `--onedir` (`build_exe.spec` prefers tracked root `system_prompts.json`), `parse_windows_version()`, `is_forbidden_package_path()` / `find_forbidden_package_files()`, DPI manifest, PE checksum, `TimeoutExpired`-safe smoke test | `pyproject.toml` | `dist/syukatsu-support/` | Subprocess, binary patch, file write |
| `package_msix.py` | MSIX manifest substitution, `validate_bundle_version()` (stale EXE guard), numeric SDK sort (`find_sdk_tool`), strict `--strict-identity` + `MakePri.exe` hard fail, layout/archive check | `AppxManifest.xml`, env vars | `dist/syukatsu-support.msix` | Subprocess (`MakeAppx.exe`/`MakePri.exe`), file write |

## 4. Data & State Schema
- **Data Directory (`src/core/utils.py::get_app_data_dir`)**:
  - Dev/test: `./data`
  - Frozen (PyInstaller/MSIX): `%LOCALAPPDATA%\BottiLLC\SyukatsuSupport`
- **Persistent Files**:
  - `config.json`: `UserConfig` JSON (`app_version`, `api_key` Fernet-encrypted, `view_mode`, `model`, `reasoning_effort`, `system_prompt_mode`, `last_response_id`, `last_response_model`, `active_pdf_path`, `analysis_method`, `current_vector_store_id`, `use_file_search`).
  - `.secret.key`: Fernet symmetric key file (auto-created by `SecurityManager`).
  - `system_prompts.json`: Mapping of analysis mode names (`財務分析`, `人的資本分析`, `志望動機検討`, etc.) to developer prompt strings.
  - `logs/app.log`: Structured application log.
- **Core Enums & Constants (`src/models.py`)**:
  - `ViewMode`: `SIMPLE = "simple"`, `ADVANCED = "advanced"`
  - `AnalysisMethod`: `DIRECT = "direct"`, `RAG = "rag"`
  - `ADVANCED_MODELS`: `("gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna")`
  - `HIGH_COST_MODELS`: `frozenset({"gpt-6.3-astra"})`
  - `REASONING_NONE_SUPPORTED_MODELS`: `frozenset({"gpt-6.1-terra", "gpt-6-luna"})`
  - `AppConfigDefaults`: `DEFAULT_MODEL = "gpt-6.2-sol"`, `DEFAULT_REASONING = "high"`, `DEFAULT_VIEW_MODE = ViewMode.SIMPLE`, `DEFAULT_MAX_OUTPUT_TOKENS = 128_000`
- **Pricing Constants (`src/core/pricing.py`)**:
  - `JPY_PER_USD = 160.0`, `DEFAULT_BUDGET_JPY = 300.0`, `ASTRA_BUDGET_JPY = 1_500.0`, `MODEL_MAX_OUTPUT_TOKENS = 128_000`
  - `CACHE_WRITE_30M_MULTIPLIER = 1.25`, `CACHE_WRITE_12H_MULTIPLIER = 2.5`

## 5. Design Invariants & Failure Boundaries
- **Version Single Source of Truth**: `pyproject.toml` (`version = "2.5.1"`), `src/__init__.py::APP_VERSION`, `installer.iss` (`MyAppVersion`), and `AppxManifest.xml` (`2.5.1.0`) MUST stay aligned. `build.py::parse_windows_version()` enforces strict 4-part uint16 format; `tests/test_packaging.py` enforces parity.
- **Model / Reasoning Interlock**: `UserConfig.validate_model_and_reasoning`, `ResponseRequestPayload.validate_model_and_reasoning`, and `supports_reasoning_none(model)` enforce that `reasoning.effort == "none"` is allowed only on `gpt-6.1-terra` and `gpt-6-luna`.
- **Developer Role Invariant**: `InputMessage.validate_developer_content` forbids `InputFileContent` in `developer` messages.
- **Explicit / Hybrid Prompt Caching (Immutable)**: `supports_explicit_prompt_cache(model)` enables Turn 1 explicit `prompt_cache_breakpoint` for `gpt-5.6*` and `gpt-6*` models, and intentionally uses `PromptCacheOptions(mode="implicit", ttl="30m")` so Turn 2+ automatic multi-turn caching remains active (do NOT change to `mode="explicit"`, which disables automatic caching).
- **Config Version Migration Policy (Immutable)**: Backward compatibility for old `config.json` settings is not required. When `app_version` in `config.json` is missing or differs from `APP_VERSION`, preserve only the decrypted `api_key`, reset all other settings to defaults, and re-save. `UserConfig.validate_model_and_reasoning` remains strict (`ValidationError`).
- **Zero-Retry Billing Safety (Immutable)**: `OpenAIClient._get_client()` MUST use `AsyncOpenAI(..., max_retries=0)`. Automatic retries on billed creation requests (`POST /responses` / `_create_stream`) are strictly prohibited on 429 / 5xx / timeout / disconnect; fail fast with a Japanese error message. Automatic retry is allowed only on non-billed idempotent read operations.
- **Disconnect Zero-Cost Reload & State Separation (Immutable)**: Separate `reloadable_response_id` (zero-cost reload) from `last_response_id` (next-turn chain). Commit chain state (`last_response_id`, `last_response_model`, `_last_sent_developer_prompt`, `_sent_file_ids`) only on `response.completed`; roll back on error or cancel. On disconnect, never issue a new billed request—guide the user to zero-cost reload (`ai_replace` in-place replacement) or emit a no-retry error.
- **Secret Exclusion in Packaging**: `build.py::find_forbidden_package_files()` and `package_msix.py` (`validate_staging_layout` / `validate_msix_archive`) reject case-insensitive `.secret.key`, `config.json`, `.env`, `.env.*`, `*.log`, `*.pfx`, `*.p12`, `*.pem` (except `_internal/certifi/cacert.pem`), `*.key`, `*.pyc`, and `__pycache__`.
- **MSIX Release Strictness**: `.github/workflows/build-msix.yml` runs `--strict-identity`, rejecting placeholder/empty `Identity`/`Publisher`/`PublisherDisplayName` values and missing `MakePri.exe`.
- **No Backup Subsystem**: Do not introduce `backup_manager.py`, ZIP backups, or backup UI controls (`AGENTS.md`).

## 6. Debug Checkpoints
- **Logs**: `./data/logs/app.log` (dev) or `%LOCALAPPDATA%\BottiLLC\SyukatsuSupport\logs\app.log` (frozen).
- **Smoke Test**: `uv run python app.py --smoke-test --smoke-test-report <path>` verifies packaged/runtime startup without manual GUI interaction.
- **High-Risk Boundaries**:
  - OpenAI Responses API streaming & resume (`src/infrastructure/openai_client.py`, `src/application/usecases/llm_usecase.py`)
  - Citation marker stripping vs valid `[P.xx 【...】]` references (`src/core/utils.py::clean_citation_markers`)
  - MSIX manifest & staging validation (`package_msix.py`, `tests/test_packaging.py`)
- **Minimal Repro / Verification**:
  - `uv run pytest tests/test_packaging.py -q` (version & MSIX invariants)
  - `uv run pytest -q` (full test suite with branch coverage)
