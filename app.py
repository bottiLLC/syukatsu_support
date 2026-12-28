"""SYUKATSU Support エントリーポイント。

ルート直下のランチャーとして機能し、プロジェクトルートを sys.path に決定論的に追加した上で、
モジュラー設計された src.app:main を呼び出します。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

# 実行ディレクトリに依存しない決定論的モジュール解決
_PROJECT_ROOT = Path(__file__).resolve().parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.core.utils import get_resource_path, is_frozen, is_msix_packaged

if is_frozen() and not os.environ.get("FLET_VIEW_PATH"):
    _bundled_flet = get_resource_path("flet_client")
    if (_bundled_flet / "flet.exe").is_file():
        os.environ["FLET_VIEW_PATH"] = str(_bundled_flet)

if is_frozen() and os.name == "nt" and not is_msix_packaged():
    os.environ.setdefault("FLET_APP_USER_MODEL_ID", "BottiLLC.SyukatsuSupport")
    os.environ.setdefault("FLET_APP_RELAUNCH_COMMAND", f'"{sys.executable}"')
    os.environ.setdefault("FLET_APP_RELAUNCH_DISPLAY_NAME", "SYUKATSU Support")
    os.environ.setdefault("FLET_APP_RELAUNCH_ICON", f"{sys.executable},0")


def run_smoke_test(report_path: Path | None = None) -> dict[str, Any]:
    """GUI を起動せずにフローズン/開発環境の健全性を検証します。"""
    errors: list[str] = []
    modes_count = 0
    app_data_dir_str = ""

    try:
        import flet as ft  # noqa: F401

        import src.app  # noqa: F401
        from src.core.prompts import PromptManager
        from src.core.utils import get_app_data_dir
        from src.state import AppState  # noqa: F401
        from src.ui import SyukatsuSupportApp  # noqa: F401

        pm = PromptManager()
        if pm.load_error:
            errors.append(pm.load_error)
        modes = pm.get_all_modes()
        modes_count = len(modes)
        if not pm.filepath.is_file():
            errors.append(f"Prompt file not found: {pm.filepath}")
        if modes_count < 4:
            errors.append(f"Insufficient prompt modes loaded: {modes_count}")

        ico_path = get_resource_path("assets/app.ico")
        if not ico_path.is_file():
            errors.append(f"Icon asset not found: {ico_path}")

        app_data_dir = get_app_data_dir().resolve()
        app_data_dir_str = str(app_data_dir)

        if is_frozen():
            flet_view = os.environ.get("FLET_VIEW_PATH", "").strip()
            if not flet_view or not (Path(flet_view) / "flet.exe").is_file():
                errors.append(f"Bundled flet.exe not resolved via FLET_VIEW_PATH: {flet_view!r}")

            exe_dir = Path(sys.executable).resolve().parent
            if app_data_dir == exe_dir or exe_dir in app_data_dir.parents:
                errors.append(f"App data dir must be isolated from executable dir: {app_data_dir}")
    except Exception as exc:
        errors.append(f"Unhandled smoke test exception: {exc}")

    result: dict[str, Any] = {
        "status": "ok" if not errors else "error",
        "frozen": is_frozen(),
        "modes_count": modes_count,
        "app_data_dir": app_data_dir_str,
        "errors": errors,
    }

    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    return result


def _parse_smoke_test_report(argv: list[str]) -> Path | None:
    """コマンドライン引数から --smoke-test-report の出力先パスを抽出します。"""
    if "--smoke-test-report" in argv:
        idx = argv.index("--smoke-test-report")
        if idx + 1 < len(argv):
            return Path(argv[idx + 1])
    return None


if __name__ == "__main__":
    _cli_args = sys.argv[1:]
    if "--smoke-test" in _cli_args:
        _report_path = _parse_smoke_test_report(_cli_args)
        _smoke_result = run_smoke_test(_report_path)
        sys.exit(0 if _smoke_result["status"] == "ok" else 1)
    import flet as ft

    from src.app import main

    ft.run(main)
