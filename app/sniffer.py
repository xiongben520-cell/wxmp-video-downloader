"""抓包模块：mitmproxy addon 与 QThread 封装。

addon 在 request/response 钩子中识别微信 UA 与命中过滤规则的 URL，
发现真实媒体地址后通过回调把 CaptureEvent 送回 Qt 主线程；
Qt 线程封装负责在 QThread 中运行 mitmproxy DumpMaster 并暴露 pyqtSignal。

mitmproxy 不可用时模块仍可被导入（用于冒烟测试与单测），
但启动抓包会通过 error 信号给出明确原因。
"""

from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Iterable, Optional

from PySide6.QtCore import QThread, Signal, Slot

from .rules import (
    body_hit,
    extract_media_urls,
    is_wechat_ua,
    looks_like_media_url,
    url_hit,
)

try:
    from mitmproxy.options import Options
    from mitmproxy.tools.dump import DumpMaster

    _MITM_AVAILABLE = True
    _MITM_IMPORT_ERROR = ""
except Exception as exc:  # pragma: no cover - 依环境而定
    Options = None  # type: ignore[assignment]
    DumpMaster = None  # type: ignore[assignment]
    _MITM_AVAILABLE = False
    _MITM_IMPORT_ERROR = str(exc)


@dataclass
class CaptureEvent:
    """一次捕获事件。"""

    kind: str
    url: str
    source: str
    time: str
    media_urls: list[str] = field(default_factory=list)


class CaptureAddon:
    """mitmproxy addon：识别微信流量并提取媒体地址。"""

    def __init__(
        self,
        include: Iterable[str],
        exclude: Iterable[str],
        body_keywords: Iterable[str],
        on_capture: Callable[[CaptureEvent], None],
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.include = list(include)
        self.exclude = list(exclude)
        self.body_keywords = list(body_keywords)
        self._on_capture = on_capture
        self._on_error = on_error
        self._seen: set[str] = set()
        self._lock = threading.Lock()

    def _report_error(self, message: str) -> None:
        """把 addon 内部异常上报到界面日志。"""
        if self._on_error is not None:
            self._on_error(message)

    def _emit(
        self,
        kind: str,
        url: str,
        source: str,
        media_urls: Optional[list[str]] = None,
    ) -> None:
        """去重后发出捕获事件。"""
        key = f"{kind}:{url or source}"
        if not url and not source:
            return
        with self._lock:
            if key in self._seen:
                return
            self._seen.add(key)
        event = CaptureEvent(
            kind=kind,
            url=url,
            source=source,
            time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            media_urls=list(media_urls or []),
        )
        self._on_capture(event)

    def request(self, flow: Any) -> None:
        """请求钩子：识别微信 UA 下命中的媒体直链。"""
        try:
            headers = dict(flow.request.headers or {})
            if not is_wechat_ua(headers):
                return
            url = flow.request.pretty_url or flow.request.url
            if not url_hit(url, self.include, self.exclude):
                return
            if looks_like_media_url(url):
                self._emit("直链", url, url, [url])
        except Exception as exc:  # noqa: BLE001
            self._report_error(f"请求钩子异常: {type(exc).__name__}: {exc}")

    def response(self, flow: Any) -> None:
        """响应钩子：解析响应体中的真实媒体地址。"""
        try:
            headers = dict(flow.request.headers or {})
            if not is_wechat_ua(headers):
                return
            source = flow.request.pretty_url or flow.request.url
            if not url_hit(source, self.include, self.exclude):
                return
            response = flow.response
            if response is None:
                return
            text = response.text or ""
            if not body_hit(text, self.body_keywords):
                return
            urls = extract_media_urls(text)
            for url in urls:
                self._emit("接口", url, source, urls)
        except Exception as exc:  # noqa: BLE001
            self._report_error(f"响应钩子异常: {type(exc).__name__}: {exc}")


class SnifferThread(QThread):
    """在 QThread 中运行 mitmproxy，并通过信号回传捕获事件。"""

    captured = Signal(object)
    error = Signal(str)
    started_ok = Signal()

    def __init__(
        self,
        port: int,
        include: Iterable[str],
        exclude: Iterable[str],
        body_keywords: Iterable[str],
        parent: Optional[Any] = None,
    ) -> None:
        super().__init__(parent)
        self.port = int(port)
        self.include = list(include)
        self.exclude = list(exclude)
        self.body_keywords = list(body_keywords)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._stop_event: Optional[asyncio.Event] = None
        self._master: Any = None

    def run(self) -> None:
        """启动抓包事件循环。"""
        if not _MITM_AVAILABLE:
            self.error.emit(f"mitmproxy 不可用，无法启动抓包: {_MITM_IMPORT_ERROR}")
            return
        try:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            self._loop.run_until_complete(self._async_main())
        except Exception as exc:  # noqa: BLE001
            self.error.emit(f"抓包线程异常: {type(exc).__name__}: {exc}")
        finally:
            try:
                asyncio.set_event_loop(None)
            except Exception:
                pass
            self._loop = None
            self._stop_event = None
            self._master = None

    async def _async_main(self) -> None:
        """在 asyncio 事件循环中装配并运行 DumpMaster。"""
        addon = CaptureAddon(
            self.include,
            self.exclude,
            self.body_keywords,
            on_capture=self._on_capture,
            on_error=self._on_error,
        )
        options = Options()
        options.listen_host = "127.0.0.1"
        options.listen_port = self.port
        master = DumpMaster(options, with_termlog=False, with_dumper=False)
        master.addons.add(addon)
        self._master = master
        self._stop_event = asyncio.Event()
        stopper = asyncio.create_task(self._wait_stop())
        try:
            self.started_ok.emit()
            await master.run()
        finally:
            stopper.cancel()
            try:
                master.shutdown()
            except Exception:
                pass

    async def _wait_stop(self) -> None:
        """等待停止信号并关闭 DumpMaster。"""
        if self._stop_event is None:
            return
        await self._stop_event.wait()
        if self._master is not None:
            self._master.shutdown()

    def _on_capture(self, event: CaptureEvent) -> None:
        """子线程回调：通过信号把事件送到主线程。"""
        self.captured.emit(event)

    def _on_error(self, message: str) -> None:
        """子线程回调：通过信号把错误送到主线程。"""
        self.error.emit(message)

    @Slot()
    def stop(self) -> None:
        """从任意线程安全地请求停止抓包。"""
        loop, stop_event = self._loop, self._stop_event
        if loop is not None and stop_event is not None and not loop.is_closed():
            loop.call_soon_threadsafe(stop_event.set)
