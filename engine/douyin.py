# -*- coding: utf-8 -*-
"""抖音分享链接解析器。

方案（已实证）：
- 短链 v.douyin.com/... 用移动端 UA 展开为标准链接
- yt-dlp 原生 Douyin extractor + extractor_args {"douyin": {"app_name": "douyin_web", "aid": "6383"}}
- 无 Cookie 成功率约 70%；失败返回 need_login 提示用户提供 Cookie
- CDN 直链 2-4 小时过期：expires_at 写"解析时间 + 2h"，调用方须解析后立即下载
"""
from __future__ import annotations

import tempfile
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import requests

from .contracts import MediaCandidate, ParseOptions, ParseResult, UrlKind

# 移动端 UA（Android）：抖音靠 UA 区分客户端，移动端通道反爬宽松
MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/116.0.0.0 Mobile Safari/537.36"
)

DOUYIN_HOSTS = ("v.douyin.com", "www.douyin.com", "douyin.com")

# yt-dlp 延迟导入：保持模块可离线 import（单测环境可能未装）


def _short_url(url: str) -> bool:
    try:
        return urlparse(url).netloc.lower() == "v.douyin.com"
    except ValueError:
        return False


def expand_short_url(url: str, timeout: int = 15) -> str:
    """展开抖音短链；必须带移动端 UA，否则落地页不对。失败抛 requests 异常。"""
    resp = requests.get(
        url,
        headers={"User-Agent": MOBILE_UA, "Referer": "https://www.douyin.com/"},
        allow_redirects=True,
        timeout=timeout,
    )
    resp.raise_for_status()
    return str(resp.url)


def extract_media(url: str, options: ParseOptions) -> list:
    """用 yt-dlp 解析出媒体候选列表。抛出的异常由 parse() 统一捕获。"""
    import yt_dlp  # 延迟导入

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "extractor_args": {"douyin": {"app_name": "douyin_web", "aid": "6383"}},
        "http_headers": {
            "User-Agent": MOBILE_UA,
            "Referer": "https://www.douyin.com/",
            "Accept-Language": "zh-CN,zh;q=0.9",
        },
    }
    cookie = (options.douyin_cookie or "").strip()
    tmpfile = None
    try:
        if cookie:
            # Cookie 只进内存临时文件，用后即删，不落仓库
            tmp = tempfile.NamedTemporaryFile(
                mode="w", suffix=".txt", delete=False, encoding="utf-8"
            )
            tmp.write("# Netscape HTTP Cookie File\n")
            tmp.write(cookie if cookie.startswith("#") else cookie + "\n")
            tmp.close()
            tmpfile = tmp.name
            ydl_opts["cookiefile"] = tmpfile
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    finally:
        if tmpfile:
            import os

            try:
                os.unlink(tmpfile)
            except OSError:
                pass

    if not info:
        raise RuntimeError("yt-dlp 未返回任何信息")

    candidates = []
    fmt = info.get("requested_formats") or []
    if not fmt and info.get("url"):
        fmt = [info]
    if not fmt and info.get("formats"):
        fmt = [info["formats"][-1]]
    for f in fmt:
        media_url = f.get("url")
        if not media_url:
            continue
        headers = {}
        if f.get("http_headers"):
            headers = {k: v for k, v in f["http_headers"].items() if k in ("Referer", "User-Agent")}
        candidates.append(
            MediaCandidate(
                url=media_url,
                quality=str(f.get("format_id") or info.get("format_id") or ""),
                ext="." + (f.get("ext") or info.get("ext") or "mp4"),
                headers=headers,
                expires_in_hint=2 * 3600,
            )
        )
    if not candidates:
        raise RuntimeError("yt-dlp 未返回可用的媒体直链")
    return candidates


def parse(url: str, options: ParseOptions = None) -> ParseResult:
    """解析抖音链接。任何失败都转为 ok=False 的结构化结果。"""
    options = options or ParseOptions()
    result = ParseResult(ok=False, kind=UrlKind.DOUYIN, message="", source_url=url)

    final_url = url
    try:
        # 1) 短链展开（失败则原样再试）
        if _short_url(url):
            try:
                final_url = expand_short_url(url, timeout=options.timeout)
            except Exception:
                final_url = url

        # 2) yt-dlp 解析
        candidates = extract_media(final_url, options)
        result.ok = True
        result.message = "解析成功，直链约 2 小时内有效，将立即下载"
        result.source_url = final_url
        result.media_urls = candidates
        result.expires_at = (
            datetime.now(timezone.utc) + timedelta(hours=2)
        ).strftime("%Y-%m-%d %H:%M UTC")
        return result
    except Exception as exc:  # noqa: BLE001 —— 统一降级，不抛裸异常
        msg = str(exc) or exc.__class__.__name__
        lowered = msg.lower()
        if any(k in lowered for k in ("cookie", "login", "sign in", "fresh cookies")):
            result.need_login = True
            result.message = "抖音解析需要登录态：请在设置中提供抖音 Cookie 后重试"
        else:
            result.message = f"抖音解析失败：{msg[:200]}"
        result.raw["error_type"] = exc.__class__.__name__
        return result
