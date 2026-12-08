# Copyright (C) 2026 合同会社ぼっち (bottiLLC)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

"""Windows Store (MSIX) パッケージングおよびバージョン整合性のユニットテスト。"""

from __future__ import annotations

import tomllib
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest

import app as root_app
import build
import package_msix
from src import APP_VERSION
from src.core.utils import get_api_key_storage_label

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_app_version_matches_pyproject() -> None:
    """src.APP_VERSION が pyproject.toml の project.version と一致することを検証します。"""
    with (PROJECT_ROOT / "pyproject.toml").open("rb") as f:
        data = tomllib.load(f)
    assert data["project"]["version"] == APP_VERSION


def test_read_project_and_msix_versions() -> None:
    """build.py と package_msix.py のバージョン変換が 4 桁 Windows 形式になることを検証します。"""
    assert build.read_project_version(PROJECT_ROOT) == (2, 4, 0, 0)
    assert package_msix.read_msix_version(PROJECT_ROOT) == "2.4.0.0"


def test_prepare_manifest_applies_env_and_version(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """prepare_manifest がバージョン同期と環境変数由来の Partner Center ID を反映することを検証します。"""
    manifest_src = PROJECT_ROOT / "AppxManifest.xml"
    manifest_dst = tmp_path / "AppxManifest.xml"

    monkeypatch.setenv("MSIX_IDENTITY_NAME", "12345BottiLLC.SyukatsuSupport")
    monkeypatch.setenv("MSIX_PUBLISHER", "CN=11111111-2222-3333-4444-555555555555")
    monkeypatch.setenv("MSIX_PUBLISHER_DISPLAY_NAME", "Botti LLC")
    monkeypatch.setenv("MSIX_DISPLAY_NAME", "SYUKATSU Support Custom")

    identity_name, publisher, display_name = package_msix.prepare_manifest(
        manifest_src,
        manifest_dst,
        "2.4.0.0",
    )

    assert identity_name == "12345BottiLLC.SyukatsuSupport"
    assert publisher == "CN=11111111-2222-3333-4444-555555555555"
    assert display_name == "Botti LLC"
    assert package_msix.is_placeholder_identity(identity_name, publisher) is False

    ns = {
        "appx": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
        "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
    }
    root = ET.parse(manifest_dst).getroot()
    identity = root.find("appx:Identity", ns)
    assert identity is not None
    assert identity.get("Version") == "2.4.0.0"
    assert identity.get("Name") == "12345BottiLLC.SyukatsuSupport"
    assert identity.get("Publisher") == "CN=11111111-2222-3333-4444-555555555555"

    prop_disp = root.find("appx:Properties/appx:DisplayName", ns)
    assert prop_disp is not None
    assert prop_disp.text == "SYUKATSU Support Custom"

    visual = root.find("appx:Applications/appx:Application/uap:VisualElements", ns)
    assert visual is not None
    assert visual.get("DisplayName") == "SYUKATSU Support Custom"


@pytest.mark.parametrize(
    ("identity_name", "publisher", "expected"),
    [
        ("BottiLLC.SyukatsuSupport", "CN=BottiLLC", True),
        ("BottiLLC.SyukatsuSupport", "CN=11111111-2222-3333-4444-555555555555", True),
        ("12345BottiLLC.SyukatsuSupport", "BottiLLC", True),
        ("", "CN=11111111-2222-3333-4444-555555555555", True),
        ("12345BottiLLC.SyukatsuSupport", "", True),
        ("12345BottiLLC.SyukatsuSupport", "CN=11111111-2222-3333-4444-555555555555", False),
    ],
)
def test_is_placeholder_identity(identity_name: str, publisher: str, expected: bool) -> None:
    """仮の Publisher/Identity が正しく検出されることを検証します。"""
    assert package_msix.is_placeholder_identity(identity_name, publisher) is expected


def test_required_store_assets_exist_and_have_valid_png_headers() -> None:
    """MSIX 提出用の全 Store アセット（通常 + scale-200 + unplated）が assets/ に存在することを検証します。"""
    assets_dir = PROJECT_ROOT / "assets"
    for filename in package_msix.REQUIRED_STORE_ASSETS:
        asset_path = assets_dir / filename
        assert asset_path.is_file(), f"Missing Store asset: {asset_path}"
        header = asset_path.read_bytes()[:8]
        assert header == b"\x89PNG\r\n\x1a\n"


def test_api_key_storage_label_frozen_vs_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    """frozen 実行時と開発時で UI 向け保存先ラベルが適切に切り替わることを検証します。"""
    monkeypatch.delattr("sys.frozen", raising=False)
    assert get_api_key_storage_label() == "本PC内（./data）"

    monkeypatch.setattr("sys.frozen", True, raising=False)
    assert get_api_key_storage_label() == "本PC内のアプリ専用領域"


def test_appx_manifest_has_partner_center_identity() -> None:
    """AppxManifest.xml に正式な Partner Center Identity 値が設定されていることを検証します。"""
    ns = {
        "appx": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
        "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
    }
    root = ET.parse(PROJECT_ROOT / "AppxManifest.xml").getroot()
    identity = root.find("appx:Identity", ns)
    assert identity is not None
    name = identity.get("Name", "")
    publisher = identity.get("Publisher", "")
    assert name == "87216FAF.SYUKATSUSupport"
    assert publisher == "CN=4DC4D844-FA8F-4A72-AD0A-F6FBF35D3407"
    assert package_msix.is_placeholder_identity(name, publisher) is False

    prop_disp = root.find("appx:Properties/appx:DisplayName", ns)
    assert prop_disp is not None
    assert prop_disp.text == "SYUKATSU Support"

    visual = root.find("appx:Applications/appx:Application/uap:VisualElements", ns)
    assert visual is not None
    assert visual.get("DisplayName") == "SYUKATSU Support"

    pub_disp = root.find("appx:Properties/appx:PublisherDisplayName", ns)
    assert pub_disp is not None
    assert pub_disp.text == "合同会社ぼっち"


def test_system_prompts_root_and_data_in_sync() -> None:
    """ルート直下の system_prompts.json が有効であり、data/ 版が存在する場合は一致していることを検証します。"""
    root_prompts_path = PROJECT_ROOT / "system_prompts.json"
    assert root_prompts_path.is_file()
    data_prompts_path = PROJECT_ROOT / "data" / "system_prompts.json"
    if data_prompts_path.is_file():
        assert root_prompts_path.read_bytes() == data_prompts_path.read_bytes()


def _create_valid_staging_dir(stage_dir: Path) -> None:
    """テスト用の最小有効ステージングディレクトリを構築します。"""
    stage_dir.mkdir(parents=True, exist_ok=True)
    (stage_dir / "syukatsu-support.exe").write_bytes(b"MZ")
    prompts_dir = stage_dir / "_internal" / "data"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    (prompts_dir / "system_prompts.json").write_text("{}", encoding="utf-8")
    flet_dir = stage_dir / "_internal" / "flet_client"
    flet_dir.mkdir(parents=True, exist_ok=True)
    (flet_dir / "flet.exe").write_bytes(b"MZ")

    assets_dir = stage_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    for asset_name in package_msix.REQUIRED_STORE_ASSETS:
        (assets_dir / asset_name).write_bytes(b"\x89PNG\r\n\x1a\n")

    package_msix.prepare_manifest(
        PROJECT_ROOT / "AppxManifest.xml",
        stage_dir / "AppxManifest.xml",
        "2.4.0.0",
    )


def test_validate_staging_layout_valid_and_rejects_secrets(tmp_path: Path) -> None:
    """validate_staging_layout が正常構成を許可し、機密ファイル混入を拒否することを検証します。"""
    stage_dir = tmp_path / "stage"
    _create_valid_staging_dir(stage_dir)
    package_msix.validate_staging_layout(stage_dir)

    secret_file = stage_dir / "_internal" / ".secret.key"
    secret_file.write_text("dummy", encoding="utf-8")
    with pytest.raises(ValueError, match="Forbidden secret/config files"):
        package_msix.validate_staging_layout(stage_dir)


def test_validate_msix_archive_valid_and_rejects_invalid(tmp_path: Path) -> None:
    """validate_msix_archive が必須ファイル検証および機密ファイル混入検知を行うことを検証します。"""
    stage_dir = tmp_path / "stage"
    _create_valid_staging_dir(stage_dir)
    (stage_dir / "resources.pri").write_bytes(b"PRI")

    msix_path = tmp_path / "test.msix"
    with zipfile.ZipFile(msix_path, "w") as zf:
        for file_path in stage_dir.rglob("*"):
            if file_path.is_file():
                zf.write(file_path, file_path.relative_to(stage_dir).as_posix())

    package_msix.validate_msix_archive(msix_path, require_pri=True)

    missing_pri_msix = tmp_path / "no_pri.msix"
    with zipfile.ZipFile(missing_pri_msix, "w") as zf:
        for file_path in stage_dir.rglob("*"):
            if file_path.is_file() and file_path.name != "resources.pri":
                zf.write(file_path, file_path.relative_to(stage_dir).as_posix())

    with pytest.raises(ValueError, match=r"resources\.pri"):
        package_msix.validate_msix_archive(missing_pri_msix, require_pri=True)

    leaked_msix = tmp_path / "leaked.msix"
    with zipfile.ZipFile(leaked_msix, "w") as zf:
        for file_path in stage_dir.rglob("*"):
            if file_path.is_file():
                zf.write(file_path, file_path.relative_to(stage_dir).as_posix())
        zf.writestr("_internal/config.json", "{}")

    with pytest.raises(ValueError, match="Forbidden secret/config entries"):
        package_msix.validate_msix_archive(leaked_msix, require_pri=True)


def test_sanitize_staging_dir_and_opc_filename_validation(tmp_path: Path) -> None:
    """sanitize_staging_dir が OPC 非互換テンプレートを除外し、validate_staging_layout が角括弧ファイルを拒否することを検証します。"""
    stage_dir = tmp_path / "stage"
    _create_valid_staging_dir(stage_dir)

    invalid_dir = stage_dir / "_internal" / "docx" / "templates" / "default-docx-template"
    invalid_dir.mkdir(parents=True, exist_ok=True)
    (invalid_dir / "[Content_Types].xml").write_text("<Types/>", encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid OPC/MSIX filenames"):
        package_msix.validate_staging_layout(stage_dir)

    removed = package_msix.sanitize_staging_dir(stage_dir)
    assert removed == [invalid_dir]
    assert not invalid_dir.exists()
    package_msix.validate_staging_layout(stage_dir)


def test_app_smoke_test(tmp_path: Path) -> None:
    """app.run_smoke_test が正常系で status=ok の JSON レポートを出力することを検証します。"""
    report_path = tmp_path / "smoke_report.json"
    result = root_app.run_smoke_test(report_path)
    assert result["status"] == "ok"
    assert result["modes_count"] >= 4
    assert report_path.is_file()
