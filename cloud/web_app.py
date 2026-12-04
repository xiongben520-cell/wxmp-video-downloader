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
from .config import CloudConfig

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
        return jsonify({
            "ok": True,
            "service": "wxmp-video-downloader-cloud",
            "login_ready": cfg.login_ready,
            "time": datetime.now().isoformat(timespec="seconds"),
        })

    @app.post("/api/parse")
    def api_parse():
        payload = request.get_json(silent=True) or {}
        source = str(payload.get("url", "")).strip()
        if not source:
            return jsonify({"ok": False, "message": "请输入链接或小程序口令"}), 400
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
        })

    @app.post("/api/download")
    def api_download():
        """流式代理下载真实媒体地址到浏览器本地。"""
        payload = request.get_json(silent=True) or {}
        url = str(payload.get("url", "")).strip()
        filename = str(payload.get("filename", "")).strip()
        if not url or not url.startswith(("http://", "https://")):
            return jsonify({"ok": False, "message": "无效的下载地址"}), 400
        if not _domain_allowed(url):
            return jsonify({"ok": False, "message": "该域名不在允许下载的白名单内"}), 403

        req = urllib.request.Request(url, headers={
            "Referer": cfg.referer,
            "User-Agent": cfg.user_agent,
            "Accept": "*/*",
        })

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
            parsed = urllib.parse.urlparse(url)
            base = Path(parsed.path).name or "video"
            ext = Path(parsed.path).suffix or ".mp4"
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
