"""云端 Web 服务（Flask）：本地浏览器访问 HTML → 粘贴链接 → 解析 → 下载。

路由：
- GET  /                  单页 UI
- GET  /api/health        健康检查（部署验证用）
- POST /api/parse         解析链接，返回媒体地址列表
- POST /api/download      流式代理下载（带微信请求头）

安全：
- 凭据只从环境变量读（config.py），绝不落盘到仓库
- 下载做白名单域名校验 + 大小上限，避免被当开放代理滥用
"""

from __future__ import annotations

import io
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from flask import Flask, Response, jsonify, render_template, request, stream_with_context

from . import resolver
from .config import ENGINE_VERSION, CloudConfig

# 统一解析引擎（抖音/视频号/直链/小程序口令路由）。
# 云端不装 mitmproxy，与引擎依赖（yt-dlp/wx-downloader）无 h11 冲突。
try:
    from engine import router as _engine_router
    from engine.contracts import ParseOptions as _EngineParseOptions
    from engine import wechat_channels as _engine_sph

    ENGINE_AVAILABLE = True
except Exception:  # noqa: BLE001 —— 引擎缺失时服务仍可起，/api/parse 给明确提示
    ENGINE_AVAILABLE = False

# 允许代理下载的 CDN 域名后缀（防开放代理滥用；可在环境变量扩展）
BASE_ALLOWED_DOMAINS = {
    "myqcloud.com", "qpic.cn", "qq.com", "douyin.com", "douyinvod.com",
    "ixigua.com", "kuaishou.com", "kuaishoucdn.com", "weixin.qq.com",
    "tencent.com", "byteimg.com", "58cdn.com.cn", "aliyuncs.com",
}

MAX_DOWNLOAD_BYTES = int(os.environ.get("MAX_DOWNLOAD_BYTES", str(2 * 1024 * 1024 * 1024)))  # 2GB


def _allowed_domains() -> set[str]:
    """动态读取环境变量，避免模块导入时固化（便于测试/运行时调整）。"""
    extra = {d.strip().lower() for d in os.environ.get("ALLOWED_DOMAINS", "").split(",") if d.strip()}
    return BASE_ALLOWED_DOMAINS | extra


def _domain_allowed(url: str) -> bool:
    try:
        host = urllib.parse.urlparse(url).hostname or ""
    except ValueError:
        return False
    host = host.lower()
    return any(host == d or host.endswith("." + d) for d in _allowed_domains())


def create_app(cfg: CloudConfig | None = None) -> Flask:
    cfg = cfg or CloudConfig.from_env()
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config["MAX_CONTENT_LENGTH"] = cfg.max_content_length
    app.secret_key = cfg.secret_key

    @app.get("/")
    def index():
        return render_template("index.html", login_ready=cfg.login_ready)

    @app.get("/api/health")
    def health():
        video_ready = False
        if ENGINE_AVAILABLE:
            try:
                video_ready = _engine_sph.auth_exists(
                    _EngineParseOptions(wx_auth_path=cfg.wx_auth_path)
                )
            except Exception:  # noqa: BLE001
                video_ready = False
        return jsonify({
            "ok": True,
            "service": "wxmp-video-downloader-cloud",
            "login_ready": cfg.login_ready,
            "video_ready": video_ready,
            "engine_version": ENGINE_VERSION if ENGINE_AVAILABLE else "unavailable",
            "time": datetime.now().isoformat(timespec="seconds"),
        })

    @app.post("/api/parse")
    def api_parse():
        payload = request.get_json(silent=True) or {}
        source = str(payload.get("url", "")).strip()
        if not source:
            return jsonify({"ok": False, "message": "请输入链接或小程序口令"}), 400

        # analysis 实验通道：默认关闭，仅在显式开关 + 显式 engine 参数时走旧接口
        if str(payload.get("engine", "")).lower() == "analysis":
            if not cfg.analysis_enabled:
                return jsonify({
                    "ok": False,
                    "message": "analysis 实验通道未启用（ANALYSIS_ENABLED=false）",
                    "need_login": False,
                }), 400
            result = resolver.parse(
                source,
                user_id=cfg.wx_user_id,
                code=cfg.wx_code,
                timeout=int(payload.get("timeout", 20)),
            )
            return jsonify({
                "ok": result.ok,
                "message": result.message,
                "need_login": result.need_login,
                "source_url": result.source_url,
                "media_urls": result.media_urls,
                "api_status": result.api_status,
                "kind": "analysis",
            })

        if not ENGINE_AVAILABLE:
            return jsonify({
                "ok": False,
                "message": "解析引擎未安装（缺少 yt-dlp/wx-downloader），请检查部署",
                "need_login": False,
            }), 503

        options = _EngineParseOptions(
            timeout=int(payload.get("timeout", 20)),
            douyin_cookie=cfg.douyin_cookie,   # 服务端注入，绝不写日志
            wx_auth_path=cfg.wx_auth_path,
            prefer_quality=str(payload.get("quality", "") or ""),
        )
        result = _engine_router.parse(source, options)
        return jsonify(result.to_dict())

    @app.post("/api/download")
    def api_download():
        """流式代理下载真实媒体地址到浏览器本地。

        payload.headers 仅接受 Referer/User-Agent/Range 三个键（白名单），
        其余一律忽略——防止任意请求头（尤其 Cookie）经公网 API 传递。
        """
        payload = request.get_json(silent=True) or {}
        url = str(payload.get("url", "")).strip()
        filename = str(payload.get("filename", "")).strip()
        if not url or not url.startswith(("http://", "https://")):
            return jsonify({"ok": False, "message": "无效的下载地址"}), 400
        if not _domain_allowed(url):
            return jsonify({"ok": False, "message": "该域名不在允许下载的白名单内"}), 403

        extra = payload.get("headers") or {}
        if not isinstance(extra, dict):
            extra = {}
        req_headers = {
            "Referer": cfg.referer,
            "User-Agent": cfg.user_agent,
            "Accept": "*/*",
        }
        for key in ("Referer", "User-Agent", "Range"):
            val = extra.get(key)
            if isinstance(val, str) and val.strip():
                req_headers[key] = val.strip()

        req = urllib.request.Request(url, headers=req_headers)

        try:
            upstream = urllib.request.urlopen(req, timeout=30)
        except Exception as exc:  # noqa: BLE001
            return jsonify({"ok": False, "message": f"下载失败：{exc!r}"}), 502

        status = upstream.status
        ctype = upstream.headers.get("Content-Type", "application/octet-stream")
        declared_len = upstream.headers.get("Content-Length")
        total = int(declared_len) if declared_len and declared_len.isdigit() else 0
        if total > MAX_DOWNLOAD_BYTES:
            upstream.close()
            return jsonify({"ok": False, "message": "文件超过大小上限"}), 413

        if not filename:
            title = str(payload.get("title", "")).strip()
            title = "".join(c for c in title if c.isalnum() or c in "._-() ")[:60].strip()
            parsed = urllib.parse.urlparse(url)
            ext = Path(parsed.path).suffix or ".mp4"
            if title:
                filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{title}{ext}"
            else:
                base = Path(parsed.path).name or "video"
                filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{base}{ext}"
        safe_name = "".join(c for c in filename if c.isalnum() or c in "._-()").strip() or "video.mp4"

        def generate():
            sent = 0
            try:
                while True:
                    chunk = upstream.read(64 * 1024)
                    if not chunk:
                        break
                    sent += len(chunk)
                    if sent > MAX_DOWNLOAD_BYTES:
                        break
                    yield chunk
            finally:
                upstream.close()

        headers = {
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "Content-Type": ctype,
            "X-Content-Type-Options": "nosniff",
        }
        if total and total <= MAX_DOWNLOAD_BYTES:
            headers["Content-Length"] = str(total)
        return Response(stream_with_context(generate()), status=status, headers=headers)

    return app


if __name__ == "__main__":
    cfg = CloudConfig.from_env()
    create_app(cfg).run(host=cfg.host, port=cfg.port, threaded=True)
