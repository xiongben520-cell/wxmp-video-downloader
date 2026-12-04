# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 构建配置（主进程）：GUI + 统一解析引擎，onedir 模式。

要点：
- 主进程含 PySide6 + yt-dlp + wx-downloader + engine/（h11>=0.16 依赖集）
- 不再收集 mitmproxy（h11<=0.14 冲突）；抓包兜底由独立 wxmp-sniffer.exe 提供
- yt-dlp 动态导入 extractor，交给 pyinstaller-hooks-contrib 的 yt_dlp hook 处理
- onedir 模式：启动快、原生扩展稳定
"""

from PyInstaller.utils.hooks import collect_submodules

hiddenimports = []
binaries = []
datas = []

# 统一解析引擎与视频号 CLI 库
hiddenimports += ["engine", "engine.contracts", "engine.router", "engine.douyin",
                  "engine.wechat_channels", "engine.direct", "engine.mini_token"]
hiddenimports += collect_submodules("wx_channels_cli")

# yt-dlp 提取器（动态加载，显式收全）
hiddenimports += collect_submodules("yt_dlp.extractor")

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
        "mitmproxy",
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
