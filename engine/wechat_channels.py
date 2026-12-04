# -*- coding: utf-8 -*-
"""视频号（微信_CHANNELS）分享链接解析器。

方案（已实证）：复用 wx-downloader 0.1.2 的元宝登录态接口：
    wx_channels_cli.auth.load_auth()          # 读 WX_CHANNELS_HOME/auth.json（0600）
    wx_channels_cli.client.YuanbaoClient      # resolve() 返回 media_url（不落盘）
    wx_channels_cli.config.load_config()

- WX_CHANNELS_HOME 环境变量可自定义凭据目录（云端注入用）
- resolve() 返回 media_url（预览通道直链，实测 ffprobe 确认为标准 MP4，无需解密）
- 登录态缺失/过期 → need_login=True（本地引导扫码、云端提示管理员刷新）
- 凭据只存在于 0600 文件与进程内存；不写日志、不进 raw、不入 git
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from .contracts import MediaCandidate, ParseOptions, ParseResult, UrlKind

SPH_HOSTS = ("weixin.qq.com",)


def is_sph_url(url: str) -> bool:
    """是否为视频号分享链接（weixin.qq.com/sph/...）。"""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    host = (parsed.netloc or "").lower()
    path = parsed.path or ""
    return host in SPH_HOSTS and path.startswith("/sph/")


from urllib.parse import urlparse  # noqa: E402


def auth_dir(options: ParseOptions = None) -> str:
    """解析元宝凭据目录：显式配置 > WX_CHANNELS_HOME > 默认。返回目录路径字符串。"""
    options = options or ParseOptions()
    if options.wx_auth_path:
        return options.wx_auth_path
    return os.environ.get("WX_CHANNELS_HOME", "") or str(
        Path.home() / ".config" / "wx-channels"
    )


def auth_exists(options: ParseOptions = None) -> bool:
    """auth.json 是否存在（只判断存在性，不读内容）。"""
    return (Path(auth_dir(options)) / "auth.json").is_file()


def login(browser: str = "auto", timeout: int = 300) -> bool:
    """触发扫码登录（阻塞，UI 层须放到子线程调用）。成功返回 True。"""
    from wx_channels_cli import auth as wx_auth

    wx_auth.login(browser_name=browser, timeout=timeout)
    return auth_exists()


def _resolve_via_cli_module(url: str, options: ParseOptions) -> dict:
    """调用 wx-downloader 的元宝解析接口，返回 resolve() 结果 dict。

    只解析不下载：media_url 交给调用方的下载层（桌面 DownloadThread /
    云端 /api/download 流式代理），双端行为一致且服务端不暂存文件。
    """
    from wx_channels_cli.auth import load_auth
    from wx_channels_cli.client import USER_AGENT, YuanbaoClient
    from wx_channels_cli.config import load_config

    config = load_config()
    quality = options.prefer_quality or config.get("quality", "h264")
    auth = load_auth()  # 缺失/坏格式时抛 AppError
    with YuanbaoClient(auth, options.timeout or 60) as client:
        video = client.resolve(url, quality)
        video["_ua"] = USER_AGENT
        return video


def parse(url: str, options: ParseOptions = None) -> ParseResult:
    """解析视频号分享链接 → 返回 media_url 候选。"""
    options = options or ParseOptions()
    result = ParseResult(ok=False, kind=UrlKind.WECHAT_CHANNELS, message="", source_url=url)

    if not auth_exists(options):
        result.need_login = True
        result.message = "视频号需要元宝登录态：本地请点[视频号登录]扫码；云端请联系管理员刷新 Cookie"
        return result

    try:
        video = _resolve_via_cli_module(url, options)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc) or exc.__class__.__name__
        if "登录" in msg or "code=" in msg or "auth" in msg.lower():
            result.need_login = True
            result.message = "视频号登录态已过期或无效，请重新扫码/刷新 Cookie"
        else:
            result.message = f"视频号解析失败：{msg[:200]}"
        result.raw["error_type"] = exc.__class__.__name__
        return result

    media_url = video.get("media_url") or ""
    if not media_url:
        result.message = "视频号解析未返回媒体地址"
        return result

    title = str(video.get("description") or "")
    author = str(video.get("author") or "")
    base = re.sub(r'[\\/:*?"<>|\s]+', "_", (author + "_" + title) if author else title)
    result.ok = True
    result.message = "解析成功，视频将直接下载到你的设备"
    result.media_urls = [
        MediaCandidate(
            url=media_url,
            quality=options.prefer_quality or "h264",
            ext=".mp4",
            headers={"User-Agent": video.get("_ua") or ""},
            expires_in_hint=2 * 3600,
        )
    ]
    if base:
        result.title = base
    return result
