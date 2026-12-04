# -*- coding: utf-8 -*-
"""统一解析路由：parse(text, options) → ParseResult。

四类路由（设计 §2.2）：
- 抖音（v.douyin.com / douyin.com/video/...）→ engine/douyin.py
- 视频号（weixin.qq.com/sph/...）→ engine/wechat_channels.py
- 小程序口令（#小程序://...）→ need_capture 抓包兜底
- 媒体直链 → engine/direct.py
- 其它 → UNKNOWN 结构化提示

任何异常都转为 ok=False 的 ParseResult，绝不向调用方抛裸异常。
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from .contracts import ParseOptions, ParseResult, UrlKind
from .direct import is_direct_media
from .mini_token import handle as _handle_mini_token
from .mini_token import is_mini_token

DOUYIN_HOSTS = ("v.douyin.com", "www.douyin.com", "douyin.com")

# http(s) URL：URL 合法字符 = 非空白 + 排除常见中文/全角标点粘连
_URL_RE = re.compile(r"https?://[^\s\"'（）【】《》<>，。；！？、：]+")


def classify(text: str) -> UrlKind:
    """识别链接类型。输入可为分享文本（自动提取首个 URL）。"""
    url = _normalize(text)
    if not url:
        if is_mini_token(text):
            return UrlKind.MINI_PROGRAM_TOKEN
        return UrlKind.UNKNOWN
    if is_mini_token(url):
        return UrlKind.MINI_PROGRAM_TOKEN
    try:
        host = (urlparse(url).netloc or "").lower()
    except ValueError:
        return UrlKind.UNKNOWN
    if any(host == h or host.endswith("." + h) for h in DOUYIN_HOSTS):
        return UrlKind.DOUYIN
    if host == "weixin.qq.com" and (urlparse(url).path or "").startswith("/sph/"):
        return UrlKind.WECHAT_CHANNELS
    if is_direct_media(url):
        return UrlKind.DIRECT_MEDIA
    return UrlKind.UNKNOWN


def parse(text: str, options: ParseOptions = None) -> ParseResult:
    """统一解析入口。"""
    options = options or ParseOptions()
    kind = classify(text)

    if kind == UrlKind.MINI_PROGRAM_TOKEN:
        return _handle_mini_token(text, options)

    url = _normalize(text)
    if not url:
        return ParseResult(
            ok=False,
            kind=UrlKind.UNKNOWN,
            message="未识别到有效链接：请粘贴抖音/视频号分享链接或媒体直链",
            source_url=(text or "").strip()[:200],
        )

    if kind == UrlKind.DOUYIN:
        from . import douyin

        return douyin.parse(url, options)
    if kind == UrlKind.WECHAT_CHANNELS:
        from . import wechat_channels

        return wechat_channels.parse(url, options)
    if kind == UrlKind.DIRECT_MEDIA:
        from . import direct

        return direct.parse(url, options)

    return ParseResult(
        ok=False,
        kind=UrlKind.UNKNOWN,
        message="暂不支持的链接类型：目前支持抖音、视频号分享链接与媒体直链",
        source_url=url[:200],
    )


def _normalize(text: str) -> str:
    """从分享文本中提取首个 http(s) URL；小程序口令原样保留。"""
    if not text:
        return ""
    text = text.strip()
    if text.startswith("#小程序://"):
        return text
    # URL 合法字符集不含空白与全角标点/中文，用正则截断分享文字的粘连
    m = _URL_RE.search(text)
    return m.group(0) if m else ""
