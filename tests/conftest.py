# Copyright (C) 2026 合同会社ぼっち (bottiLLC)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

import os
import sys
from pathlib import Path

import pytest

# プロジェクトのルートディレクトリを sys.path に追加
# これにより、tests ディレクトリから 'src' モジュールをインポートできるようになります
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))


@pytest.fixture(autouse=True)
def _isolate_persistent_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """テスト実行時に実環境の ./data/config.json や .secret.key が汚染されないよう隔離します。"""
    isolated_data = tmp_path / "isolated_data"
    monkeypatch.setattr("src.infrastructure.security.DATA_DIR", isolated_data)
    monkeypatch.setattr("src.infrastructure.security.CONFIG_FILE", isolated_data / "config.json")
    monkeypatch.setattr("src.infrastructure.security.KEY_FILE", isolated_data / ".secret.key")
