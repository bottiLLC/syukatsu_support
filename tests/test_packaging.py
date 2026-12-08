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
from pathlib import Path

import pytest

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
    assert build.read_project_version(PROJECT_ROOT) == (2, 3, 0, 0)
    assert package_msix.read_msix_version(PROJECT_ROOT) == "2.3.0.0"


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

    identity_name, publisher, display_name = package_msix.prepare_manifest(
        manifest_src,
        manifest_dst,
        "2.3.0.0",
    )

    assert identity_name == "12345BottiLLC.SyukatsuSupport"
    assert publisher == "CN=11111111-2222-3333-4444-555555555555"
    assert display_name == "Botti LLC"
    assert package_msix.is_placeholder_identity(identity_name, publisher) is False

    ns = {"appx": "http://schemas.microsoft.com/appx/manifest/foundation/windows10"}
    root = ET.parse(manifest_dst).getroot()
    identity = root.find("appx:Identity", ns)
    assert identity is not None
    assert identity.get("Version") == "2.3.0.0"
    assert identity.get("Name") == "12345BottiLLC.SyukatsuSupport"
    assert identity.get("Publisher") == "CN=11111111-2222-3333-4444-555555555555"


@pytest.mark.parametrize(
    ("identity_name", "publisher", "expected"),
    [
        ("BottiLLC.SyukatsuSupport", "CN=BottiLLC", True),
        ("", "CN=11111111-2222-3333-4444-555555555555", True),
        ("12345BottiLLC.SyukatsuSupport", "", True),
        ("12345BottiLLC.SyukatsuSupport", "CN=11111111-2222-3333-4444-555555555555", False),
    ],
)
def test_is_placeholder_identity(identity_name: str, publisher: str, expected: bool) -> None:
    """仮の Publisher/Identity が正しく検出されることを検証します。"""
    assert package_msix.is_placeholder_identity(identity_name, publisher) is expected


def test_api_key_storage_label_frozen_vs_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    """frozen 実行時と開発時で UI 向け保存先ラベルが適切に切り替わることを検証します。"""
    monkeypatch.delattr("sys.frozen", raising=False)
    assert get_api_key_storage_label() == "本PC内（./data）"

    monkeypatch.setattr("sys.frozen", True, raising=False)
    assert get_api_key_storage_label() == "本PC内のアプリ専用領域"
