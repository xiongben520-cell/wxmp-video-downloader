# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 构建配置：onedir 模式，打包 mitmproxy + PySide6 应用。

要点：
- mitmproxy 动态导入多，用 collect_submodules 收全子模块（排除 test）
- mitmproxy_rs / mitmproxy_windows 是 Rust 扩展（.pyd），用 collect_all 连同二进制一起收
- onedir 而非 onefile：mitmproxy 有原生扩展与运行时证书目录，onedir 更稳、启动更快
- 排除 QtWebEngine / tkinter 等未使用的大块，减小体积
"""

from PyInstaller.utils.hooks import collect_all, collect_submodules

hiddenimports = []
binaries = []
datas = []

# mitmproxy 子模块（动态加载较多，显式收全；排除 test 测试包）
hiddenimports += [m for m in collect_submodules("mitmproxy") if ".test" not in m]

# Rust 原生扩展：连同 .pyd 二进制一起收集
for _pkg in ("mitmproxy_rs", "mitmproxy_windows"):
    _d, _b, _h = collect_all(_pkg)
    datas.extend(_d)
    binaries.extend(_b)
    hiddenimports.extend(_h)

# 常见漏项
hiddenimports += [
    "certifi",
    "charset_normalizer.md",
    "charset_normalizer.md__mypyc",
    "google.protobuf",
]

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "pytest",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="wxmp-video-downloader",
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
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="wxmp-video-downloader",
)
