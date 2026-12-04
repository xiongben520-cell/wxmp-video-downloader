# -*- coding: utf-8 -*-
"""统一解析引擎数据契约。

所有解析器共享的数据结构与枚举定义；双端（桌面 GUI / 云端 Web）复用。
设计依据：ARCH_DESIGN_direct_parse.md §2.1。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class UrlKind(Enum):
    """链接类型。"""

    DOUYIN = "douyin"                          # v.douyin.com / douyin.com/video/...
    WECHAT_CHANNELS = "wechat_channels"        # https://weixin.qq.com/sph/...
    MINI_PROGRAM_TOKEN = "mini_program_token"  # #小程序://...
    DIRECT_MEDIA = "direct_media"              # 已是 .mp4/.m3u8 等媒体直链
    UNKNOWN = "unknown"


@dataclass
class MediaCandidate:
    """一个可下载的媒体候选。"""

    url: str
    quality: str = ""      # 例如 "1080p"，来自 yt-dlp format
    ext: str = ".mp4"
    headers: dict = field(default_factory=dict)  # 该直链专属 Referer/UA/Cookie
    expires_in_hint: Optional[int] = None  # 秒；抖音 CDN 典型 2-4 小时


@dataclass
class ParseOptions:
    """解析选项。"""

    timeout: int = 20
    douyin_cookie: str = ""   # 仅失败降级时由用户提供，不落盘
    cookie_browser: str = ""  # 抖音游客 Cookie 来源浏览器："chrome"/"edge"/"firefox"；空则不读
    wx_auth_path: str = ""    # 元宝 auth.json 目录；空则用 WX_CHANNELS_HOME/默认路径
    prefer_quality: str = ""  # 可选："h264" / "h265"


@dataclass
class ParseResult:
    """统一解析结果。任何异常都转成本结构，绝不向调用方抛裸异常。"""

    ok: bool
    kind: UrlKind
    message: str
    source_url: str = ""
    media_urls: list = field(default_factory=list)   # list[MediaCandidate]
    local_files: list = field(default_factory=list)  # list[str]：wx-downloader 已落地文件
    need_login: bool = False   # 需扫码/注入 Cookie
    need_capture: bool = False # 需转抓包兜底（小程序口令）
    expires_at: Optional[str] = None
    title: str = ""            # 文件名提示（已脱敏的安全字符），可为空
    raw: dict = field(default_factory=dict)  # 调试信息，禁止写入凭据；不出网

    def to_dict(self) -> dict:
        """转为可 JSON 序列化的 dict（云端 /api/parse 用）。raw 不出网。"""
        return {
            "ok": self.ok,
            "kind": self.kind.value,
            "message": self.message,
            "source_url": self.source_url,
            "media_urls": [
                {
                    "url": c.url,
                    "quality": c.quality,
                    "ext": c.ext,
                    "headers": dict(c.headers),
                    "expires_in_hint": c.expires_in_hint,
                }
                for c in self.media_urls
            ],
            "local_files": list(self.local_files),
            "need_login": self.need_login,
            "need_capture": self.need_capture,
            "expires_at": self.expires_at,
            "title": self.title,
        }
