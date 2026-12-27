# SYUKATSU Support

OpenAI Responses API を活用し、有価証券報告書等の企業開示資料から財務・人的資本・志望動機戦略レポートを生成する Flet 製デスクトップ AI アシスタント。

![Python](https://img.shields.io/badge/python-3.14-blue.svg)
![Code Style: Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)
![Type Checked: mypy](https://www.mypy-lang.org/static/mypy_badge.svg)
![Flet](https://img.shields.io/badge/Flet-1.1.4-blue.svg)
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

**SYUKATSU Support (v2.5.1)** は、有価証券報告書等の開示資料や企業ドキュメントを **OpenAI Responses API**（`/responses`）で分析し、財務・人的資本・志望動機戦略レポートを生成する **Flet** 製デスクトップアプリケーションです。初心者向けの**かんたんモード**（ワンクリック定型3大分析）と、モデル・推論強度・システムプロンプト・分析方式（直接PDF分析 / RAG）を細かく制御できる**詳細モード**を備えています。

#### 主な機能
- **かんたんモードと定型3大分析**: `財務分析`・`人的資本分析`・`志望動機検討` のワンクリック実行に対応。分析ごとにコンテキストを初期化し、独立したレポートを生成します。
- **次世代推論モデルと動的インターロック**: `gpt-6.3-astra`（高額利用時の確認モーダル付き）、`gpt-6.2-sol`（既定）、`gpt-6.1-terra`、`gpt-6-luna` に対応し、モデルごとに有効な推論強度（`none`〜`max`）を動的に切り替えます。
- **Responses API と 2 つの分析方式**:
  - **直接分析 (`direct`)**: 選択した有価証券報告書 PDF の全文を対象とした直接分析（No-RAG）。
  - **RAG (`rag`)**: OpenAI Vector Store（`file_search`）を用いた横断検索分析および内蔵ナレッジベース管理画面。
- **APIキーのローカル暗号化保存・安全性**: `cryptography`（Fernet）により API キーを暗号化し、`./data/.secret.key` と `./data/config.json`（パッケージ実行時は `%LOCALAPPDATA%\BottiLLC\SyukatsuSupport`）にアトミック分離保存します。エラーメッセージおよびログでは API キー等の機密情報を自動伏字化します。
- **多重課金防止と非課金リロード**: 新規生成リクエストへの自動リトライを完全に無効化し、通信切断時は取得済みレスポンス ID の非課金リロード（`再読み込み 🔄`）で結果を取得できます。
- **レポート出力・日本語エラーガイダンス**: 生成された Markdown レポートの Word（`.docx`）/ テキスト（`.txt`）出力（引用保護・テーブル/コードブロック対応・アトミック保存）、および OpenAI API エラーの日本語対処ガイダンスを搭載しています。
- **Windows 配布パッケージング**: `AppxManifest.xml` / `package_msix.py` による MSIX 生成、`build.py` / `installer.iss` による PyInstaller + Inno Setup インストーラー生成に対応しています。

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
uv run mypy src app.py build.py package_msix.py
uv run pytest -q

# Windows パッケージング
uv run python build.py
uv run python package_msix.py
```

### ディレクトリ構成
- `app.py`: ルートエントリーポイント（スモークテスト `--smoke-test` 対応）
- `src/`: アプリケーション本体（`app.py`, `models.py`, `state.py`, `styles.py`, `application/usecases/`, `core/`, `infrastructure/`, `ui/`）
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

**SYUKATSU Support (v2.5.1)** is a cross-platform desktop application built with **Flet** and **Pydantic v2** that analyzes corporate PDFs and Vector Store knowledge bases via the **OpenAI Responses API** (`/responses`). It offers both a **Simple Mode** (one-click preset analyses for Financial Analysis, Human Capital Analysis, and Entry Sheet / Motivation Strategy) and an **Advanced Mode** with granular control over models, reasoning effort, system prompts, direct PDF analysis (`direct`), and `file_search` RAG (`rag`).

#### Key Features
- **Preset Analyses**: One-click `財務分析`, `人的資本分析`, and `志望動機検討` with per-run context reset.
- **Supported Models & Interlock**: `gpt-6.3-astra` (with high-cost confirmation modal), `gpt-6.2-sol` (default), `gpt-6.1-terra`, and `gpt-6-luna`, dynamically constraining valid `reasoning_effort` (`none`–`max`).
- **Dual Analysis Modes**: Direct PDF full-text analysis (`direct`) and OpenAI Vector Store `file_search` (`rag`) with built-in KB manager.
- **Zero-Retry Billing Safety & Reload**: Disables automatic retries on billed creation requests and provides zero-cost reload (`再読み込み 🔄`) on disconnect.
- **Encrypted Storage & Secret Masking**: Local Fernet encryption (`./data/.secret.key` & `./data/config.json`; `%LOCALAPPDATA%\BottiLLC\SyukatsuSupport` when frozen) with atomic writes and automatic API key redaction in logs/errors.
- **Export & Packaging**: Atomic `.docx`/`.txt` export, PyInstaller + Inno Setup (`build.py`, `installer.iss`), and MSIX (`package_msix.py`, `AppxManifest.xml`) with forbidden-file audits.

### Setup, Run & Verify
```bash
uv sync
uv run python app.py
uv run ruff check . && uv run ruff format --check .
uv run mypy src app.py build.py package_msix.py
uv run pytest -q
```

---

Licensed under the [GNU General Public License v3.0](LICENSE). Copyright (C) 2026 合同会社ぼっち (bottiLLC).
