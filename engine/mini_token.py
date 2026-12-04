# -*- coding: utf-8 -*-
"""小程序口令处理器：#小程序:// 口令不含直链，直接返回 need_capture 走抓包兜底。

（技术边界已实证：口令是微信内部协议，无公开服务端解析接口。）
"""
from __future__ import annotations

from .contracts import ParseOptions, ParseResult, UrlKind

TOKEN_PREFIX = "#小程序://"


def is_mini_token(text: str) -> bool:
    return (text or "").strip().startswith(TOKEN_PREFIX)


def handle(text: str, options: ParseOptions = None) -> ParseResult:
    options = options or ParseOptions()
    result = ParseResult(
        ok=False,
        kind=UrlKind.MINI_PROGRAM_TOKEN,
        message=(
            "小程序口令不含视频直链，无法直接解析：请切换到[抓包兜底]模式，"
            "在微信中打开并播放一次视频，程序将自动捕获真实地址并下载"
        ),
        source_url=text.strip(),
    )
    result.need_capture = True
    return result
