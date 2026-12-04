"""离线端到端验证：本地 HTTP 服务 + 规则命中 + 下载落盘。

本环境无法进行真实微信抓包（需微信客户端、管理员权限、根证书），
因此用 127.0.0.1 临时服务模拟接口返回 JSON（含 fileUrl）与 mp4 直链，
验证“识别真实地址 → 按微信请求头下载 → 正确文件名落盘”的完整链路。
"""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.downloader import build_headers, download_file
from app.rules import body_hit, extract_media_urls, url_hit

# 一个最小的 mp4 文件头（ftyp + free box），用于比较下载字节是否一致。
MP4_BYTES = (
    b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2mp41"
    b"\x00\x00\x00\x08free"
)


class _Handler(BaseHTTPRequestHandler):
    """临时 HTTP 服务处理器。"""

    api_body: bytes = b"{}"

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        if self.path.startswith("/api/play"):
            body = self.api_body
            content_type = "application/json"
        else:
            body = MP4_BYTES
            content_type = "video/mp4"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format: str, *_args: object) -> None:
        """抑制测试服务的访问日志。"""


class TestOfflineE2E(unittest.TestCase):
    """离线端到端测试。"""

    def test_json_to_download(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        host, port = server.server_address
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://{host}:{port}"
            media_url = f"{base}/video/v.f841868.mp4?t=123&exper=0"
            _Handler.api_body = json.dumps(
                {
                    "code": 0,
                    "data": {
                        "title": "测试视频",
                        "fileUrl": media_url,
                        "nested": {"video_url": media_url},
                    },
                },
                ensure_ascii=False,
            ).encode("utf-8")

            response_text = _Handler.api_body.decode("utf-8")
            self.assertTrue(body_hit(response_text))
            self.assertTrue(url_hit(media_url))
            urls = extract_media_urls(response_text)
            self.assertEqual(urls, [media_url])

            headers = build_headers(
                "https://servicewechat.com/",
                "Mozilla/5.0 MiniProgramEnv/Windows WindowsWechat/WMPF",
                use_range=True,
            )
            self.assertEqual(headers["Range"], "bytes=0-")
            self.assertIn("MiniProgramEnv/Windows", headers["User-Agent"])

            with tempfile.TemporaryDirectory() as tmp:
                saved = download_file(media_url, tmp, headers)
                path = Path(saved)
                self.assertTrue(path.exists())
                self.assertEqual(path.read_bytes(), MP4_BYTES)
                pattern = r"^\d{8}_\d{6}_127_0_0_1_[0-9a-f]{8}\.mp4$"
                self.assertRegex(path.name, pattern)
                self.assertFalse(list(Path(tmp).glob("*.part")))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_progress_callback(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        host, port = server.server_address
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            media_url = f"http://{host}:{port}/video/a.mp4"
            progress: list[tuple[int, int]] = []
            with tempfile.TemporaryDirectory() as tmp:
                saved = download_file(
                    media_url, tmp, build_headers(), progress_cb=lambda d, t: progress.append((d, t))
                )
                self.assertTrue(Path(saved).exists())
                self.assertTrue(progress)
                self.assertEqual(progress[-1], (len(MP4_BYTES), len(MP4_BYTES)))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_jsonp_to_download(self) -> None:
        # JSONP 包裹的真实请求形态：剥掉 callback 后提取 fileUrl 并下载。
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        host, port = server.server_address
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://{host}:{port}"
            media_url = f"{base}/video/v.f777.mp4?t=5"
            inner = json.dumps(
                {
                    "code": 0,
                    "data": {
                        "fileUrl": media_url,
                        "segment": f"{base}/hls/a.ts?token=9",
                    },
                }
            )
            payload = f"jso987({inner});"
            _Handler.api_body = payload.encode("utf-8")

            self.assertTrue(body_hit(payload))
            urls = extract_media_urls(payload)
            self.assertEqual(urls, [media_url])

            with tempfile.TemporaryDirectory() as tmp:
                saved = download_file(media_url, tmp, build_headers())
                self.assertTrue(Path(saved).exists())
                self.assertEqual(Path(saved).read_bytes(), MP4_BYTES)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
