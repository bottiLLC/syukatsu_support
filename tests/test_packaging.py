# Copyright (C) 2026 合同会社ぼっち (bottiLLC)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

"""Windows Store (MSIX) パッケージングおよびバージョン整合性のユニットテスト。"""

from __future__ import annotations

import struct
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
    """build.py と package_msix.py のバージョン変換が APP_VERSION と動的に一致し 4 桁 Windows 形式になることを検証します。"""
    expected_tuple = build.parse_windows_version(APP_VERSION)
    expected_str = ".".join(str(p) for p in expected_tuple)
    assert build.read_project_version(PROJECT_ROOT) == expected_tuple
    assert package_msix.read_msix_version(PROJECT_ROOT) == expected_str


def test_version_parity_across_installer_and_appx_manifest() -> None:
    """installer.iss および AppxManifest.xml のバージョンが APP_VERSION / pyproject.toml と一致することを検証します。"""
    import re

    iss_text = (PROJECT_ROOT / "installer.iss").read_text(encoding="utf-8")
    match = re.search(r'#define\s+MyAppVersion\s+"([^"]+)"', iss_text)
    assert match is not None
    assert match.group(1) == APP_VERSION

    ns = {"appx": "http://schemas.microsoft.com/appx/manifest/foundation/windows10"}
    root = ET.parse(PROJECT_ROOT / "AppxManifest.xml").getroot()
    identity = root.find("appx:Identity", ns)
    assert identity is not None
    assert identity.get("Version") == package_msix.read_msix_version(PROJECT_ROOT)


@pytest.mark.parametrize(
    ("raw_version", "expected"),
    [
        ("2.5", (2, 5, 0, 0)),
        ("2.5.0", (2, 5, 0, 0)),
        ("2.5.0.1", (2, 5, 0, 1)),
    ],
)
def test_parse_windows_version_valid(raw_version: str, expected: tuple[int, int, int, int]) -> None:
    """2部/3部/4部の有効バージョン文字列が切り捨てなく 4 部タプルへ変換されることを検証します。"""
    assert build.parse_windows_version(raw_version) == expected


@pytest.mark.parametrize("raw_version", ["2.5.1rc1", "2.5.1.dev0", "2.70000.0", "1", "invalid"])
def test_parse_windows_version_rejects_invalid(raw_version: str) -> None:
    """プレリリース表記や uint16 範囲外などの不正バージョンが ValueError で拒否されることを検証します。"""
    with pytest.raises(ValueError):
        build.parse_windows_version(raw_version)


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
        "2.5.0.0",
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
    assert identity.get("Version") == "2.5.0.0"
    assert identity.get("Name") == "12345BottiLLC.SyukatsuSupport"
    assert identity.get("Publisher") == "CN=11111111-2222-3333-4444-555555555555"

    prop_disp = root.find("appx:Properties/appx:DisplayName", ns)
    assert prop_disp is not None
    assert prop_disp.text == "SYUKATSU Support Custom"

    visual = root.find("appx:Applications/appx:Application/uap:VisualElements", ns)
    assert visual is not None
    assert visual.get("DisplayName") == "SYUKATSU Support Custom"


@pytest.mark.parametrize(
    ("identity_name", "publisher", "publisher_display_name", "expected"),
    [
        ("BottiLLC.SyukatsuSupport", "CN=BottiLLC", "合同会社ぼっち", True),
        ("bottillc.syukatsusupport", "CN=11111111-2222-3333-4444-555555555555", "合同会社ぼっち", True),
        ("BottiLLC.SyukatsuSupport", "CN=11111111-2222-3333-4444-555555555555", "合同会社ぼっち", True),
        ("12345BottiLLC.SyukatsuSupport", "CN=bottillc", "合同会社ぼっち", True),
        ("12345BottiLLC.SyukatsuSupport", "BottiLLC", "合同会社ぼっち", True),
        ("12345BottiLLC.SyukatsuSupport", "CN=", "合同会社ぼっち", True),
        ("12345BottiLLC.SyukatsuSupport", "CN=   ", "合同会社ぼっち", True),
        ("12345BottiLLC.SyukatsuSupport", "CN=, O=Example", "合同会社ぼっち", True),
        ("12345BottiLLC.SyukatsuSupport", "CN=11111111-2222-3333-4444-555555555555", "", True),
        ("12345BottiLLC.SyukatsuSupport", "CN=11111111-2222-3333-4444-555555555555", "   ", True),
        ("", "CN=11111111-2222-3333-4444-555555555555", "合同会社ぼっち", True),
        ("12345BottiLLC.SyukatsuSupport", "", "合同会社ぼっち", True),
        ("12345BottiLLC.SyukatsuSupport", "CN=11111111-2222-3333-4444-555555555555", "合同会社ぼっち", False),
    ],
)
def test_is_placeholder_identity(
    identity_name: str,
    publisher: str,
    publisher_display_name: str,
    expected: bool,
) -> None:
    """仮の Publisher/Identity・空 CN・大小文字違い・空 PublisherDisplayName が正しく検出されることを検証します。"""
    assert package_msix.is_placeholder_identity(identity_name, publisher, publisher_display_name) is expected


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
    docx_dir = stage_dir / "_internal" / "docx" / "templates"
    docx_dir.mkdir(parents=True, exist_ok=True)
    (docx_dir / "default.docx").write_bytes(b"PK")
    internal_assets = stage_dir / "_internal" / "assets"
    internal_assets.mkdir(parents=True, exist_ok=True)
    (internal_assets / "app.ico").write_bytes(b"\x00\x00\x01\x00")

    assets_dir = stage_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    for asset_name in package_msix.REQUIRED_STORE_ASSETS:
        (assets_dir / asset_name).write_bytes(b"\x89PNG\r\n\x1a\n")

    package_msix.prepare_manifest(
        PROJECT_ROOT / "AppxManifest.xml",
        stage_dir / "AppxManifest.xml",
        "2.5.0.0",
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


@pytest.mark.parametrize(
    "bad_rel_path",
    [
        "_internal/CONFIG.JSON",
        "_internal/.ENV",
        "_internal/.Secret.Key",
        ".env.local",
        "data/logs/app.log",
        "certs/signing.pfx",
        "certs/private.pem",
        "_internal/__pycache__/mod.pyc",
    ],
)
def test_forbidden_package_files_rejected_in_bundle_stage_and_archive(tmp_path: Path, bad_rel_path: str) -> None:
    """大文字小文字違い・.env.*・ログ・証明書・__pycache__ が build/staging/archive 全段で拒否されることを検証します。"""
    stage_dir = tmp_path / "stage"
    _create_valid_staging_dir(stage_dir)
    (stage_dir / "resources.pri").write_bytes(b"PRI")

    # certifi CA bundle PEM は誤検知しないこと
    certifi_pem = stage_dir / "_internal" / "certifi" / "cacert.pem"
    certifi_pem.parent.mkdir(parents=True, exist_ok=True)
    certifi_pem.write_text("CA CERT", encoding="utf-8")
    assert build.find_forbidden_package_files(stage_dir) == []
    package_msix.validate_staging_layout(stage_dir)

    bad_file = stage_dir / bad_rel_path
    bad_file.parent.mkdir(parents=True, exist_ok=True)
    bad_file.write_text("secret", encoding="utf-8")

    assert build.find_forbidden_package_files(stage_dir) == [bad_rel_path]
    with pytest.raises(ValueError, match="Forbidden secret/config files"):
        package_msix.validate_staging_layout(stage_dir)

    bad_msix = tmp_path / "bad.msix"
    with zipfile.ZipFile(bad_msix, "w") as zf:
        for file_path in stage_dir.rglob("*"):
            if file_path.is_file():
                zf.write(file_path, file_path.relative_to(stage_dir).as_posix())
    with pytest.raises(ValueError, match="Forbidden secret/config entries"):
        package_msix.validate_msix_archive(bad_msix, require_pri=True)


def test_validate_staging_layout_checks_required_files_version_and_path_traversal(tmp_path: Path) -> None:
    """validate_staging_layout が必須同梱物・4部バージョン・Executable パストラバーサルを検証することを確かめます。"""
    stage_dir = tmp_path / "stage"
    _create_valid_staging_dir(stage_dir)

    # Missing default.docx
    (stage_dir / "_internal" / "docx" / "templates" / "default.docx").unlink()
    with pytest.raises(ValueError, match=r"default\.docx"):
        package_msix.validate_staging_layout(stage_dir)
    (stage_dir / "_internal" / "docx" / "templates" / "default.docx").write_bytes(b"PK")

    # Missing app.ico
    (stage_dir / "_internal" / "assets" / "app.ico").unlink()
    with pytest.raises(ValueError, match=r"app\.ico"):
        package_msix.validate_staging_layout(stage_dir)
    (stage_dir / "_internal" / "assets" / "app.ico").write_bytes(b"\x00\x00\x01\x00")

    # Invalid 3-part Identity/@Version
    manifest_path = stage_dir / "AppxManifest.xml"
    original_xml = manifest_path.read_text(encoding="utf-8")
    manifest_path.write_text(original_xml.replace('Version="2.5.0.0"', 'Version="2.5.0"'), encoding="utf-8")
    with pytest.raises(ValueError, match=r"Identity/@Version"):
        package_msix.validate_staging_layout(stage_dir)

    # Path traversal in Executable
    manifest_path.write_text(
        original_xml.replace('Executable="syukatsu-support.exe"', 'Executable="../evil.exe"'),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="escapes staging directory"):
        package_msix.validate_staging_layout(stage_dir)


def test_find_sdk_tool_sorts_versions_numerically(tmp_path: Path) -> None:
    """find_sdk_tool が 10.0.9999.0 と 10.0.26100.0 を辞書順ではなく数値順で選択することを検証します。"""
    old_tool = tmp_path / "10.0.9999.0" / "x64" / "MakeAppx.exe"
    new_tool = tmp_path / "10.0.26100.0" / "x64" / "MakeAppx.exe"
    old_tool.parent.mkdir(parents=True, exist_ok=True)
    new_tool.parent.mkdir(parents=True, exist_ok=True)
    old_tool.write_bytes(b"old")
    new_tool.write_bytes(b"new")

    found = package_msix.find_sdk_tool("MakeAppx.exe", kits_root=tmp_path)
    assert found == new_tool


def test_package_msix_strict_identity_fails_on_placeholder_and_missing_makepri(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """--strict-identity 指定時にプレースホルダ ID や MakePri.exe 不在でエラー終了することを検証します。"""
    bundle_dir = tmp_path / "dist" / "syukatsu-support"
    _create_valid_staging_dir(bundle_dir)
    assets_dir = tmp_path / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    for asset_name in package_msix.REQUIRED_STORE_ASSETS:
        (assets_dir / asset_name).write_bytes(b"\x89PNG\r\n\x1a\n")
    (tmp_path / "AppxManifest.xml").write_text(
        (PROJECT_ROOT / "AppxManifest.xml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    monkeypatch.setattr(package_msix, "__file__", str(tmp_path / "package_msix.py"))
    monkeypatch.setattr(package_msix, "validate_bundle_version", lambda _exe, _ver: None)

    # 1. Placeholder Publisher ("CN=") -> exit 1
    monkeypatch.setenv("MSIX_PUBLISHER", "CN=")
    with pytest.raises(SystemExit) as exc_info:
        package_msix.main(["--strict-identity", "--stage-only"])
    assert exc_info.value.code == 1

    # 2. Valid identity but MakePri.exe missing -> exit 1 under --strict-identity
    monkeypatch.setenv("MSIX_PUBLISHER", "CN=4DC4D844-FA8F-4A72-AD0A-F6FBF35D3407")
    monkeypatch.setattr(package_msix, "find_makepri", lambda: None)
    with pytest.raises(SystemExit) as exc_info2:
        package_msix.main(["--strict-identity"])
    assert exc_info2.value.code == 1


def _build_minimal_pe64_dll(export_name: bytes, entry_bytes: bytes, signature_blob: bytes) -> bytes:
    """テスト用の最小 PE64 DLL バイナリ（Export + Security Directory 付き）を生成します。"""
    pe_off = 0x80
    opt_off = pe_off + 24
    opt_size = 0xF0
    sec_hdr_off = opt_off + opt_size
    sec_raw_off = 0x200
    text_va = 0x1000
    sec_size = 0x200
    sig_off = sec_raw_off + sec_size

    buf = bytearray(sig_off + len(signature_blob))
    buf[0:2] = b"MZ"
    struct.pack_into("<I", buf, 0x3C, pe_off)
    buf[pe_off : pe_off + 4] = b"PE\x00\x00"
    struct.pack_into("<HH", buf, pe_off + 4, 0x8664, 1)
    struct.pack_into("<HH", buf, pe_off + 20, opt_size, 0x2022)
    struct.pack_into("<H", buf, opt_off, 0x20B)

    dd_off = opt_off + 112
    exp_rva = text_va
    struct.pack_into("<II", buf, dd_off, exp_rva, 40)
    struct.pack_into("<II", buf, dd_off + 4 * 8, sig_off, len(signature_blob))

    buf[sec_hdr_off : sec_hdr_off + 8] = b".text\x00\x00\x00"
    struct.pack_into("<IIII", buf, sec_hdr_off + 8, sec_size, text_va, sec_size, sec_raw_off)

    # Export directory at text_va (file offset sec_raw_off)
    funcs_rva = text_va + 0x40
    names_rva = text_va + 0x44
    ords_rva = text_va + 0x48
    name_str_rva = text_va + 0x50
    func_rva = text_va + 0xA0
    struct.pack_into("<IIII", buf, sec_raw_off + 24, 1, funcs_rva, names_rva, ords_rva)
    struct.pack_into("<I", buf, sec_raw_off + 0x40, func_rva)
    struct.pack_into("<I", buf, sec_raw_off + 0x44, name_str_rva)
    struct.pack_into("<H", buf, sec_raw_off + 0x48, 0)
    buf[sec_raw_off + 0x50 : sec_raw_off + 0x50 + len(export_name) + 1] = export_name + b"\x00"
    buf[sec_raw_off + 0xA0 : sec_raw_off + 0xA0 + len(entry_bytes)] = entry_bytes
    buf[sig_off:] = signature_blob
    return bytes(buf)


def test_neutralize_permission_handler_plugin_patches_export_and_strips_signature(tmp_path: Path) -> None:
    """neutralize_permission_handler_plugin がエントリを 0xC3 にパッチし署名除去とチェックサム再計算を行うことを検証します。"""
    dll_path = tmp_path / "permission_handler_windows_plugin.dll"
    raw = _build_minimal_pe64_dll(
        b"PermissionHandlerWindowsPluginRegisterWithRegistrar",
        b"\x40\x53\x48\x83",
        b"\xaa\xbb\xcc\xdd",
    )
    dll_path.write_bytes(raw)

    assert build.neutralize_permission_handler_plugin(dll_path) is True
    patched = dll_path.read_bytes()
    assert len(patched) == len(raw) - 4
    assert patched[0x2A0] == 0xC3

    dd_off = 0x80 + 24 + 112
    assert struct.unpack_from("<II", patched, dd_off + 4 * 8) == (0, 0)
    checksum_off = 0x80 + 24 + 64
    expected_checksum = build._compute_pe_checksum(patched, checksum_off)
    assert struct.unpack_from("<I", patched, checksum_off)[0] == expected_checksum

    assert build.neutralize_permission_handler_plugin(dll_path) is False


def test_write_dpi_manifest_contains_required_elements(tmp_path: Path) -> None:
    """write_dpi_manifest が PerMonitorV2・asInvoker・Windows 10/11 compatibility を含むことを検証します。"""
    manifest_path = tmp_path / "syukatsu-support.exe.manifest"
    build.write_dpi_manifest(manifest_path, (2, 5, 0, 0))

    root = ET.parse(manifest_path).getroot()
    ns = {
        "asm1": "urn:schemas-microsoft-com:asm.v1",
        "asm3": "urn:schemas-microsoft-com:asm.v3",
        "compat": "urn:schemas-microsoft-com:compatibility.v1",
        "ws2005": "http://schemas.microsoft.com/SMI/2005/WindowsSettings",
        "ws2016": "http://schemas.microsoft.com/SMI/2016/WindowsSettings",
    }
    identity = root.find("asm1:assemblyIdentity", ns)
    assert identity is not None
    assert identity.get("name") == "syukatsu-support"
    assert identity.get("version") == "2.5.0.0"

    exec_level = root.find("asm3:trustInfo/asm3:security/asm3:requestedPrivileges/asm3:requestedExecutionLevel", ns)
    assert exec_level is not None
    assert exec_level.get("level") == "asInvoker"

    supported_ids = {
        el.get("Id") for el in root.findall("compat:compatibility/compat:application/compat:supportedOS", ns)
    }
    assert "{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}" in supported_ids

    dpi_aware = root.find("asm3:application/asm3:windowsSettings/ws2005:dpiAware", ns)
    assert dpi_aware is not None
    assert dpi_aware.text == "true/pm"

    dpi_awareness = root.find("asm3:application/asm3:windowsSettings/ws2016:dpiAwareness", ns)
    assert dpi_awareness is not None
    assert dpi_awareness.text == "PerMonitorV2"

    long_path = root.find("asm3:application/asm3:windowsSettings/ws2016:longPathAware", ns)
    assert long_path is not None
    assert long_path.text == "true"


def _build_minimal_pe64_with_rt_manifest(manifest_xml: bytes) -> bytes:
    """テスト用の最小 PE64 バイナリ（.rsrc に RT_MANIFEST を格納）を生成します。"""
    pe_off = 0x80
    opt_off = pe_off + 24
    opt_size = 0xF0
    sec_hdr_off = opt_off + opt_size
    rsrc_raw_off = 0x200
    rsrc_va = 0x1000

    # 3-level Resource Directory: Type(24) -> ID(1) -> Lang(1033) -> DataEntry -> manifest_xml
    # Level 1 (0x00): 16 + 8 = 24 bytes
    # Level 2 (0x18): 16 + 8 = 24 bytes
    # Level 3 (0x30): 16 + 8 = 24 bytes
    # Leaf DataEntry (0x48): 16 bytes
    # Manifest payload (0x58): len(manifest_xml)
    payload_rel = 0x58
    rsrc_size = max(0x200, payload_rel + len(manifest_xml))

    buf = bytearray(rsrc_raw_off + rsrc_size)
    buf[0:2] = b"MZ"
    struct.pack_into("<I", buf, 0x3C, pe_off)
    buf[pe_off : pe_off + 4] = b"PE\x00\x00"
    struct.pack_into("<HH", buf, pe_off + 4, 0x8664, 1)
    struct.pack_into("<HH", buf, pe_off + 20, opt_size, 0x0022)
    struct.pack_into("<H", buf, opt_off, 0x20B)

    dd_off = opt_off + 112
    struct.pack_into("<II", buf, dd_off + 2 * 8, rsrc_va, rsrc_size)

    buf[sec_hdr_off : sec_hdr_off + 8] = b".rsrc\x00\x00\x00"
    struct.pack_into("<IIII", buf, sec_hdr_off + 8, rsrc_size, rsrc_va, rsrc_size, rsrc_raw_off)

    # Level 1: Type = 24 (RT_MANIFEST) -> subdir at 0x18
    struct.pack_into("<HH", buf, rsrc_raw_off + 12, 0, 1)
    struct.pack_into("<II", buf, rsrc_raw_off + 16, 24, 0x80000000 | 0x18)
    # Level 2: ID = 1 -> subdir at 0x30
    struct.pack_into("<HH", buf, rsrc_raw_off + 0x18 + 12, 0, 1)
    struct.pack_into("<II", buf, rsrc_raw_off + 0x18 + 16, 1, 0x80000000 | 0x30)
    # Level 3: Lang = 1033 -> leaf at 0x48
    struct.pack_into("<HH", buf, rsrc_raw_off + 0x30 + 12, 0, 1)
    struct.pack_into("<II", buf, rsrc_raw_off + 0x30 + 16, 1033, 0x48)
    # Leaf IMAGE_RESOURCE_DATA_ENTRY
    struct.pack_into("<II", buf, rsrc_raw_off + 0x48, rsrc_va + payload_rel, len(manifest_xml))
    buf[rsrc_raw_off + payload_rel : rsrc_raw_off + payload_rel + len(manifest_xml)] = manifest_xml
    return bytes(buf)


def test_extract_pe_rt_manifest_parses_rsrc_directory(tmp_path: Path) -> None:
    """extract_pe_rt_manifest が PE .rsrc から RT_MANIFEST XML を抽出できることを検証します。"""
    manifest_path = tmp_path / "app.manifest"
    build.write_dpi_manifest(manifest_path, (2, 5, 0, 0))
    manifest_bytes = manifest_path.read_bytes()

    exe_path = tmp_path / "dummy.exe"
    exe_path.write_bytes(_build_minimal_pe64_with_rt_manifest(manifest_bytes))

    extracted = build.extract_pe_rt_manifest(exe_path)
    assert b"PerMonitorV2" in extracted
    assert b"true/pm" in extracted


def test_built_exe_rt_manifest_contains_per_monitor_v2() -> None:
    """ビルド後の syukatsu-support.exe の PE リソース (RT_MANIFEST) に PerMonitorV2 が含まれることを検証します。"""
    built_exe = PROJECT_ROOT / "dist" / "syukatsu-support" / "syukatsu-support.exe"
    if not built_exe.is_file():
        pytest.skip("Built syukatsu-support.exe not found; run build.py first.")

    rt_manifest = build.extract_pe_rt_manifest(built_exe)
    root = ET.fromstring(rt_manifest)
    ns = {
        "asm3": "urn:schemas-microsoft-com:asm.v3",
        "ws2005": "http://schemas.microsoft.com/SMI/2005/WindowsSettings",
        "ws2016": "http://schemas.microsoft.com/SMI/2016/WindowsSettings",
    }
    dpi_awareness = root.find("asm3:application/asm3:windowsSettings/ws2016:dpiAwareness", ns)
    assert dpi_awareness is not None
    assert dpi_awareness.text == "PerMonitorV2"

    dpi_aware = root.find("asm3:application/asm3:windowsSettings/ws2005:dpiAware", ns)
    assert dpi_aware is not None
    assert dpi_aware.text == "true/pm"

    exec_level = root.find("asm3:trustInfo/asm3:security/asm3:requestedPrivileges/asm3:requestedExecutionLevel", ns)
    assert exec_level is not None
    assert exec_level.get("level") == "asInvoker"


def test_app_smoke_test(tmp_path: Path) -> None:
    """app.run_smoke_test が正常系で status=ok の JSON レポートを出力することを検証します。"""
    report_path = tmp_path / "smoke_report.json"
    result = root_app.run_smoke_test(report_path)
    assert result["status"] == "ok"
    assert result["modes_count"] >= 4
    assert report_path.is_file()


def test_app_smoke_test_reports_prompt_load_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """PromptManager.load_error が設定されている場合に run_smoke_test が error ステータスを返すことを検証します。"""
    from src.core.prompts import PromptManager

    def fake_load(self: PromptManager) -> None:
        self.load_error = "broken system_prompts.json"
        self._prompts = {f"m{i}": "" for i in range(4)}

    monkeypatch.setattr(PromptManager, "_load", fake_load)
    result = root_app.run_smoke_test()
    assert result["status"] == "error"
    assert "broken system_prompts.json" in result["errors"]


def test_app_smoke_test_frozen_branch_checks_flet_view_and_data_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """frozen モードの run_smoke_test が FLET_VIEW_PATH と app_data_dir の分離を検証することを確認します。"""
    fake_exe_dir = tmp_path / "dist"
    fake_exe_dir.mkdir()
    fake_exe = fake_exe_dir / "syukatsu-support.exe"
    fake_exe.write_bytes(b"MZ")
    fake_flet_dir = fake_exe_dir / "_internal" / "flet_client"
    fake_flet_dir.mkdir(parents=True)
    (fake_flet_dir / "flet.exe").write_bytes(b"MZ")
    isolated_data = tmp_path / "localappdata" / "BottiLLC" / "SyukatsuSupport"

    monkeypatch.setattr(root_app, "is_frozen", lambda: True)
    monkeypatch.setattr("src.core.utils.is_frozen", lambda: True)
    monkeypatch.setattr("sys.executable", str(fake_exe))
    monkeypatch.setenv("FLET_VIEW_PATH", str(fake_flet_dir))
    monkeypatch.setattr("src.core.utils.get_app_data_dir", lambda: isolated_data)

    ok_res = root_app.run_smoke_test()
    assert ok_res["status"] == "ok"
    assert ok_res["frozen"] is True

    # Missing flet.exe -> error
    monkeypatch.setenv("FLET_VIEW_PATH", str(tmp_path / "missing_flet"))
    bad_res = root_app.run_smoke_test()
    assert bad_res["status"] == "error"
    assert any("FLET_VIEW_PATH" in e for e in bad_res["errors"])


def test_validate_bundle_version_detects_mismatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """package_msix.validate_bundle_version が EXE 埋め込みバージョンと pyproject.toml の不一致を検出することを検証します。"""
    fake_exe = tmp_path / "syukatsu-support.exe"
    fake_exe.write_bytes(b"MZ")
    manifest_xml = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<assembly xmlns="urn:schemas-microsoft-com:asm.v1">'
        b'<assemblyIdentity type="win32" name="BottiLLC.SyukatsuSupport" version="2.4.0.0"/>'
        b"</assembly>"
    )
    monkeypatch.setattr(build, "extract_pe_rt_manifest", lambda _p: manifest_xml)

    package_msix.validate_bundle_version(fake_exe, "2.4.0.0")
    with pytest.raises(ValueError, match="不一致"):
        package_msix.validate_bundle_version(fake_exe, "2.5.1.0")


def test_build_spec_prefers_tracked_root_prompts_and_installer_cleans_internal() -> None:
    """build_exe.spec がルート system_prompts.json を優先し、installer.iss が {app}\\_internal のみを InstallDelete することを検証します。"""
    spec_text = (PROJECT_ROOT / "build_exe.spec").read_text(encoding="utf-8")
    assert "_prompts_src = Path('system_prompts.json')" in spec_text

    iss_text = (PROJECT_ROOT / "installer.iss").read_text(encoding="utf-8")
    assert "[InstallDelete]" in iss_text
    assert 'Type: filesandordirs; Name: "{app}\\_internal"' in iss_text


def _parse_iss_sections(iss_text: str) -> dict[str, list[str]]:
    """Inno Setup スクリプトをセクション名ごとの非コメント行リストへ分解します。"""
    sections: dict[str, list[str]] = {}
    current_section: str | None = None
    for raw_line in iss_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current_section = line[1:-1].strip()
            sections.setdefault(current_section, [])
            continue
        if current_section is not None:
            sections[current_section].append(line)
    return sections


def test_installer_uninstall_deletes_app_dir_and_config_storage() -> None:
    """installer.iss の UninstallDelete がインストール先と設定/キー/ログ保存領域を削除し、InstallDelete は更新時に設定を保持することを検証します。"""
    iss_text = (PROJECT_ROOT / "installer.iss").read_text(encoding="utf-8")
    sections = _parse_iss_sections(iss_text)

    assert sections.get("InstallDelete") == [
        r'Type: filesandordirs; Name: "{app}\_internal"',
    ]

    uninstall_entries = sections.get("UninstallDelete")
    assert uninstall_entries is not None
    expected_entries = [
        'Type: filesandordirs; Name: "{app}"',
        r'Type: filesandordirs; Name: "{localappdata}\BottiLLC\SyukatsuSupport"',
        r'Type: dirifempty; Name: "{localappdata}\BottiLLC"',
        r'Type: filesandordirs; Name: "{localappdata}\SYUKATSU_Support"',
    ]
    for entry in expected_entries:
        assert entry in uninstall_entries


def test_ensure_utf8_stdio_prevents_cp1252_unicode_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """cp1252 標準出力でも ensure_utf8_stdio() 後は日本語パブリッシャー名を UTF-8 で出力できることを検証します。"""
    import io
    import sys

    buffer = io.BytesIO()
    stream = io.TextIOWrapper(buffer, encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", stream)

    with pytest.raises(UnicodeEncodeError):
        stream.write("合同会社ぼっち")

    build.ensure_utf8_stdio()
    assert stream.encoding.lower().replace("-", "") == "utf8"

    stream.write("[INFO] Manifest Identity: Display=合同会社ぼっち\n")
    stream.flush()
    assert "合同会社ぼっち".encode() in buffer.getvalue()
