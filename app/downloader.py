"""下载线程与下载核心逻辑。

使用 requests 流式下载，写临时文件（.part）完成后原子重命名；
支持进度回调、暂停/继续、取消；文件名格式 YYYYMMDD_HHMMSS_domain_shorthash.ext。
对明文 m3u8 先解析分片，顺序下载后合并；遇到加密分片给出明确提示。

下载核心逻辑均为普通函数，可脱离 GUI 事件循环进行单元测试。
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse

import requests
from PySide6.QtCore import QThread, Signal, Slot

from . import m3u8 as m3u8_module
from .rules import guess_ext

DEFAULT_REFERER = "https://servicewechat.com/"
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 "
    "MiniProgramEnv/Windows WindowsWechat/WMPF"
)
CHUNK_SIZE = 64 * 1024
TIMEOUT = (15, 60)

ProgressCallback = Optional[Callable[[int, int], None]]


class DownloadCancelled(RuntimeError):
    """用户取消下载时抛出。"""

    def __init__(self, message: str = "下载已取消。") -> None:
        super().__init__(message)


def build_headers(
    referer: str = DEFAULT_REFERER,
    ua: str = DEFAULT_UA,
    use_range: bool = True,
) -> dict[str, str]:
    """构造下载请求头。

    Args:
        referer: Referer 头，默认微信服务域名。
        ua: User-Agent 头，默认小程序 Windows 环境 UA。
        use_range: 是否添加 ``Range: bytes=0-``。

    Returns:
        请求头字典。
    """
    headers = {
        "Referer": referer or DEFAULT_REFERER,
        "User-Agent": ua or DEFAULT_UA,
        "Accept": "*/*",
    }
    if use_range:
        headers["Range"] = "bytes=0-"
    return headers


def make_filename(url: str, ext: str = ".mp4") -> str:
    """生成下载文件名：YYYYMMDD_HHMMSS_domain_shorthash.ext。"""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    hostname = urlparse(url or "").hostname or "unknown"
    domain = re.sub(r"[^a-zA-Z0-9]", "_", hostname).strip("_")[:32] or "unknown"
    shorthash = hashlib.md5((url or "").encode("utf-8", "replace")).hexdigest()[:8]
    normalized_ext = ext if ext.startswith(".") else "." + ext
    return f"{timestamp}_{domain}_{shorthash}{normalized_ext}"


def _wait_if_paused(pause_event: Optional[threading.Event]) -> None:
    """若处于暂停状态则阻塞等待，直到收到继续信号。"""
    if pause_event is not None and not pause_event.is_set():
        pause_event.wait()


def _check_cancelled(cancel_event: Optional[threading.Event]) -> None:
    """检查取消信号，已取消则抛出异常。"""
    if cancel_event is not None and cancel_event.is_set():
        raise DownloadCancelled()


def _iter_and_write(
    response: requests.Response,
    writer: Any,
    progress_cb: ProgressCallback,
    total: int,
    pause_event: Optional[threading.Event],
    cancel_event: Optional[threading.Event],
) -> int:
    """把响应流写入文件并回调进度，返回已写入字节数。"""
    written = 0
    for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
        _check_cancelled(cancel_event)
        _wait_if_paused(pause_event)
        if not chunk:
            continue
        writer.write(chunk)
        written += len(chunk)
        if progress_cb is not None:
            progress_cb(written, total)
    return written


def _download_m3u8(
    url: str,
    final_path: Path,
    temp_path: Path,
    headers: dict[str, str],
    progress_cb: ProgressCallback,
    pause_event: Optional[threading.Event],
    cancel_event: Optional[threading.Event],
) -> str:
    """下载明文 HLS 分片并合并到目标文件。"""
    response = requests.get(url, headers=headers, timeout=TIMEOUT)
    response.raise_for_status()
    playlist = response.text
    if m3u8_module.is_encrypted(playlist):
        raise m3u8_module.EncryptedHlsError()

    segments = m3u8_module.parse_segments(playlist, base_url=url)
    if not segments:
        raise ValueError("m3u8 播放列表中未解析到任何分片。")

    segment_dir = temp_path.parent / f"{temp_path.name}_segments"
    segment_dir.mkdir(parents=True, exist_ok=True)
    segment_files: list[str] = []
    try:
        for index, segment_url in enumerate(segments, start=1):
            _check_cancelled(cancel_event)
            _wait_if_paused(pause_event)
            seg_response = requests.get(segment_url, headers=headers, stream=True, timeout=TIMEOUT)
            seg_response.raise_for_status()
            seg_path = segment_dir / f"{index:05d}.ts"
            with seg_path.open("wb") as writer:
                _iter_and_write(
                    seg_response, writer, None, len(segments), pause_event, cancel_event
                )
            segment_files.append(str(seg_path))
            if progress_cb is not None:
                progress_cb(index, len(segments))
        m3u8_module.merge_segments(segment_files, str(temp_path))
        os.replace(temp_path, final_path)
    finally:
        shutil.rmtree(segment_dir, ignore_errors=True)
    return str(final_path)


def download_file(
    url: str,
    dest_dir: str,
    headers: dict[str, str] | None = None,
    progress_cb: ProgressCallback = None,
    pause_event: Optional[threading.Event] = None,
    cancel_event: Optional[threading.Event] = None,
) -> str:
    """下载媒体地址到本地，返回最终文件路径。

    Args:
        url: 媒体直链或 m3u8 地址。
        dest_dir: 目标目录，不存在时自动创建。
        headers: 请求头；为 None 时使用默认微信请求头。
        progress_cb: 进度回调，参数为（已完成量，总量）。
        pause_event: 暂停控制事件，set 表示运行，clear 表示暂停。
        cancel_event: 取消控制事件，set 表示取消。

    Returns:
        最终文件的绝对路径字符串。

    Raises:
        ValueError: URL 为空时抛出。
        EncryptedHlsError: 遇到加密 HLS 时抛出。
        DownloadCancelled: 用户取消时抛出。
        requests.RequestException: 网络请求失败时抛出。
    """
    if not url or not url.strip():
        raise ValueError("下载地址为空。")

    request_headers = dict(headers) if headers is not None else build_headers()
    target_dir = Path(dest_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    playlist = m3u8_module.is_m3u8(url)
    ext = ".mp4" if playlist else guess_ext(url, request_headers.get("Content-Type", ""))
    final_path = target_dir / make_filename(url, ext)
    temp_path = target_dir / f"{final_path.name}.part"

    if playlist:
        return _download_m3u8(
            url, final_path, temp_path, request_headers, progress_cb, pause_event, cancel_event
        )

    response = requests.get(url, headers=request_headers, stream=True, timeout=TIMEOUT)
    response.raise_for_status()
    try:
        total = int(response.headers.get("Content-Length", "0") or 0)
    except (TypeError, ValueError):
        total = 0

    with temp_path.open("wb") as writer:
        _iter_and_write(response, writer, progress_cb, total, pause_event, cancel_event)
    os.replace(temp_path, final_path)
    return str(final_path)


class DownloadThread(QThread):
    """在后台线程执行下载，并通过信号回传进度与结果。"""

    progress = Signal(int, int, str)
    finished_file = Signal(str)
    failed = Signal(str)
    pause_changed = Signal(bool)

    def __init__(
        self,
        url: str,
        dest_dir: str,
        headers: dict[str, str],
        parent: Optional[Any] = None,
    ) -> None:
        super().__init__(parent)
        self.url = url
        self.dest_dir = dest_dir
        self.headers = dict(headers)
        self._pause_event = threading.Event()
        self._pause_event.set()
        self._cancel_event = threading.Event()
        self._is_paused = False

    def run(self) -> None:
        """执行下载任务，所有异常通过 failed 信号上报。"""
        try:
            def callback(done: int, total: int) -> None:
                self.progress.emit(done, total, self.url)

            path = download_file(
                self.url,
                self.dest_dir,
                self.headers,
                progress_cb=callback,
                pause_event=self._pause_event,
                cancel_event=self._cancel_event,
            )
            self.finished_file.emit(path)
        except Exception as exc:  # noqa: BLE001 - 统一通过信号上报，不静默吞掉
            self.failed.emit(f"{type(exc).__name__}: {exc}")

    @Slot()
    def toggle_pause(self) -> None:
        """切换暂停/继续状态。"""
        if self._pause_event.is_set():
            self._pause_event.clear()
            self._is_paused = True
        else:
            self._pause_event.set()
            self._is_paused = False
        self.pause_changed.emit(self._is_paused)

    @Slot()
    def cancel(self) -> None:
        """取消下载；若处于暂停则先解除阻塞。"""
        self._cancel_event.set()
        self._pause_event.set()
