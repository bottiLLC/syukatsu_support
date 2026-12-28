# -*- mode: python ; coding: utf-8 -*-

import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_all

block_cipher = None

# データファイルおよびバイナリ・インポートの収集（git管理下のルート system_prompts.json を最優先）
_prompts_src = Path('system_prompts.json')
if not _prompts_src.is_file():
    _prompts_src = Path('data/system_prompts.json')
datas = [(str(_prompts_src), 'data')]
icon_path = Path('assets/app.ico')
if icon_path.exists():
    datas.append(('assets/app.ico', 'assets'))

binaries = []
hiddenimports = [
    'openai',
    'pydantic',
    'pydantic_settings',
    'structlog',
    'tenacity',
    'cryptography',
    'flet',
    'flet_desktop',
    'docx',
]

# Flet, Flet-Desktop, python-docx の全リソース（テンプレート含む）を収集
for pkg in ('flet', 'flet_desktop', 'docx'):
    pkg_datas, pkg_binaries, pkg_hiddenimports = collect_all(pkg)
    if pkg == 'docx':
        pkg_datas = [
            item
            for item in pkg_datas
            if 'default-docx-template' not in str(item[0])
            and 'default-docx-template' not in str(item[1])
        ]
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hiddenimports

# Flet 1.1.4+ Windows Desktop クライアントバイナリをオフライン同梱（COLLECT 側で Tree として直接配置し重複 DLL コピーを防止）
_flet_client_env = os.environ.get('FLET_BUNDLE_CLIENT_DIR', '').strip()
if _flet_client_env:
    _flet_client_dir = Path(_flet_client_env)
else:
    import flet_desktop

    _flet_client_dir = flet_desktop.ensure_client_cached() / 'flet'
flet_client_tree = (
    Tree(str(_flet_client_dir), prefix='flet_client')
    if (_flet_client_dir / 'flet.exe').is_file()
    else []
)

version_file = Path('build/version_info.txt')
manifest_file = Path('build/syukatsu-support.exe.manifest')

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tkinter',
        '_tkinter',
        'pytest',
        'mypy',
        'ruff',
        'hypothesis',
        'vulture',
        'respx',
        'coverage',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='syukatsu-support',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon_path) if icon_path.exists() else None,
    version=str(version_file) if version_file.exists() else None,
    manifest=str(manifest_file) if manifest_file.exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    flet_client_tree,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='syukatsu-support',
)
