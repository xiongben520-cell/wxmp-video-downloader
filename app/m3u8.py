"""明文 HLS（m3u8）解析与合并。

仅支持未加密的明文 HLS；遇到 #EXT-X-KEY 加密分片时抛出
EncryptedHlsError，并给出明确提示“需 key/IV，暂未支持”。

本模块核心函数为纯文件/字符串处理，不依赖第三方库。
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urljoin


class EncryptedHlsError(RuntimeError):
    """遇到加密 HLS 分片时抛出的异常。"""

    def __init__(self, message: str = "检测到 #EXT-X-KEY 加密分片，需 key/IV，暂未支持。") -> None:
        super().__init__(message)


def is_m3u8(source: str) -> bool:
    """判断输入是 m3u8 文本还是 m3u8 地址。

    Args:
        source: m3u8 文本内容或媒体 URL。

    Returns:
        是 m3u8 则返回 True。
    """
    text = (source or "").strip()
    if not text:
        return False
    if "#EXTM3U" in text[:512].upper():
        return True
    clean = text.split("?", 1)[0].split("#", 1)[0].strip().lower()
    return clean.endswith(".m3u8")


def is_encrypted(m3u8_text: str) -> bool:
    """判断 m3u8 播放列表是否包含加密分片。"""
    if not m3u8_text:
        return False
    return bool(
        re.search(
            r"#EXT-X-KEY\s*:\s*METHOD\s*=\s*(?!NONE\b)",
            m3u8_text,
            re.IGNORECASE,
        )
    )


def parse_segments(m3u8_text: str, base_url: str = "") -> list[str]:
    """解析 m3u8 文本中的分片地址。

    Args:
        m3u8_text: 播放列表文本。
        base_url: 播放列表 URL，用于拼接相对地址。

    Returns:
        分片 URL 列表，按播放顺序排列。

    Raises:
        EncryptedHlsError: 播放列表含加密分片时抛出。
    """
    if is_encrypted(m3u8_text):
        raise EncryptedHlsError()

    segments: list[str] = []
    for raw_line in (m3u8_text or "").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if base_url:
            line = urljoin(base_url, line)
        segments.append(line)
    return segments


def merge_segments(segment_paths: list[str], output_path: str) -> str:
    """按给定顺序把多个本地分片合并为一个文件。

    Args:
        segment_paths: 分片文件路径列表。
        output_path: 输出文件路径。

    Returns:
        输出文件路径。

    Raises:
        FileNotFoundError: 任一分片文件不存在时抛出。
    """
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as writer:
        for segment in segment_paths:
            source = Path(segment)
            if not source.exists():
                raise FileNotFoundError(f"分片文件不存在: {source}")
            with source.open("rb") as reader:
                while True:
                    chunk = reader.read(1024 * 1024)
                    if not chunk:
                        break
                    writer.write(chunk)
    return str(out)
