# -*- coding: utf-8 -*-
"""统一解析引擎（双端复用）：粘贴链接 → 直接解析出视频。

用法：
    from engine import router
    result = router.parse("https://v.douyin.com/xxxx/")
"""
from .contracts import MediaCandidate, ParseOptions, ParseResult, UrlKind
from .router import classify, parse

__all__ = [
    "MediaCandidate",
    "ParseOptions",
    "ParseResult",
    "UrlKind",
    "classify",
    "parse",
]
