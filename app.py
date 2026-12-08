"""就職活動サポートアプリ (SYUKATSU Support) エントリーポイント。

ルート直下のランチャーとして機能し、プロジェクトルートを sys.path に決定論的に追加した上で、
モジュラー設計された src.app:main を呼び出します。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# 実行ディレクトリに依存しない決定論的モジュール解決
_PROJECT_ROOT = Path(__file__).resolve().parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.core.utils import get_resource_path, is_frozen

if is_frozen() and not os.environ.get("FLET_VIEW_PATH"):
    _bundled_flet = get_resource_path("flet_client")
    if (_bundled_flet / "flet.exe").is_file():
        os.environ["FLET_VIEW_PATH"] = str(_bundled_flet)

import flet as ft

from src.app import main

if __name__ == "__main__":
    ft.run(main)
