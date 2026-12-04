# -*- coding: utf-8 -*-
"""直接媒体直链解析器：输入已是 .mp4/.m3u8 等直链时直接构造候选。"""
from __future__ import annotations

from urllib.parse import urlparse

from .contracts import MediaCandidate, ParseOptions, ParseResult, UrlKind

MEDIA_EXTS = (".mp4", ".m3u8", ".flv", ".mp3", ".mov", ".webm", ".mkv", ".avi")


def is_direct_media(url: str) -> bool:
    """URL 路径是否以常见媒体扩展名结尾（忽略 query）。"""
    try:
        path = urlparse(url).path or ""
    except ValueError:
        return False
    path = path.lower()
    return any(path.endswith(ext) for ext in MEDIA_EXTS)


def parse(url: str, options: ParseOptions = None) -> ParseResult:
    options = options or ParseOptions()
    result = ParseResult(ok=False, kind=UrlKind.DIRECT_MEDIA, message="", source_url=url)
    result.ok = True
    result.message = "已是媒体直链，直接下载"
    result.media_urls = [MediaCandidate(url=url, ext=_guess_ext(url))]
    return result


def _guess_ext(url: str) -> str:
    try:
        path = (urlparse(url).path or "").lower()
    except ValueError:
        return ".mp4"
    for ext in MEDIA_EXTS:
        if path.endswith(ext):
            return ext
    return ".mp4"
