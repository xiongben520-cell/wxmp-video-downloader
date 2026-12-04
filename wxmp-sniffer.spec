# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 构建配置（抓包子进程 wxmp-sniffer.exe）：mitmproxy 专用，console 模式。

- 只含 mitmproxy + app/rules.py + sniffer_cli.py（无 PySide6，h11<=0.14 依赖集）
- console=True：主进程经 stdout PIPE 读取 JSON lines 捕获事件
- 与主 exe 分开构建、放在同一 onedir 目录，主进程按需 Popen 拉起
"""

from PyInstaller.utils.hooks import collect_all, collect_submodules

hiddenimports = []
binaries = []
datas = []

# mitmproxy 子模块与 Rust 原生扩展
hiddenimports += [m for m in collect_submodules("mitmproxy") if ".test" not in m]
for _pkg in ("mitmproxy_rs", "mitmproxy_windows"):
    _d, _b, _h = collect_all(_pkg)
    datas.extend(_d)
    binaries.extend(_b)
    hiddenimports.extend(_h)

hiddenimports += ["app", "app.rules", "certifi"]

a = Analysis(
    ["sniffer_cli.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "PySide6", "yt_dlp", "wx_channels_cli"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="wxmp-sniffer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="wxmp-sniffer",
)
