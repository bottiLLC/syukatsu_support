# Copyright (C) 2026 合同会社ぼっち (bottiLLC)
#
# Windows Store (MSIX) 自動パッケージ化 & 検証スクリプト (package_msix.py)

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Final

import build

_APPX_NS = "http://schemas.microsoft.com/appx/manifest/foundation/windows10"
_UAP_NS = "http://schemas.microsoft.com/appx/manifest/uap/windows10"
_RESCAP_NS = "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
PLACEHOLDER_IDENTITY_NAMES: Final[frozenset[str]] = frozenset({"BottiLLC.SyukatsuSupport"})
PLACEHOLDER_PUBLISHERS: Final[frozenset[str]] = frozenset({"CN=BottiLLC"})
REQUIRED_STORE_ASSETS: Final[tuple[str, ...]] = (
    "StoreLogo.png",
    "Square44x44Logo.png",
    "Square150x150Logo.png",
    "Wide310x150Logo.png",
    "SplashScreen.png",
    "StoreLogo.scale-200.png",
    "Square44x44Logo.scale-200.png",
    "Square150x150Logo.scale-200.png",
    "Wide310x150Logo.scale-200.png",
    "SplashScreen.scale-200.png",
    "Square44x44Logo.targetsize-16_altform-unplated.png",
    "Square44x44Logo.targetsize-24_altform-unplated.png",
    "Square44x44Logo.targetsize-32_altform-unplated.png",
    "Square44x44Logo.targetsize-48_altform-unplated.png",
    "Square44x44Logo.targetsize-256_altform-unplated.png",
    "Square44x44Logo.targetsize-16_altform-lightunplated.png",
    "Square44x44Logo.targetsize-24_altform-lightunplated.png",
    "Square44x44Logo.targetsize-32_altform-lightunplated.png",
    "Square44x44Logo.targetsize-48_altform-lightunplated.png",
    "Square44x44Logo.targetsize-256_altform-lightunplated.png",
)
FORBIDDEN_PACKAGE_FILES: Final[frozenset[str]] = frozenset({".secret.key", "config.json", ".env"})


def find_sdk_tool(tool_name: str) -> Path | None:
    """Windows SDK 内の指定ツール（MakeAppx.exe / MakePri.exe 等）を探索します。"""
    kits_root = Path(r"C:\Program Files (x86)\Windows Kits\10\bin")
    if kits_root.exists():
        candidates = list(kits_root.glob(f"*/x64/{tool_name}"))
        if candidates:
            return sorted(candidates)[-1]
    which_tool = shutil.which(tool_name)
    if which_tool:
        return Path(which_tool)
    return None


def find_makeappx() -> Path | None:
    """Windows SDK 内の MakeAppx.exe を探索します。"""
    return find_sdk_tool("MakeAppx.exe")


def find_makepri() -> Path | None:
    """Windows SDK 内の MakePri.exe を探索します。"""
    return find_sdk_tool("MakePri.exe")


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
    norm_name = identity_name.strip()
    norm_pub = publisher.strip()
    return (
        not norm_name
        or norm_name in PLACEHOLDER_IDENTITY_NAMES
        or not norm_pub
        or norm_pub in PLACEHOLDER_PUBLISHERS
        or not norm_pub.startswith("CN=")
    )


def prepare_manifest(manifest_src: Path, manifest_dst: Path, version: str) -> tuple[str, str, str]:
    """ステージング用の AppxManifest.xml を生成し、バージョンおよび環境変数由来の ID / 表示名を反映します。"""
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

    env_display_name = os.environ.get("MSIX_DISPLAY_NAME", "").strip()
    props = root.find(f"{{{_APPX_NS}}}Properties")
    if props is not None:
        if env_display_name:
            disp = props.find(f"{{{_APPX_NS}}}DisplayName")
            if disp is not None:
                disp.text = env_display_name
        pub_disp = props.find(f"{{{_APPX_NS}}}PublisherDisplayName")
        env_pub_disp = os.environ.get("MSIX_PUBLISHER_DISPLAY_NAME", "").strip()
        if pub_disp is not None:
            if env_pub_disp:
                pub_disp.text = env_pub_disp
            publisher_display_name = pub_disp.text or ""

    if env_display_name:
        apps = root.find(f"{{{_APPX_NS}}}Applications")
        if apps is not None:
            for app_elem in apps.findall(f"{{{_APPX_NS}}}Application"):
                visual = app_elem.find(f"{{{_UAP_NS}}}VisualElements")
                if visual is not None:
                    visual.set("DisplayName", env_display_name)

    tree.write(manifest_dst, encoding="utf-8", xml_declaration=True)
    return identity_name, publisher, publisher_display_name


def sanitize_staging_dir(stage_dir: Path) -> list[Path]:
    """MSIX (OPC) 非互換の不要ディレクトリ（[Content_Types].xml を含む未パックテンプレート等）を除外し、位置情報プラグインを無効化します。"""
    removed: list[Path] = []
    unpacked_docx_template = stage_dir / "_internal" / "docx" / "templates" / "default-docx-template"
    if unpacked_docx_template.exists():
        shutil.rmtree(unpacked_docx_template)
        removed.append(unpacked_docx_template)
    perm_dll = stage_dir / "_internal" / "flet_client" / "permission_handler_windows_plugin.dll"
    build.neutralize_permission_handler_plugin(perm_dll)
    return removed


def validate_staging_layout(stage_dir: Path) -> None:
    """ステージングディレクトリのマニフェスト・必須ファイル・機密ファイル非混入を検証します。"""
    manifest_path = stage_dir / "AppxManifest.xml"
    if not manifest_path.is_file():
        raise ValueError(f"Missing AppxManifest.xml in staging directory: {manifest_path}")

    root = ET.parse(manifest_path).getroot()
    identity = root.find(f"{{{_APPX_NS}}}Identity")
    if identity is None:
        raise ValueError("Missing <Identity> element in AppxManifest.xml")

    for attr in ("Name", "Publisher", "Version", "ProcessorArchitecture"):
        if not identity.get(attr, "").strip():
            raise ValueError(f"Missing or empty Identity/@{attr} in AppxManifest.xml")

    apps = root.find(f"{{{_APPX_NS}}}Applications")
    if apps is None:
        raise ValueError("Missing <Applications> element in AppxManifest.xml")
    app_elems = apps.findall(f"{{{_APPX_NS}}}Application")
    if not app_elems:
        raise ValueError("No <Application> elements found in AppxManifest.xml")
    for app_elem in app_elems:
        executable = app_elem.get("Executable", "").strip()
        if not executable or not (stage_dir / executable).is_file():
            raise ValueError(f"Application Executable not found in staging directory: {executable!r}")

    prompts_path = stage_dir / "_internal" / "data" / "system_prompts.json"
    if not prompts_path.is_file():
        raise ValueError(f"Missing bundled system_prompts.json: {prompts_path}")

    assets_dir = stage_dir / "assets"
    missing_assets = [name for name in REQUIRED_STORE_ASSETS if not (assets_dir / name).is_file()]
    if missing_assets:
        raise ValueError(f"Missing required Store assets in staging: {missing_assets}")

    forbidden_found = [p.name for p in stage_dir.rglob("*") if p.is_file() and p.name in FORBIDDEN_PACKAGE_FILES]
    if forbidden_found:
        raise ValueError(f"Forbidden secret/config files found in staging: {forbidden_found}")

    invalid_opc_names = [
        str(p.relative_to(stage_dir)) for p in stage_dir.rglob("*") if p.is_file() and ("[" in p.name or "]" in p.name)
    ]
    if invalid_opc_names:
        raise ValueError(f"Invalid OPC/MSIX filenames found in staging: {invalid_opc_names}")


def validate_msix_archive(msix_path: Path, *, require_pri: bool = True) -> None:
    """生成された .msix アーカイブの内部構造・必須リソース・機密ファイル非混入を検証します。"""
    if not msix_path.is_file():
        raise ValueError(f"MSIX archive not found: {msix_path}")

    with zipfile.ZipFile(msix_path, "r") as zf:
        entries = {name.replace("\\", "/").lstrip("./") for name in zf.namelist()}

        required_entries = {
            "AppxManifest.xml",
            "syukatsu-support.exe",
            "_internal/data/system_prompts.json",
            "_internal/flet_client/flet.exe",
            *(f"assets/{asset_name}" for asset_name in REQUIRED_STORE_ASSETS),
        }
        if require_pri:
            required_entries.add("resources.pri")

        missing = sorted(required_entries - entries)
        if missing:
            raise ValueError(f"Missing required entries in MSIX archive: {missing}")

        forbidden = sorted(name for name in entries if Path(name).name in FORBIDDEN_PACKAGE_FILES)
        if forbidden:
            raise ValueError(f"Forbidden secret/config entries found in MSIX archive: {forbidden}")

        manifest_bytes = zf.read("AppxManifest.xml")
        ET.fromstring(manifest_bytes)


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
    missing_assets = [a for a in REQUIRED_STORE_ASSETS if not (assets_src / a).exists()]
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

    removed = sanitize_staging_dir(stage_dir)
    if removed:
        print(f"[INFO] Pruned MSIX-incompatible staging paths: {[str(p.relative_to(stage_dir)) for p in removed]}")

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
    for asset_name in REQUIRED_STORE_ASSETS:
        shutil.copy2(assets_src / asset_name, assets_stage / asset_name)

    validate_staging_layout(stage_dir)
    print("[INFO] Staging layout & security audit passed.")

    if args.stage_only:
        print("\n[SUCCESS] MSIX staging directory prepared (--stage-only).")
        print(f"[INFO] Layout Staging Directory: {stage_dir}")
        return

    # 4. PRI (Package Resource Index) 生成 & MSIX パッケージ生成
    print("[4/5] Packaging into MSIX container via MakeAppx.exe...")
    makepri_exe = find_makepri()
    if makepri_exe:
        print(f"[INFO] Found Windows SDK MakePri: {makepri_exe}")
        with tempfile.TemporaryDirectory() as tmp_dir:
            priconfig = Path(tmp_dir) / "priconfig.xml"
            pri_cfg_res = subprocess.run(
                [str(makepri_exe), "createconfig", "/cf", str(priconfig), "/dq", "ja-JP", "/o"]
            )
            if pri_cfg_res.returncode != 0:
                print(f"[ERROR] MakePri createconfig failed with code {pri_cfg_res.returncode}")
                sys.exit(pri_cfg_res.returncode)
            pri_new_res = subprocess.run(
                [
                    str(makepri_exe),
                    "new",
                    "/pr",
                    str(stage_dir),
                    "/cf",
                    str(priconfig),
                    "/mn",
                    str(stage_dir / "AppxManifest.xml"),
                    "/of",
                    str(stage_dir / "resources.pri"),
                    "/o",
                ]
            )
            if pri_new_res.returncode != 0:
                print(f"[ERROR] MakePri new failed with code {pri_new_res.returncode}")
                sys.exit(pri_new_res.returncode)
        print("[INFO] Generated resources.pri for multi-DPI Store assets.")
    else:
        print("[WARNING] MakePri.exe not found; skipping resources.pri generation.")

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

    validate_msix_archive(target_msix, require_pri=bool(makepri_exe))
    print("[INFO] MSIX archive structure & security audit passed.")

    size_mb = target_msix.stat().st_size / (1024 * 1024)
    print(f"[SUCCESS] MSIX Package created: {target_msix}")
    print(f"[INFO] Package Size: {size_mb:.2f} MB")
    print(f"[INFO] Layout Staging Directory: {stage_dir}")


if __name__ == "__main__":
    main()
