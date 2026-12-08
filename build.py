# Copyright (C) 2026 合同会社ぼっち (bottiLLC)
#
# PyInstaller 自動ビルド & 検証スクリプト (build.py)

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path


def read_project_version(project_dir: Path) -> tuple[int, int, int, int]:
    """pyproject.toml から 4 桁の Windows バージョンタプルを読み取ります。"""
    pyproject_path = project_dir / "pyproject.toml"
    with pyproject_path.open("rb") as f:
        data = tomllib.load(f)
    raw_version = str(data.get("project", {}).get("version", "1.0.0"))
    parts = [int(p) for p in raw_version.split(".")[:3]]
    while len(parts) < 3:
        parts.append(0)
    return (parts[0], parts[1], parts[2], 0)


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


def main() -> None:
    """PyInstaller (--onedir) を使用して実行可能バイナリ群の自動ビルドと検証を実行します。"""
    project_dir = Path(__file__).resolve().parent
    spec_file = project_dir / "build_exe.spec"
    dist_bundle_dir = project_dir / "dist" / "syukatsu-support"
    target_exe = dist_bundle_dir / "syukatsu-support.exe"
    icon_file = project_dir / "assets" / "app.ico"
    version_info_file = project_dir / "build" / "version_info.txt"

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

        print("[INFO] Running frozen executable smoke test...")
        with tempfile.TemporaryDirectory() as tmp_dir:
            report_path = Path(tmp_dir) / "smoke_report.json"
            smoke_res = subprocess.run(
                [str(target_exe), "--smoke-test", "--smoke-test-report", str(report_path)],
                cwd=dist_bundle_dir,
                timeout=60,
            )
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
