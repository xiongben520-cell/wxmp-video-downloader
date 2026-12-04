# -*- coding: utf-8 -*-
"""桌面端解析桥接：QThread 包装统一解析引擎，避免阻塞 GUI。

- ParserBridge：调用 engine.router.parse，解析完成发 parsed(object) 信号
- LoginThread：调用 wx-downloader 扫码登录（阻塞子线程），完成发 login_done(bool) 信号

pyqtSignal/Signal 自动跨线程队列连接，GUI 不直接接触网络。
"""
from __future__ import annotations

from typing import Any, Optional

from PySide6.QtCore import QThread, Signal

from engine import router as engine_router
from engine.contracts import ParseOptions, ParseResult


class ParserBridge(QThread):
    """在后台线程执行链接解析。"""

    parsed = Signal(object)      # ParseResult
    parse_error = Signal(str)

    def __init__(self, text: str, options: Optional[ParseOptions] = None,
                 parent: Optional[Any] = None) -> None:
        super().__init__(parent)
        self.text = text
        self.options = options or ParseOptions()

    def run(self) -> None:  # noqa: D102
        try:
            result = engine_router.parse(self.text, self.options)
            self.parsed.emit(result)
        except Exception as exc:  # noqa: BLE001 —— 兜底：引擎异常不拖垮 GUI
            self.parse_error.emit(f"解析异常：{exc!r}")


class LoginThread(QThread):
    """在后台线程执行视频号扫码登录（弹出浏览器窗口）。"""

    login_done = Signal(bool, str)

    def __init__(self, browser: str = "auto", timeout: int = 300,
                 parent: Optional[Any] = None) -> None:
        super().__init__(parent)
        self.browser = browser
        self.timeout = timeout

    def run(self) -> None:  # noqa: D102
        try:
            from engine import wechat_channels

            ok = wechat_channels.login(browser=self.browser, timeout=self.timeout)
            msg = "视频号登录成功。" if ok else "登录未完成：未检测到凭据文件。"
            self.login_done.emit(ok, msg)
        except Exception as exc:  # noqa: BLE001
            self.login_done.emit(False, f"登录失败：{exc!r}")
