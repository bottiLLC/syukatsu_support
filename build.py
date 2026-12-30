# Copyright (C) 2026 合同会社ぼっち (bottiLLC)
#
# PyInstaller 自動ビルド & 検証スクリプト (build.py)

from __future__ import annotations

import contextlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Final

_WINDOWS_VERSION_PATTERN: Final[re.Pattern[str]] = re.compile(r"^(\d+)\.(\d+)(?:\.(\d+))?(?:\.(\d+))?$")
FORBIDDEN_EXACT_NAMES: Final[frozenset[str]] = frozenset({".secret.key", "config.json", ".env"})
FORBIDDEN_SUFFIXES: Final[tuple[str, ...]] = (".log", ".pfx", ".p12", ".pem", ".key", ".pyc")
FORBIDDEN_DIR_NAMES: Final[frozenset[str]] = frozenset({"__pycache__"})
ALLOWED_BUNDLE_RELATIVE_PATHS: Final[frozenset[str]] = frozenset({"_internal/certifi/cacert.pem", "certifi/cacert.pem"})


def parse_windows_version(raw_version: str) -> tuple[int, int, int, int]:
    """バージョン文字列を厳格な 4 部 Windows バージョンタプル (uint16 x 4) に変換します。"""
    match = _WINDOWS_VERSION_PATTERN.fullmatch(raw_version.strip())
    if match is None:
        raise ValueError(f"Invalid Windows/MSIX version format: {raw_version!r}")
    parts = [int(group) if group is not None else 0 for group in match.groups()]
    if any(part < 0 or part > 65535 for part in parts):
        raise ValueError(f"Windows/MSIX version component out of range (0..65535): {raw_version!r}")
    return (parts[0], parts[1], parts[2], parts[3])


def is_forbidden_package_path(rel_path: str | Path) -> bool:
    """配布パッケージ内に混入してはならないシークレット・ログ・一時ファイルかを判定します。"""
    norm = str(rel_path).replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    norm = norm.lower()
    if not norm or norm in ALLOWED_BUNDLE_RELATIVE_PATHS:
        return False
    parts = norm.split("/")
    if any(segment in FORBIDDEN_DIR_NAMES for segment in parts[:-1]):
        return True
    name = parts[-1]
    return (
        name in FORBIDDEN_EXACT_NAMES
        or name.startswith(".env.")
        or any(name.endswith(suffix) for suffix in FORBIDDEN_SUFFIXES)
    )


def find_forbidden_package_files(root_dir: Path) -> list[str]:
    """指定ディレクトリ配下に混入した禁止ファイルの相対パス一覧（POSIX形式・昇順）を返します。"""
    found = [
        p.relative_to(root_dir).as_posix()
        for p in root_dir.rglob("*")
        if p.is_file() and is_forbidden_package_path(p.relative_to(root_dir))
    ]
    return sorted(found)


def read_project_version(project_dir: Path) -> tuple[int, int, int, int]:
    """pyproject.toml から 4 桁の Windows バージョンタプルを読み取ります。"""
    pyproject_path = project_dir / "pyproject.toml"
    with pyproject_path.open("rb") as f:
        data = tomllib.load(f)
    raw_version = str(data.get("project", {}).get("version", "1.0.0"))
    return parse_windows_version(raw_version)


def write_version_info(output_path: Path, version_tuple: tuple[int, int, int, int]) -> None:
    """PyInstaller 用の Windows バージョン情報リソースファイルを生成します。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ver_str = ".".join(str(x) for x in version_tuple)
    content = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={version_tuple},
    prodvers={version_tuple},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo(
      [
        StringTable(
          '041104B0',
          [
            StringStruct('CompanyName', '合同会社ぼっち'),
            StringStruct('FileDescription', 'SYUKATSU Support デスクトップアプリ'),
            StringStruct('FileVersion', '{ver_str}'),
            StringStruct('InternalName', 'syukatsu-support'),
            StringStruct('LegalCopyright', 'Copyright (C) 2026 合同会社ぼっち (bottiLLC)'),
            StringStruct('OriginalFilename', 'syukatsu-support.exe'),
            StringStruct('ProductName', 'SYUKATSU Support'),
            StringStruct('ProductVersion', '{ver_str}')
          ]
        )
      ]
    ),
    VarFileInfo([VarStruct('Translation', [0x0411, 1200])])
  ]
)
"""
    output_path.write_text(content, encoding="utf-8")


def write_dpi_manifest(output_path: Path, version_tuple: tuple[int, int, int, int]) -> None:
    """PyInstaller 用の PerMonitorV2 DPI 対応 Win32 マニフェストファイルを生成します。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ver_str = ".".join(str(x) for x in version_tuple)
    content = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <assemblyIdentity type="win32" name="syukatsu-support" version="{ver_str}" processorArchitecture="amd64" />
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3">
    <security>
      <requestedPrivileges>
        <requestedExecutionLevel level="asInvoker" uiAccess="false" />
      </requestedPrivileges>
    </security>
  </trustInfo>
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1">
    <application>
      <supportedOS Id="{{e2011457-1546-43c5-a5fe-008deee3d3f0}}" />
      <supportedOS Id="{{35138b9a-5d96-4fbd-8e2d-a2440225f93a}}" />
      <supportedOS Id="{{4a2f28e3-53b9-4441-ba9c-d69d4a4a6e38}}" />
      <supportedOS Id="{{1f676c76-80e1-4239-95bb-83d0f6d0da78}}" />
      <supportedOS Id="{{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}}" />
    </application>
  </compatibility>
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>
      <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>
      <dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitorV2</dpiAwareness>
    </windowsSettings>
  </application>
  <dependency>
    <dependentAssembly>
      <assemblyIdentity type="win32" name="Microsoft.Windows.Common-Controls" version="6.0.0.0" processorArchitecture="*" publicKeyToken="6595b64144ccf1df" language="*" />
    </dependentAssembly>
  </dependency>
</assembly>
"""
    output_path.write_text(content, encoding="utf-8")


def _compute_pe_checksum(data: bytes, checksum_offset: int) -> int:
    """Windows PE チェックサム (16-bit one's complement fold + file length) を計算します。"""
    padded = data + (b"\x00" if len(data) % 2 else b"")
    total = 0
    for offset in range(0, len(padded), 2):
        if offset in (checksum_offset, checksum_offset + 2):
            continue
        total += int.from_bytes(padded[offset : offset + 2], "little")
        total = (total & 0xFFFF) + (total >> 16)
    total = (total & 0xFFFF) + (total >> 16)
    return (total + len(data)) & 0xFFFFFFFF


def neutralize_permission_handler_plugin(dll_path: Path) -> bool:
    """permission_handler_windows_plugin.dll の起動時 Geolocator 初期化を無効化し、署名をクリーンに除去します。"""
    if not dll_path.is_file():
        return False

    data = dll_path.read_bytes()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    num_sec = struct.unpack_from("<H", data, pe + 6)[0]
    opt_size = struct.unpack_from("<H", data, pe + 20)[0]
    opt_off = pe + 24
    magic = struct.unpack_from("<H", data, opt_off)[0]
    if magic != 0x20B:
        raise ValueError(f"Unsupported PE magic 0x{magic:x} in {dll_path}")

    checksum_off = opt_off + 64
    dd_off = opt_off + 112
    exp_rva, _ = struct.unpack_from("<II", data, dd_off)
    sec_dir_off, sec_dir_sz = struct.unpack_from("<II", data, dd_off + 4 * 8)

    sec_off = opt_off + opt_size
    sections: list[tuple[int, int, int]] = []
    for i in range(num_sec):
        entry = sec_off + i * 40
        vsize, vaddr, rsize, rptr = struct.unpack_from("<IIII", data, entry + 8)
        sections.append((vaddr, max(vsize, rsize), rptr))

    def rva_to_offset(rva: int) -> int:
        for va, vs, rp in sections:
            if va <= rva < va + vs:
                return rp + (rva - va)
        raise ValueError(f"RVA 0x{rva:x} outside PE sections in {dll_path}")

    exp_off = rva_to_offset(exp_rva)
    num_names = struct.unpack_from("<I", data, exp_off + 24)[0]
    funcs_off = rva_to_offset(struct.unpack_from("<I", data, exp_off + 28)[0])
    names_off = rva_to_offset(struct.unpack_from("<I", data, exp_off + 32)[0])
    ords_off = rva_to_offset(struct.unpack_from("<I", data, exp_off + 36)[0])

    target_symbol = b"PermissionHandlerWindowsPluginRegisterWithRegistrar"
    func_off: int | None = None
    for i in range(num_names):
        name_rva = struct.unpack_from("<I", data, names_off + i * 4)[0]
        name_start = rva_to_offset(name_rva)
        name_end = data.index(b"\x00", name_start)
        if data[name_start:name_end] == target_symbol:
            ord_idx = struct.unpack_from("<H", data, ords_off + i * 2)[0]
            func_rva = struct.unpack_from("<I", data, funcs_off + ord_idx * 4)[0]
            func_off = rva_to_offset(func_rva)
            break

    if func_off is None:
        raise ValueError(f"Export {target_symbol.decode()} not found in {dll_path}")

    if data[func_off] == 0xC3 and sec_dir_off == 0 and sec_dir_sz == 0:
        return False

    buf = bytearray(data)
    buf[func_off] = 0xC3
    struct.pack_into("<II", buf, dd_off + 4 * 8, 0, 0)
    if sec_dir_off > 0 and sec_dir_sz > 0 and sec_dir_off + sec_dir_sz == len(buf):
        del buf[sec_dir_off:]
    new_checksum = _compute_pe_checksum(bytes(buf), checksum_off)
    struct.pack_into("<I", buf, checksum_off, new_checksum)
    dll_path.write_bytes(bytes(buf))
    return True


def extract_pe_rt_manifest(pe_path: Path) -> bytes:
    """PE ファイルの .rsrc リソースディレクトリから RT_MANIFEST (Type=24) のバイト列を抽出します。"""
    data = pe_path.read_bytes()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    num_sec = struct.unpack_from("<H", data, pe + 6)[0]
    opt_size = struct.unpack_from("<H", data, pe + 20)[0]
    opt_off = pe + 24
    magic = struct.unpack_from("<H", data, opt_off)[0]
    if magic not in (0x10B, 0x20B):
        raise ValueError(f"Unsupported PE magic 0x{magic:x} in {pe_path}")

    dd_off = opt_off + (112 if magic == 0x20B else 96)
    rsrc_rva, rsrc_sz = struct.unpack_from("<II", data, dd_off + 2 * 8)
    if rsrc_rva == 0 or rsrc_sz == 0:
        raise ValueError(f"Missing PE resource directory in {pe_path}")

    sec_off = opt_off + opt_size
    sections: list[tuple[int, int, int]] = []
    for i in range(num_sec):
        entry = sec_off + i * 40
        vsize, vaddr, rsize, rptr = struct.unpack_from("<IIII", data, entry + 8)
        sections.append((vaddr, max(vsize, rsize), rptr))

    def rva_to_offset(rva: int) -> int:
        for va, vs, rp in sections:
            if va <= rva < va + vs:
                return rp + (rva - va)
        raise ValueError(f"RVA 0x{rva:x} outside PE sections in {pe_path}")

    rsrc_off = rva_to_offset(rsrc_rva)

    def iter_entries(dir_off: int) -> list[tuple[int, int]]:
        num_named, num_id = struct.unpack_from("<HH", data, dir_off + 12)
        entries: list[tuple[int, int]] = []
        base = dir_off + 16
        for idx in range(num_named + num_id):
            name_or_id, offset_to_data = struct.unpack_from("<II", data, base + idx * 8)
            entries.append((name_or_id, offset_to_data))
        return entries

    manifest_type_off: int | None = None
    for name_or_id, offset_to_data in iter_entries(rsrc_off):
        if name_or_id == 24 and (offset_to_data & 0x80000000):
            manifest_type_off = rsrc_off + (offset_to_data & 0x7FFFFFFF)
            break
    if manifest_type_off is None:
        raise ValueError(f"RT_MANIFEST (type 24) not found in {pe_path}")

    name_entries = iter_entries(manifest_type_off)
    if not name_entries or not (name_entries[0][1] & 0x80000000):
        raise ValueError(f"RT_MANIFEST name directory missing in {pe_path}")
    lang_dir_off = rsrc_off + (name_entries[0][1] & 0x7FFFFFFF)

    lang_entries = iter_entries(lang_dir_off)
    if not lang_entries or (lang_entries[0][1] & 0x80000000):
        raise ValueError(f"RT_MANIFEST data entry missing in {pe_path}")
    data_entry_off = rsrc_off + lang_entries[0][1]

    data_rva, data_size = struct.unpack_from("<II", data, data_entry_off)
    data_off = rva_to_offset(data_rva)
    return data[data_off : data_off + data_size]


def ensure_utf8_stdio() -> None:
    """英語ロケール Windows CI (cp1252) 等でも日本語ログ出力で UnicodeEncodeError を起こさないよう UTF-8 へ再設定します。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            with contextlib.suppress(AttributeError, OSError, ValueError):
                reconfigure(encoding="utf-8", errors="replace")


def main() -> None:
    """PyInstaller (--onedir) を使用して実行可能バイナリ群の自動ビルドと検証を実行します。"""
    ensure_utf8_stdio()
    project_dir = Path(__file__).resolve().parent
    spec_file = project_dir / "build_exe.spec"
    dist_bundle_dir = project_dir / "dist" / "syukatsu-support"
    target_exe = dist_bundle_dir / "syukatsu-support.exe"
    icon_file = project_dir / "assets" / "app.ico"
    version_info_file = project_dir / "build" / "version_info.txt"
    manifest_file = project_dir / "build" / "syukatsu-support.exe.manifest"

    print("=" * 60)
    print("  SYUKATSU Support - Executable Build & Verification Script")
    print("=" * 60)
    print(f"[INFO] Project Root: {project_dir}")
    print(f"[INFO] Spec File:    {spec_file}")
    print()

    # 1. 実行中の同一プロセスの終了確認
    print("[1/5] Checking and terminating running instances...")
    if os.name == "nt":
        for proc_name in ["syukatsu-support.exe", "flet.exe", "flet_desktop.exe"]:
            subprocess.run(["taskkill", "/F", "/IM", proc_name], capture_output=True)

    # 2. アイコンおよびバージョン情報の準備
    print("[2/5] Preparing icon and version info...")
    if not icon_file.exists():
        res = subprocess.run(
            [sys.executable, str(project_dir / "scripts" / "generate_store_assets.py")],
            cwd=project_dir,
        )
        if res.returncode != 0:
            print("[ERROR] Store assets / icon generation failed.")
            sys.exit(res.returncode)

    version_tuple = read_project_version(project_dir)
    write_version_info(version_info_file, version_tuple)
    print(f"[INFO] Version Info: {'.'.join(str(x) for x in version_tuple)} -> {version_info_file}")
    write_dpi_manifest(manifest_file, version_tuple)
    print(f"[INFO] Win32 DPI Manifest: {manifest_file}")

    # 3. PyInstaller ビルド実行 (--onedir)
    print("[3/5] Preparing Flet Desktop client & executing PyInstaller build...")
    build_env = os.environ.copy()
    if os.name == "nt":
        import flet_desktop

        client_dir = flet_desktop.ensure_client_cached() / "flet"
        if not (client_dir / "flet.exe").is_file():
            print(f"[ERROR] Flet Desktop client executable not found in: {client_dir}")
            sys.exit(1)
        build_env["FLET_BUNDLE_CLIENT_DIR"] = str(client_dir)
        print(f"[INFO] Flet Desktop Client: {client_dir}")

    cmd = [sys.executable, "-m", "PyInstaller", "build_exe.spec", "-y"]
    result = subprocess.run(cmd, cwd=project_dir, env=build_env)

    if result.returncode != 0:
        print("\n[ERROR] PyInstaller build failed with exit code:", result.returncode)
        sys.exit(result.returncode)

    # 4. 成果物の検証
    print("\n[4/5] Verifying generated build artifacts...")
    if not target_exe.exists():
        print(f"[ERROR] Expected executable not found at: {target_exe}")
        sys.exit(1)

    total_bytes = sum(p.stat().st_size for p in dist_bundle_dir.rglob("*") if p.is_file())
    total_mb = total_bytes / (1024 * 1024)
    print(f"[SUCCESS] Executable created: {target_exe}")
    print(f"[INFO] Bundle Total Size: {total_mb:.2f} MB")

    # 5. 同梱リソース検証 (system_prompts.json / python-docx default.docx / flet.exe / app.ico)
    print("\n[5/5] Verifying bundled runtime resources...")
    required_bundled = [
        dist_bundle_dir / "_internal" / "data" / "system_prompts.json",
        dist_bundle_dir / "_internal" / "docx" / "templates" / "default.docx",
        dist_bundle_dir / "_internal" / "assets" / "app.ico",
    ]
    if os.name == "nt":
        required_bundled.append(dist_bundle_dir / "_internal" / "flet_client" / "flet.exe")
    missing = [p for p in required_bundled if not p.exists()]
    if missing:
        for path in missing:
            print(f"[ERROR] Missing bundled resource: {path}")
        sys.exit(1)

    for path in required_bundled:
        print(f"[INFO] Confirmed bundled resource: {path.relative_to(dist_bundle_dir)}")

    forbidden_files = find_forbidden_package_files(dist_bundle_dir)
    if forbidden_files:
        print(f"[ERROR] Forbidden secret/config/temp files found in bundle: {forbidden_files}")
        sys.exit(1)
    print("[INFO] Confirmed no forbidden secret/config/temp files in bundle.")

    if os.name == "nt":
        duplicate_dlls = [
            dist_bundle_dir / "_internal" / "flutter_windows.dll",
            dist_bundle_dir / "_internal" / "libmpv-2.dll",
        ]
        found_duplicates = [p for p in duplicate_dlls if p.exists()]
        if found_duplicates:
            for dup in found_duplicates:
                print(f"[ERROR] Duplicate Flet DLL detected in _internal/: {dup}")
            sys.exit(1)
        print("[INFO] Confirmed no duplicate Flet DLLs in _internal/ root.")

        perm_dll = dist_bundle_dir / "_internal" / "flet_client" / "permission_handler_windows_plugin.dll"
        if neutralize_permission_handler_plugin(perm_dll):
            print("[INFO] Neutralized permission_handler_windows_plugin.dll (disabled startup Geolocator).")

        rt_manifest = extract_pe_rt_manifest(target_exe)
        if b"PerMonitorV2" not in rt_manifest or b"true/pm" not in rt_manifest:
            print(f"[ERROR] PerMonitorV2 RT_MANIFEST not embedded in: {target_exe}")
            sys.exit(1)
        print("[INFO] Confirmed PerMonitorV2 RT_MANIFEST embedded in syukatsu-support.exe.")

        print("[INFO] Running frozen executable smoke test...")
        with tempfile.TemporaryDirectory() as tmp_dir:
            report_path = Path(tmp_dir) / "smoke_report.json"
            try:
                smoke_res = subprocess.run(
                    [str(target_exe), "--smoke-test", "--smoke-test-report", str(report_path)],
                    cwd=dist_bundle_dir,
                    timeout=60,
                )
            except subprocess.TimeoutExpired:
                print("[ERROR] Frozen executable smoke test timed out after 60s.")
                sys.exit(1)
            if smoke_res.returncode != 0 or not report_path.is_file():
                print(f"[ERROR] Frozen executable smoke test failed (exit={smoke_res.returncode}).")
                if report_path.is_file():
                    print(report_path.read_text(encoding="utf-8"))
                sys.exit(1)
            report_data = json.loads(report_path.read_text(encoding="utf-8"))
            if report_data.get("status") != "ok":
                print(f"[ERROR] Smoke test reported errors: {report_data}")
                sys.exit(1)
            print(
                "[INFO] Frozen smoke test passed: "
                f"modes={report_data.get('modes_count')}, app_data_dir={report_data.get('app_data_dir')}"
            )

    print("\n" + "=" * 60)
    print("  Build completed successfully! Product ready in dist/syukatsu-support/")
    print("=" * 60)


if __name__ == "__main__":
    main()
