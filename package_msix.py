# Copyright (C) 2026 合同会社ぼっち (bottiLLC)
#
# Windows Store (MSIX) 自動パッケージ化 & 検証スクリプト (package_msix.py)

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Final

_APPX_NS = "http://schemas.microsoft.com/appx/manifest/foundation/windows10"
_UAP_NS = "http://schemas.microsoft.com/appx/manifest/uap/windows10"
_RESCAP_NS = "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
PLACEHOLDER_PUBLISHERS: Final[frozenset[str]] = frozenset({"CN=BottiLLC"})


def find_makeappx() -> Path | None:
    """Windows SDK 内の MakeAppx.exe を探索します。"""
    kits_root = Path(r"C:\Program Files (x86)\Windows Kits\10\bin")
    if kits_root.exists():
        candidates = list(kits_root.glob("*/x64/MakeAppx.exe"))
        if candidates:
            return sorted(candidates)[-1]
    which_makeappx = shutil.which("MakeAppx.exe")
    if which_makeappx:
        return Path(which_makeappx)
    return None


def read_msix_version(project_dir: Path) -> str:
    """pyproject.toml のバージョンを 4 桁の MSIX バージョン (X.Y.Z.0) へ変換します。"""
    pyproject_path = project_dir / "pyproject.toml"
    with pyproject_path.open("rb") as f:
        data = tomllib.load(f)
    raw_version = str(data.get("project", {}).get("version", "1.0.0"))
    parts = [str(int(p)) for p in raw_version.split(".")[:3]]
    while len(parts) < 3:
        parts.append("0")
    return f"{'.'.join(parts)}.0"


def is_placeholder_identity(identity_name: str, publisher: str) -> bool:
    """Partner Center 発行前のプレースホルダ ID / Publisher が残っているか判定します。"""
    return not identity_name.strip() or not publisher.strip() or publisher.strip() in PLACEHOLDER_PUBLISHERS


def prepare_manifest(manifest_src: Path, manifest_dst: Path, version: str) -> tuple[str, str, str]:
    """ステージング用の AppxManifest.xml を生成し、バージョンおよび環境変数由来の ID を反映します。"""
    ET.register_namespace("", _APPX_NS)
    ET.register_namespace("uap", _UAP_NS)
    ET.register_namespace("rescap", _RESCAP_NS)

    tree = ET.parse(manifest_src)
    root = tree.getroot()

    identity_name = ""
    publisher = ""
    publisher_display_name = ""

    identity = root.find(f"{{{_APPX_NS}}}Identity")
    if identity is not None:
        identity.set("Version", version)
        env_name = os.environ.get("MSIX_IDENTITY_NAME", "").strip()
        env_publisher = os.environ.get("MSIX_PUBLISHER", "").strip()
        if env_name:
            identity.set("Name", env_name)
        if env_publisher:
            identity.set("Publisher", env_publisher)
        identity_name = identity.get("Name", "")
        publisher = identity.get("Publisher", "")

    props = root.find(f"{{{_APPX_NS}}}Properties")
    if props is not None:
        pub_disp = props.find(f"{{{_APPX_NS}}}PublisherDisplayName")
        env_pub_disp = os.environ.get("MSIX_PUBLISHER_DISPLAY_NAME", "").strip()
        if pub_disp is not None:
            if env_pub_disp:
                pub_disp.text = env_pub_disp
            publisher_display_name = pub_disp.text or ""

    tree.write(manifest_dst, encoding="utf-8", xml_declaration=True)
    return identity_name, publisher, publisher_display_name


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """コマンドライン引数を解析します。"""
    parser = argparse.ArgumentParser(description="SYUKATSU Support MSIX パッケージャ")
    parser.add_argument(
        "--stage-only",
        action="store_true",
        help="MakeAppx.exe を実行せず、dist/msix_stage/ のステージング構成のみ作成して終了します。",
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="既存の dist/syukatsu-support/ が存在しても build.py を再実行して最新バンドルを作成します。",
    )
    parser.add_argument(
        "--strict-identity",
        action="store_true",
        help="Partner Center 用の正式な Identity/Publisher が未設定（プレースホルダ）の場合にエラー終了します。",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Windows Store 向け MSIX パッケージの作成およびステージングを実行します。"""
    args = parse_args(argv)
    project_dir = Path(__file__).resolve().parent
    dist_dir = project_dir / "dist"
    bundle_dir = dist_dir / "syukatsu-support"
    target_exe = bundle_dir / "syukatsu-support.exe"
    stage_dir = dist_dir / "msix_stage"
    target_msix = dist_dir / "syukatsu-support.msix"
    manifest_src = project_dir / "AppxManifest.xml"
    assets_src = project_dir / "assets"

    print("=" * 60)
    print("  SYUKATSU Support - Windows Store (MSIX) Packaging Script")
    print("=" * 60)

    # 1. --onedir 実行可能バンドルの確認・ビルド
    print("[1/5] Verifying --onedir executable bundle...")
    if args.rebuild or not target_exe.exists():
        reason = "--rebuild specified" if args.rebuild else "Executable bundle not found"
        print(f"[INFO] {reason}. Triggering build.py...")
        res = subprocess.run([sys.executable, str(project_dir / "build.py")], cwd=project_dir)
        if res.returncode != 0:
            print("[ERROR] Build failed. Aborting packaging.")
            sys.exit(res.returncode)

    # 2. Store Assets の確認
    print("[2/5] Ensuring Windows Store visual assets...")
    required_assets = [
        "StoreLogo.png",
        "Square44x44Logo.png",
        "Square150x150Logo.png",
        "Wide310x150Logo.png",
        "SplashScreen.png",
    ]
    missing_assets = [a for a in required_assets if not (assets_src / a).exists()]
    if missing_assets:
        print(f"[INFO] Missing assets: {missing_assets}. Generating...")
        res = subprocess.run(
            [sys.executable, str(project_dir / "scripts" / "generate_store_assets.py")],
            cwd=project_dir,
        )
        if res.returncode != 0:
            print("[ERROR] Asset generation failed.")
            sys.exit(res.returncode)

    # 3. ステージングディレクトリの構築
    print(f"[3/5] Assembling --onedir layout into {stage_dir}...")
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    shutil.copytree(bundle_dir, stage_dir)

    msix_version = read_msix_version(project_dir)
    identity_name, publisher, publisher_display_name = prepare_manifest(
        manifest_src, stage_dir / "AppxManifest.xml", msix_version
    )
    print(f"[INFO] Manifest Version synced: {msix_version}")
    print(f"[INFO] Manifest Identity: Name={identity_name}, Publisher={publisher}, Display={publisher_display_name}")

    if is_placeholder_identity(identity_name, publisher):
        msg = (
            "AppxManifest.xml にプレースホルダの Publisher/Identity が使用されています。"
            "Partner Center 提出用パッケージを作成するには環境変数 "
            "MSIX_IDENTITY_NAME / MSIX_PUBLISHER を設定してください。"
        )
        if args.strict_identity:
            print(f"[ERROR] {msg}")
            sys.exit(1)
        print(f"[WARNING] {msg}")

    assets_stage = stage_dir / "assets"
    assets_stage.mkdir(exist_ok=True)
    for asset_name in required_assets:
        shutil.copy2(assets_src / asset_name, assets_stage / asset_name)

    if args.stage_only:
        print("\n[SUCCESS] MSIX staging directory prepared (--stage-only).")
        print(f"[INFO] Layout Staging Directory: {stage_dir}")
        return

    # 4. MSIX パッケージ生成 (MakeAppx.exe 必須・/nv なし正規検証)
    print("[4/5] Packaging into MSIX container via MakeAppx.exe...")
    makeappx_exe = find_makeappx()
    if not makeappx_exe:
        print("[ERROR] Windows SDK (MakeAppx.exe) が見つかりません。")
        print("        Store 提出用の正規 .msix を生成するには MakeAppx.exe が必須です。")
        print("        対処方法:")
        print("        1) GitHub Actions の 'Build Windows MSIX' ワークフローを実行して成果物を取得する")
        print("        2) ローカルに Windows 10/11 SDK をインストールしてから再実行する")
        print(f"        ※ ステージング構成のみは {stage_dir} に生成済みです。")
        sys.exit(1)

    print(f"[INFO] Found Windows SDK MakeAppx: {makeappx_exe}")
    if target_msix.exists():
        target_msix.unlink()

    cmd = [
        str(makeappx_exe),
        "pack",
        "/d",
        str(stage_dir),
        "/p",
        str(target_msix),
        "/o",
    ]
    result = subprocess.run(cmd)
    if result.returncode != 0:
        print(f"[ERROR] MakeAppx failed with code {result.returncode}")
        sys.exit(result.returncode)

    # 5. パッケージ成果物の検証
    print("\n[5/5] Verifying MSIX package...")
    if not target_msix.exists():
        print(f"[ERROR] Expected MSIX package not found at: {target_msix}")
        sys.exit(1)

    size_mb = target_msix.stat().st_size / (1024 * 1024)
    print(f"[SUCCESS] MSIX Package created: {target_msix}")
    print(f"[INFO] Package Size: {size_mb:.2f} MB")
    print(f"[INFO] Layout Staging Directory: {stage_dir}")


if __name__ == "__main__":
    main()
