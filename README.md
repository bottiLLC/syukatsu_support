# SYUKATSU Support

OpenAI Responses API を活用し、有価証券報告書等の企業開示資料から財務・人的資本・志望動機戦略レポートを生成する Flet 製デスクトップ AI アシスタント。

![Python](https://img.shields.io/badge/python-3.14-blue.svg)
![Code Style: Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)
![Type Checked: mypy](https://www.mypy-lang.org/static/mypy_badge.svg)
![Flet](https://img.shields.io/badge/Flet-1.1.4-blue.svg)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-e92063.svg)
![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)

<script type="module" src="https://get.microsoft.com/badge/ms-store-badge.bundled.js"></script>
<ms-store-badge
	productid="9p265rp8b0cd"
	window-mode="full"
	theme="auto"
	size="large"
	language="ja-jp"
	animation="on">
</ms-store-badge>

[日本語](#japanese) | [English](#english)

---

<a id="japanese"></a>

## 日本語

### 概要

**SYUKATSU Support (v2.4.2)** は、有価証券報告書等の開示資料や企業ドキュメントを **OpenAI Responses API**（`/responses`）で分析し、財務・人的資本・志望動機戦略レポートを生成する **Flet** 製デスクトップアプリケーションです。初心者向けの**かんたんモード**（ワンクリック定型3大分析）と、モデル・推論強度・システムプロンプト・分析方式（直接PDF分析 / RAG）を細かく制御できる**詳細モード**を備えています。

#### 主な機能
- **かんたんモードと定型3大分析**: `財務分析`・`人的資本分析`・`志望動機検討` のワンクリック実行に対応。分析ごとにコンテキストを初期化し、独立したレポートを生成します。
- **次世代推論モデルと動的インターロック**: `gpt-6.2-astra`（高額利用時の確認モーダル付き）、`gpt-6.2-sol`、`gpt-6-luna` に対応し、モデルごとに有効な推論強度（`none`〜`max`）を動的に切り替えます。
- **Responses API と 2 つの分析方式**:
  - **直接分析 (`direct`)**: 選択した有価証券報告書 PDF の全文を対象とした直接分析（No-RAG）。
  - **RAG (`rag`)**: OpenAI Vector Store（`file_search`）を用いた横断検索分析および内蔵ナレッジベース管理画面。
- **APIキーのローカル暗号化保存**: `cryptography`（Fernet）により API キーを暗号化し、`./data/.secret.key` と `./data/config.json` に分離保存します。
- **レポート出力・日本語エラーガイダンス**: 生成された Markdown レポートの Word（`.docx`）/ テキスト（`.txt`）出力、および OpenAI API エラー（401, 429, 503 等）の日本語対処ガイダンスを搭載しています。
- **Windows Store (MSIX) パッケージング**: `AppxManifest.xml`、`build_exe.spec`、`package_msix.py` によるネイティブ Win32 / MSIX パッケージ生成に対応しています。

### システムアーキテクチャ

```mermaid
flowchart LR
    UI["Flet デスクトップUI (src/ui/app_view.py, panels.py, dialogs.py)"] --> State["AppState (src/state.py)"]
    State --> Models["Pydantic v2 モデル (src/models.py)"]
    State --> LLM["LLM ユースケース (src/application/usecases/llm_usecase.py)"]
    State --> RAG["RAG ユースケース (src/application/usecases/rag_usecase.py)"]
    LLM --> Client["OpenAI クライアント (src/infrastructure/openai_client.py)"]
    RAG --> Client
    Client --> API["OpenAI Responses API / Vector Store"]
    State --> Security["Fernet 暗号化 (src/infrastructure/security.py)"]
    Security --> DataDir["分離されたローカル設定領域 (./data/)"]
    UI --> Exporter["レポート保存・DOCX出力 (src/core/docx_exporter.py)"]
```

### ディレクトリ構成

軽量な設定ファイル、暗号化キー、プロンプトテンプレート、ログ等はすべて `./data` 配下に隔離されています。

```text
syukatsu_Support/
├── app.py                          # ルートエントリーポイント（sys.path 決定論的解決）
├── run.bat                         # Windows 自動起動ランチャー（uv / .venv 自動構築）
├── run.command                     # macOS / Linux 自動起動ランチャー
├── pyproject.toml                  # プロジェクト定義・依存関係・Ruff/mypy/pytest 設定
├── package_msix.py                 # Windows Store 用 MSIX 生成スクリプト
├── AppxManifest.xml                # UWP / Desktop Bridge マニフェスト
├── data/                           # 隔離されたローカル設定・ログディレクトリ
│   ├── config.json                 # 暗号化済み API キーおよびユーザー設定
│   ├── system_prompts.json         # 分析モード別システムプロンプト定義
│   ├── .secret.key                 # ローカル Fernet 暗号化キー
│   └── logs/                       # 構造化アプリケーションログ (app.log)
├── src/
│   ├── app.py                      # Flet main() 初期化・起動エラーハンドリング
│   ├── models.py                   # Pydantic v2 スキーマ (UserConfig, ViewMode, AnalysisMethod)
│   ├── state.py                    # リアクティブ状態管理 (AppState)
│   ├── styles.py                   # 共通 UI カラー定数
│   ├── application/usecases/       # LLM ストリーミング・RAG Vector Store ユースケース
│   ├── core/                       # プロンプト・料金計算・エラー変換・ロガー・DOCX出力
│   ├── infrastructure/             # OpenAI API クライアント・Fernet 暗号化アダプタ
│   └── ui/                         # メイン画面・パネル・ダイアログ・RAG管理・保存UI
└── tests/                          # 単体・UI テスト群 (pytest + hypothesis + respx)
```

### セットアップと実行方法

#### 方法 1: `uv` を使用する場合（推奨）
```bash
uv sync
uv run python app.py
```

#### 方法 2: 自動起動ランチャーを使用する場合（Python のみ導入済みの環境向け）
- **Windows**: `run.bat` をダブルクリック（未導入の場合は `uv` を自動導入し、`.venv` 同期後に `app.py` を起動します）。
- **macOS / Linux**: `./run.command` を実行します。

#### 方法 3: 標準 `.venv` を使用する場合（フォールバック）
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -e .
python app.py
```

#### 開発・検証・パッケージングコマンド
```bash
uv run ruff check .          # 静的リント
uv run mypy .                # 厳格型チェック
uv run pytest -q             # テストおよびカバレッジ実行
uv run python package_msix.py # Windows Store 用 MSIX パッケージ生成
```

### 環境変数

| 環境変数名 | デフォルト / 設定例 | 説明 |
| :--- | :--- | :--- |
| `OPENAI_API_KEY` | `sk-proj-...` | OpenAI API 接続用シークレットキー。未設定時はアプリ GUI から暗号化登録可能。 |
| `APP_LOG_LEVEL` | `INFO` | アプリケーションのログ出力レベル（`DEBUG`, `INFO`, `WARNING`, `ERROR`）。 |

### 制限事項と既知のトレードオフ
- **API 従量課金とコスト管理**: `gpt-6.2-astra` による大規模 PDF の深い推論（`max`/`xhigh`）は大量のトークンを消費します。画面下部にリアルタイム概算コスト（USD）が表示されますが、OpenAI ダッシュボードでの利用上限設定を併用してください。
- **推論強度 `none` の制約**: OpenAI 仕様に基づき、`gpt-6.2-astra` および `gpt-6.2-sol` では `none` 推論強度は利用できません（`gpt-6-luna` のみ利用可能）。
- **Microsoft Partner Center 申請時の署名**: 生成された `dist/syukatsu-support.msix` は、Partner Center 提出時に Microsoft により正規署名されます。ローカル端末での手動サイドローディング検証を行う場合は、テスト用自己署名証明書のインポートが必要です。

---

<a id="english"></a>

## English

### Overview

**SYUKATSU Support (v2.4.2)** is a cross-platform desktop application built with **Flet** and **Pydantic v2** that analyzes corporate PDFs and Vector Store knowledge bases via the **OpenAI Responses API** (`/responses`). It supports both a beginner-friendly **Simple Mode** (one-click preset analyses for Financial Analysis, Human Capital Analysis, and Entry Sheet / Motivation Strategy) and an **Advanced Mode** with granular control over models, reasoning effort, system prompts, direct PDF analysis (`No-RAG`), and `file_search` RAG.

#### Key Features
- **Simple Mode & 3 Preset Analyses**: One-click execution for Financial Analysis (`財務分析`), Human Capital Analysis (`人的資本分析`), and Motivation/ES Strategy (`志望動機検討`), resetting context per run for independent reports.
- **Next-Gen Reasoning Models & Dynamic Interlock**: Supports `gpt-6.2-astra` (with high-cost confirmation modal), `gpt-6.2-sol`, and `gpt-6-luna`, dynamically adjusting valid `reasoning_effort` options (`none` to `max`).
- **OpenAI Responses API & Dual Analysis Modes**:
  - **Direct Analysis (`direct`)**: Full-document analysis of an attached securities report PDF.
  - **RAG (`rag`)**: Cross-document retrieval using OpenAI Vector Stores (`file_search`) and a built-in Knowledge Base Manager.
- **Encrypted Credential Storage**: API keys are encrypted locally using Fernet (`cryptography`) with keys isolated under `./data/.secret.key` and `./data/config.json`.
- **Report Export & Error Guidance**: Exports streaming Markdown reports to Word (`.docx`) or plain text (`.txt`), and provides localized Japanese troubleshooting guidance for OpenAI API errors (401, 429, 503, etc.).
- **Windows Store Packaging**: Includes `AppxManifest.xml`, `build_exe.spec`, and `package_msix.py` for native Win32 / MSIX distribution.

### System Architecture

```mermaid
flowchart LR
    UI["Flet Desktop UI (src/ui/app_view.py, panels.py, dialogs.py)"] --> State["AppState (src/state.py)"]
    State --> Models["Pydantic v2 Models (src/models.py)"]
    State --> LLM["LLM Usecase (src/application/usecases/llm_usecase.py)"]
    State --> RAG["RAG Usecase (src/application/usecases/rag_usecase.py)"]
    LLM --> Client["OpenAI Client (src/infrastructure/openai_client.py)"]
    RAG --> Client
    Client --> API["OpenAI Responses API and Vector Stores"]
    State --> Security["Fernet Encryption (src/infrastructure/security.py)"]
    Security --> DataDir["Isolated Local Storage (./data/)"]
    UI --> Exporter["Report Saver and DOCX Exporter (src/core/docx_exporter.py)"]
```

### Directory Structure

Lightweight settings, encrypted credentials, prompt templates, and logs are isolated under `./data`:

```text
syukatsu_Support/
├── app.py                          # Root Flet entry point (deterministic sys.path setup)
├── run.bat                         # Automated Windows launcher (bootstraps uv & .venv)
├── run.command                     # Automated macOS/Linux launcher
├── pyproject.toml                  # Project metadata, dependencies, Ruff/mypy/pytest config
├── package_msix.py                 # Windows Store MSIX packaging script
├── AppxManifest.xml                # UWP / Desktop Bridge manifest
├── data/                           # Isolated local configuration & logs directory
│   ├── config.json                 # Encrypted API key & user preferences
│   ├── system_prompts.json         # Externalized analysis mode system prompts
│   ├── .secret.key                 # Local Fernet encryption key
│   └── logs/                       # Structured application logs (app.log)
├── src/
│   ├── app.py                      # Flet main() initialization & error boundary
│   ├── models.py                   # Pydantic v2 schemas (UserConfig, ViewMode, AnalysisMethod)
│   ├── state.py                    # Reactive AppState orchestrator
│   ├── styles.py                   # Shared UI color tokens
│   ├── application/usecases/       # LLM streaming & RAG Vector Store usecases
│   ├── core/                       # Prompts, pricing, errors, logger, resilience, DOCX exporter
│   ├── infrastructure/             # OpenAI API client & Fernet security adapter
│   └── ui/                         # Main view, panels, dialogs, RAG manager, report saver
└── tests/                          # Unit & UI test suite (pytest + hypothesis + respx)
```

### Setup & Execution

#### Option 1: Using `uv` (Recommended)
```bash
uv sync
uv run python app.py
```

#### Option 2: Automated Launcher Scripts (Python-only environments)
- **Windows**: Double-click `run.bat` (auto-installs `uv` if missing, syncs `.venv`, and launches `app.py`).
- **macOS / Linux**: Run `./run.command`.

#### Option 3: Standard `.venv` Fallback
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -e .
python app.py
```

#### Development & Packaging Commands
```bash
uv run ruff check .          # Lint
uv run mypy .                # Strict static type check
uv run pytest -q             # Run test suite with coverage
uv run python package_msix.py # Build Windows Store MSIX package
```

### Environment Variables

| Variable | Example / Default | Description |
| :--- | :--- | :--- |
| `OPENAI_API_KEY` | `sk-proj-...` | OpenAI API secret key. If unset, can be registered and encrypted via the GUI. |
| `APP_LOG_LEVEL` | `INFO` | Application logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`). |

### Limits & Known Trade-offs
- **API Usage & Cost**: Deep reasoning (`max`/`xhigh`) with `gpt-6.2-astra` on large PDFs consumes significant tokens. Real-time estimated USD cost is shown in the status bar; configure spending limits in the OpenAI dashboard.
- **`none` Reasoning Effort Constraint**: Per OpenAI model specifications, `none` is only available on `gpt-6-luna` (unavailable on `gpt-6.2-astra` and `gpt-6.2-sol`).
- **MSIX Signing**: `dist/syukatsu-support.msix` is signed by Microsoft upon Partner Center submission. Local sideloading requires importing a self-signed test certificate.

---

Licensed under the [GNU General Public License v3.0](LICENSE). Copyright (C) 2026 合同会社ぼっち (bottiLLC).
