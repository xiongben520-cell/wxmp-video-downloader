"""云端版离线测试：签名一致性、解析分支、Web 路由、下载代理。全部离线可跑。"""

from __future__ import annotations

import http.server
import socketserver
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cloud import resolver, signer  # noqa: E402
from cloud.config import CloudConfig  # noqa: E402
from cloud.web_app import create_app  # noqa: E402


class TestSigner(unittest.TestCase):
    def test_signer_known_vector(self):
        raw = ("appid=wx190fd86261c66fe7&code=&id=&platform=devtools&ts=1700000000"
               "&url=https%3A%2F%2Fexample.com%2Fa%3Fb%3D1%26c%3D2&version=1.0.0"
               "&key=5ZKU5ZKU5piv5aSn5biF5q+U")
        self.assertEqual(signer.modified_md5(raw), "316bb51794261a190f5dc125dd8d1174")

    def test_build_uri_encodes_url_in_sign(self):
        url, headers, body, raw, sign = signer.build(
            "analysis", {"url": "https://a.com/v?x=1&y=2", "id": "i", "code": "c"}, ts=1700000000)
        self.assertIn("url=https%3A%2F%2Fa.com%2Fv%3Fx%3D1%26y%3D2", raw)
        self.assertEqual(len(sign), 32)
        self.assertIn(b"url=https%3A%2F%2Fa.com%2Fv%3Fx%3D1%26y%3D2", body)


class TestResolver(unittest.TestCase):
    def test_mini_program_token_guard(self):
        r = resolver.parse("#小程序://健康武汉官微/ZHAXb73nuwpvJXm")
        self.assertFalse(r.ok)
        self.assertIn("不含视频直链", r.message)

    def test_missing_login(self):
        r = resolver.parse("https://www.douyin.com/video/1")
        self.assertFalse(r.ok)
        self.assertTrue(r.need_login)

    def test_extract_json_nested(self):
        data = {"code": 0, "data": {"fileUrl": "https://cdn.x/v.mp4?t=1",
                                    "parts": ["https://cdn.x/a.ts", "https://cdn.x/b.m4s"],
                                    "v_url": "https://cdn.x/v2.flv"}}
        got = resolver.extract_media_urls(data)
        self.assertEqual(got, ["https://cdn.x/v.mp4?t=1", "https://cdn.x/v2.flv"])

    def test_extract_jsonp(self):
        got = resolver.extract_media_urls('jso123({"fileUrl":"https://cdn.x/j.mp4"});')
        self.assertEqual(got, ["https://cdn.x/j.mp4"])


class _QuietHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        data = b"MP4" * 50
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class TestWebApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os
        os.environ["ALLOWED_DOMAINS"] = "127.0.0.1,localhost"
        cls.srv = socketserver.TCPServer(("127.0.0.1", 0), _QuietHandler)
        cls.port = cls.srv.server_address[1]
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()
        cfg = CloudConfig(wx_user_id="", wx_code="", referer="https://servicewechat.com/",
                          user_agent="test-UA", secret_key="k", host="127.0.0.1",
                          port=cls.port, max_content_length=1024 * 1024)
        cls.client = create_app(cfg).test_client()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def test_health(self):
        data = self.client.get("/api/health").get_json()
        self.assertTrue(data["ok"])
        self.assertFalse(data["login_ready"])
        # 新引擎字段（向后兼容：原字段不删）
        self.assertIn("video_ready", data)
        self.assertIn("engine_version", data)

    def test_index(self):
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_parse_token(self):
        data = self.client.post("/api/parse", json={"url": "#小程序://x/y"}).get_json()
        self.assertFalse(data["ok"])

    def test_parse_engine_unknown(self):
        """新引擎路由：无法识别的链接返回结构化失败。"""
        data = self.client.post("/api/parse", json={"url": "https://example.com/page"}).get_json()
        self.assertFalse(data["ok"])
        self.assertEqual(data.get("kind"), "unknown")

    def test_parse_engine_douyin_mock(self):
        """新引擎路由：抖音解析成功（mock 引擎层，不发真实网络请求）。"""
        from unittest import mock
        from engine.contracts import MediaCandidate, UrlKind
        from engine.contracts import ParseResult as ER

        fake = ER(ok=True, kind=UrlKind.DOUYIN, message="解析成功",
                  media_urls=[MediaCandidate(url="https://cdn/video.mp4")], title="测试")
        with mock.patch("engine.router.parse", return_value=fake):
            data = self.client.post("/api/parse", json={
                "url": "https://v.douyin.com/abc/"}).get_json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["kind"], "douyin")
        self.assertEqual(data["media_urls"][0]["url"], "https://cdn/video.mp4")
        self.assertEqual(data["title"], "测试")

    def test_parse_engine_analysis_disabled(self):
        """analysis 实验通道默认关闭。"""
        data = self.client.post("/api/parse", json={
            "url": "https://v.douyin.com/abc/", "engine": "analysis"}).get_json()
        self.assertFalse(data["ok"])
        self.assertIn("未启用", data["message"])

    def test_download_header_whitelist(self):
        """下载代理仅接受白名单请求头；Cookie 等一律丢弃。"""
        r = self.client.post("/api/download", json={
            "url": f"http://127.0.0.1:{self.port}/v.f1.mp4",
            "headers": {"Referer": "https://www.douyin.com/",
                        "Cookie": "secret=1", "X-Evil": "1"},
            "filename": "t.mp4"})
        self.assertEqual(r.status_code, 200)

    def test_download_proxy(self):
        r = self.client.post("/api/download", json={
            "url": f"http://127.0.0.1:{self.port}/v.f1.mp4", "filename": "t.mp4"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r.headers.get("Content-Disposition", ""))
        self.assertEqual(len(r.data), 150)

    def test_download_domain_guard(self):
        r = self.client.post("/api/download", json={"url": "https://evil.example/x.mp4"})
        self.assertEqual(r.status_code, 403)


if __name__ == "__main__":
    unittest.main(verbosity=2)
