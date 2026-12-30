# SYUKATSU Support

OpenAI Responses API を活用し、有価証券報告書等の企業開示資料から財務・人的資本・志望動機戦略レポートを生成する Flet 製デスクトップ AI アシスタント。

![Python](https://img.shields.io/badge/python-3.14-blue.svg)
![Code Style: Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)
![Type Checked: mypy](https://www.mypy-lang.org/static/mypy_badge.svg)
![Flet](https://img.shields.io/badge/Flet-1.2.2-blue.svg)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-e92063.svg)
![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)

<a href="https://apps.microsoft.com/detail/9p265rp8b0cd?referrer=appbadge&mode=full" target="_blank" rel="noopener noreferrer">
	<img src="https://get.microsoft.com/images/ja%20dark.svg" width="200"/>
</a>

[日本語](#japanese) | [English](#english)

---

<a id="japanese"></a>

## 日本語

### 概要

**SYUKATSU Support (v2.6.3)** は、有価証券報告書等の開示資料や企業ドキュメントを **OpenAI Responses API**（`/responses`）で分析し、財務・人的資本・志望動機戦略レポートを生成する **Flet** 製デスクトップアプリケーションです。直感的な 4 ステップ動線（API キー・PDF・任意の志望職種入力・ワンクリック実行）の**かんたんモード**と、モデル・推論強度・システムプロンプト・分析方式（直接 PDF 分析 / RAG）を細かく制御できる**詳細モード**を備えています。

#### 主な機能
- **かんたんモードと構造化定型3大分析**: `財務分析`・`人的資本分析`・`志望動機検討` のワンクリック実行に対応。strict JSON Schema Structured Outputs から定型 Markdown を決定的に描画し、任意の志望職種入力（`target_job_role`）の注入と分析ごとのコンテキスト初期化を行います。
- **モデルと推論強度の動的インターロック**: `gpt-6.3-astra`（高額利用時の確認モーダル付き）、`gpt-6.2-sol`（既定）、`gpt-6.1-terra`、`gpt-6-luna` に対応し、モデルごとに有効な推論強度（`none`〜`max`）を動的に切り替えます。
- **2 つの分析方式**:
  - **直接分析 (`direct`)**: 選択した有価証券報告書 PDF の全文を対象とした直接分析（No-RAG）。
  - **RAG (`rag`)**: OpenAI Vector Store（`file_search`）を用いた横断検索分析および内蔵ナレッジベース管理画面。
- **セキュリティ・多重課金防止・非課金リロード**: `cryptography`（Fernet）で API キーを暗号化し、`./data/.secret.key` と `./data/config.json`（パッケージ実行時は `%LOCALAPPDATA%\BottiLLC\SyukatsuSupport`）にアトミック分離保存します。ログ・エラー時の自動伏字化に加え、新規生成リクエストへの自動リトライを完全に無効化（`max_retries=0`）し、通信切断時はキャンセル可能な非課金リロード（`再読み込み 🔄`）で結果を取得できます。
- **レポート出力・Windows 配布**: 生成レポートのアトミックな Word（`.docx`）/ テキスト（`.txt`）出力、PyInstaller + Inno Setup インストーラー生成（`build.py` / `installer.iss`）、および MSIX パッケージング（`package_msix.py` / `AppxManifest.xml`）に対応しています。Windows インストーラー版はアップグレード時に設定を引き継ぎつつ、アンインストール時にインストール先フォルダと `%LOCALAPPDATA%\BottiLLC\SyukatsuSupport`（暗号化 API キー・設定・ログ）を自動削除します。

### セットアップ・実行・検証
```bash
# 依存同期 & 起動（推奨: uv）
uv sync
uv run python app.py

# 自動起動ランチャー（Python のみ導入済み環境向け）
# Windows: run.bat / macOS・Linux: ./run.command

# 静的解析・型チェック・テスト
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run pytest -q

# Windows パッケージング
uv run python build.py
uv run python package_msix.py
```

### ディレクトリ構成
- `app.py`: ルートエントリーポイント（スモークテスト `--smoke-test` 対応）
- `src/`: アプリケーション本体（`app.py`, `models.py`, `state.py`, `styles.py`, `rag_ui.py`, `application/usecases/`, `core/`, `infrastructure/`, `ui/`）
- `data/`: ローカル設定・テンプレート・ログ（`config.json`, `system_prompts.json`, `.secret.key`, `logs/`）
- `tests/`: 単体・UI・パッケージングテスト群（`pytest`）
- `build.py` / `package_msix.py` / `installer.iss` / `AppxManifest.xml`: Windows ビルド・配布定義
- `docs/AI_HANDOFF.md`: 外部 AI 向け設計・境界仕様書

### 制限事項
- `gpt-6.3-astra` による大規模 PDF の深い推論は高コストになるため、画面下部の概算コスト（USD）表示と OpenAI ダッシュボードの上限設定を併用してください。
- 推論強度 `none` は `gpt-6.1-terra` および `gpt-6-luna` のみ利用可能です。

---

<a id="english"></a>

## English

### Overview

**SYUKATSU Support (v2.6.3)** is a cross-platform desktop application built with **Flet** and **Pydantic v2** that analyzes corporate disclosure PDFs and Vector Store knowledge bases via the **OpenAI Responses API** (`/responses`). It provides a 4-step **Simple Mode** (API key, PDF, optional target job role `target_job_role`, and one-click preset analyses backed by strict Structured Outputs) alongside an **Advanced Mode** with granular control over models, reasoning effort, system prompts, direct PDF analysis (`direct`), and `file_search` RAG (`rag`).

#### Key Features
- **Structured Preset Analyses**: One-click `財務分析`, `人的資本分析`, and `志望動機検討` using strict JSON Schema Structured Outputs rendered deterministically to Markdown, with optional `target_job_role` injection and per-run context reset.
- **Supported Models & Interlock**: `gpt-6.3-astra` (with high-cost confirmation modal), `gpt-6.2-sol` (default), `gpt-6.1-terra`, and `gpt-6-luna`, dynamically constraining valid `reasoning_effort` (`none`–`max`).
- **Dual Analysis Modes**: Direct PDF full-text analysis (`direct`) and OpenAI Vector Store `file_search` (`rag`) with a built-in KB manager.
- **Security, Zero-Retry Billing Safety & Reload**: Fernet-encrypted local key storage (`./data/.secret.key` & `./data/config.json`; `%LOCALAPPDATA%\BottiLLC\SyukatsuSupport` when frozen), secret masking in logs/errors, `max_retries=0` on billed creation requests, and cancellable zero-cost reload (`再読み込み 🔄`) on disconnect.
- **Export & Packaging**: Atomic `.docx`/`.txt` export, PyInstaller + Inno Setup (`build.py`, `installer.iss`—preserves config on upgrade and deletes the install dir plus `%LOCALAPPDATA%\BottiLLC\SyukatsuSupport` on uninstall), and MSIX (`package_msix.py`, `AppxManifest.xml`) with forbidden-file audits.

### Setup, Run & Verify
```bash
uv sync
uv run python app.py
uv run ruff check . && uv run ruff format --check .
uv run mypy .
uv run pytest -q
```

---

Licensed under the [GNU General Public License v3.0](LICENSE). Copyright (C) 2026 合同会社ぼっち (bottiLLC).
