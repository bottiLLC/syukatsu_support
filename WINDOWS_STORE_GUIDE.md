# Windows Store (Microsoft Store) 申請・公開ガイド

本ドキュメントは、「就職活動サポート AI」を Microsoft Partner Center 経由で Windows Store（Microsoft Store）に申請・公開するための標準手順書です。

---

## 1. 事前準備 (Microsoft Partner Center)

1. **Microsoft デベロッパーアカウントの作成**:
   - [Microsoft Partner Center](https://partner.microsoft.com/dashboard) にアクセスし、開発者登録（個人または組織）を完了します。
2. **アプリ名の予約**:
   - ダッシュボードの「アプリとゲーム」から「新しいアプリを作成」をクリックし、アプリ名（例: `就職活動サポート AI` または `Syukatsu Support AI`）を予約します。
3. **パッケージ ID 情報の取得**:
   - 予約後、「製品の管理」→「パッケージ ID」ページに表示される以下の 3 つの情報を確認します:
     - **パッケージ名 (`Package/Identity/Name`)**
     - **パブリッシャー (`Package/Identity/Publisher`)**（例: `CN=XXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX`）
     - **パブリッシャー表示名 (`PublisherDisplayName`)**

---

## 2. パッケージ構成と実行時データの隔離仕様

本アプリは Windows Store 審査および MSIX サンドボックスに準拠するため、以下の構成を採用しています。

- **PyInstaller `--onedir` + `upx=False`**:
  - `dist/syukatsu-support/syukatsu-support.exe` および `_internal/` 配下にランタイムを展開します。
  - MSIX 自体がパッケージ圧縮を行うため、`--onefile` による起動時解凍遅延と UPX 圧縮によるウイルス誤検知を回避します。
- **書き込みパスの隔離**:
  - 開発時（`uv run app.py`）は `./data/` および `./data/logs/app.log` を使用します。
  - EXE / MSIX 実行時（`sys.frozen == True`）は `%LOCALAPPDATA%\BottiLLC\SyukatsuSupport`（MSIX 環境では OS が自動でパッケージ専用領域へ仮想化）に `config.json`, `.secret.key`, `logs\app.log` を保存するため、読み取り専用である `WindowsApps` 配下への書き込みエラーは発生しません。

---

## 3. 正規 MSIX パッケージのビルド手順

### 方法 A: GitHub Actions (`windows-latest` ランナー) を使用する（推奨）

ローカル環境に Windows SDK がない場合でも、`.github/workflows/build-msix.yml` を使用して正規の `MakeAppx.exe` 検証済み `.msix` を生成できます。

1. GitHub リポジトリの **Settings → Secrets and variables → Actions** に以下を登録します（任意・手動実行時の入力でも可）:
   - `MSIX_IDENTITY_NAME`: Partner Center で取得したパッケージ名
   - `MSIX_PUBLISHER`: Partner Center で取得したパブリッシャー `CN=...`
   - `MSIX_PUBLISHER_DISPLAY_NAME`: パブリッシャー表示名
   - `MSIX_DISPLAY_NAME`: Partner Center で予約したアプリ表示名（`AppxManifest.xml` の `DisplayName` と完全一致させること）
2. GitHub の **Actions** タブから **Build Windows MSIX** を選択し、**Run workflow** を実行します。
3. 完了後、Artifacts から `syukatsu-support-windows-msix` をダウンロードし、`syukatsu-support.msix` を取得します。

### 方法 B: ローカル環境でビルドする

```bash
# 1. 依存関係のセットアップ
uv sync

# 2. PyInstaller --onedir ビルド (dist/syukatsu-support/)
uv run python build.py

# 3. ステージング構成のみ確認する場合（Windows SDK 不要）
uv run python package_msix.py --stage-only

# 4. 正規 MSIX パッケージの生成（Windows 10/11 SDK の MakeAppx.exe が必要）
#    Partner Center の ID を反映する場合は環境変数を設定してから実行
#    --rebuild で既存バンドルを強制再ビルド、--strict-identity で仮IDのままでの生成を防止
uv run python package_msix.py --rebuild --strict-identity
```

> [!NOTE]
> 未署名の `.msix` は Windows の仕様上ローカルで直接ダブルクリックインストールできません。ローカルでの動作確認は `dist/syukatsu-support/syukatsu-support.exe` を直接実行するか、Windows SDK の `SignTool.exe` でテスト署名を行って検証してください。Partner Center へ提出された `.msix` は、ストア審査通過時に Microsoft の公式証明書で自動署名されます。

---

## 4. ストア申請・審査提出 (Partner Center)

1. Partner Center の「申請」→「パッケージ」セクションを開き、`syukatsu-support.msix` をアップロードします。
2. ストア掲載情報を入力します:
   - **カテゴリ**: `ビジネス & 生産性 (Business & Productivity)` / `教育 (Education)`
   - **価格と提供状況**: 無料（Free）
   - **年齢区分**: 外部 AI 通信に関するアンケートへ回答
   - **プライバシーポリシー URL**: [PRIVACY_POLICY.md](file:///e:/Python/syukatsu_Support/PRIVACY_POLICY.md) を公開した HTTPS Web URL（GitHub Pages 等）を指定（必須）
   - **機能宣言 (Capabilities)**: `internetClient`, `runFullTrust`（[AppxManifest.xml](file:///e:/Python/syukatsu_Support/AppxManifest.xml) に定義済み）
   - **ストアアセット画像**: `assets/` 配下の PNG 画像およびアプリ画面スクリーンショット（1920x1080 等）を 1 枚以上添付
3. **審査担当者向けメモ（Notes for certification）** に以下を記載することを推奨します:
   ```text
   本アプリはユーザー自身の OpenAI API キー（BYOK）を入力して動作するデスクトップクライアントです。
   起動直後の画面確認・UI 操作は API キー未入力の状態でも可能ですが、AI 分析機能を実行する場合は OpenAI API キーが必要です。
   runFullTrust 機能は、Python + Flet フレームワークを PyInstaller でパッケージ化した Win32 / Desktop Bridge デスクトップアプリケーションとして実行するために使用しています。
   また、本アプリは GNU GPL v3 ライセンスで公開されています。
   ```

---

## 5. 提出前チェック (Windows App Certification Kit)

Windows SDK を導入済みの環境では、提出前に **Windows App Certification Kit (WACK)** を起動し、生成された `.msix` に対してストア互換性テストを実行して全項目 `PASSED` となることを確認してください。
