"""QA 独立补充测试：覆盖交付测试未触及的边界与真实链路缺口。

重点：
1. rules 的空值/大小写/None 边界；
2. config 中文往返与字段保留；
3. m3u8 空播放列表与 METHOD=NONE；
4. downloader 请求头是否真实送达服务端、签名查询串是否保留、
   文件名 hash 稳定性、加密 HLS 错误路径。

仅新增测试文件，不修改 app/ 源码。
"""

from __future__ import annotations

import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.config import AppConfig
from app.downloader import download_file, make_filename
from app.m3u8 import EncryptedHlsError, is_encrypted, parse_segments
from app.rules import body_hit, extract_media_urls, guess_ext, is_wechat_ua, url_hit

MP4_BYTES = b"QA-MP4-DATA-1234567890"


class _RoutingHandler(BaseHTTPRequestHandler):
    """记录请求头，并按路径返回 mp4 或 m3u8。"""

    playlist: bytes = b""
    seen_headers: dict[str, str] = {}
    seen_path: str = ""

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        _RoutingHandler.seen_path = self.path
        _RoutingHandler.seen_headers = {k.lower(): v for k, v in self.headers.items()}
        if self.path.startswith("/hls/"):
            body = _RoutingHandler.playlist
            content_type = "application/vnd.apple.mpegurl"
        else:
            body = MP4_BYTES
            content_type = "video/mp4"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format: str, *_args: object) -> None:
        pass


class TestQARulesBoundary(unittest.TestCase):
    """rules 边界补测。"""

    def test_ua_case_insensitive_key_none_and_combined(self) -> None:
        self.assertTrue(is_wechat_ua({"user-agent": "MiniProgramEnv/Windows"}))
        self.assertTrue(
            is_wechat_ua(
                {
                    "User-Agent": (
                        "Mozilla/5.0 MiniProgramEnv/Windows WindowsWechat/WMPF "
                        "MicroMessenger/8.0"
                    )
                }
            )
        )
        self.assertFalse(is_wechat_ua(None))
        self.assertFalse(is_wechat_ua({}))

    def test_url_hit_case_insensitive_and_empty_rules(self) -> None:
        self.assertTrue(
            url_hit("https://X/PLAY.DO?Callback=jso", ["play.do?callback="], ["ts"])
        )
        # 设计契约：include/exclude 的类型为 Iterable[str]（非 Optional），
        # 实际调用链 CaptureAddon 中二者恒为 list；「不限制」用空列表表达。
        self.assertTrue(url_hit("https://x/a.mp4", [], []))
        # exclude 为空时不排除任何 URL；.ts 需显式列入 exclude 才会被丢弃。
        self.assertTrue(url_hit("https://x/a.ts", [], []))
        self.assertFalse(url_hit("https://x/a.ts", [], [".ts"]))

    def test_body_hit_none_and_empty(self) -> None:
        self.assertFalse(body_hit(None))
        self.assertFalse(body_hit(""))

    def test_extract_ignores_invalid_field_values(self) -> None:
        text = '{"url":"","video_url":null,"play_url":123,"fileUrl":"  "}'
        self.assertEqual(extract_media_urls(text), [])

    def test_guess_ext_query_mislead_falls_back(self) -> None:
        # 查询串里的 .mp4 不应被当成路径扩展名；最终回落默认 .mp4，不抛异常。
        self.assertEqual(guess_ext("https://x/get?name=a.mp4", "text/html"), ".mp4")


class TestQAConfigBoundary(unittest.TestCase):
    """config 边界补测。"""

    def test_chinese_roundtrip_and_unmodified_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            config = AppConfig()
            config.download_dir = str(Path(tmp) / "中文下载目录")
            config.url_include = ["中文规则", ".m3u8"]
            config.port = 9123
            saved = config.save(path)
            self.assertEqual(saved, path)
            loaded = AppConfig.load(path)
            self.assertEqual(loaded.download_dir, config.download_dir)
            self.assertEqual(loaded.url_include, ["中文规则", ".m3u8"])
            self.assertEqual(loaded.port, 9123)
            self.assertEqual(loaded.url_exclude, config.url_exclude)
            self.assertEqual(loaded.body_keywords, config.body_keywords)


class TestQAM3u8Boundary(unittest.TestCase):
    """m3u8 边界补测。"""

    def test_empty_playlist_returns_no_segments(self) -> None:
        self.assertEqual(parse_segments("#EXTM3U\n"), [])
        self.assertEqual(parse_segments(""), [])

    def test_method_none_is_not_encrypted(self) -> None:
        self.assertFalse(is_encrypted("#EXTM3U\n#EXT-X-KEY:METHOD=NONE\nseg.ts\n"))


class TestQADownloaderWire(unittest.TestCase):
    """downloader 真实链路补测（本地回环服务）。"""

    def setUp(self) -> None:
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _RoutingHandler)
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True
        )
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        _RoutingHandler.seen_headers = {}
        _RoutingHandler.seen_path = ""

    def test_request_headers_reach_server_and_signature_preserved(self) -> None:
        """验证 build_headers 的请求头真实发出，且签名查询串完整保留。"""
        path = "/video/v.f123.mp4?t=abc&us=xyz&rlimit=3"
        url = self.base + path
        with tempfile.TemporaryDirectory() as tmp:
            saved = download_file(url, tmp)
            self.assertEqual(Path(saved).read_bytes(), MP4_BYTES)

        self.assertEqual(_RoutingHandler.seen_path, path)
        headers = _RoutingHandler.seen_headers
        self.assertIn("servicewechat.com", headers.get("referer", ""))
        self.assertIn("MiniProgramEnv/Windows", headers.get("user-agent", ""))
        self.assertEqual(headers.get("range"), "bytes=0-")

    def test_filename_hash_stable_and_distinct(self) -> None:
        first = make_filename("https://x.test/a.mp4?t=1")
        second = make_filename("https://x.test/a.mp4?t=1")
        third = make_filename("https://x.test/b.mp4?t=1")
        self.assertEqual(first.split("_")[-1], second.split("_")[-1])
        self.assertNotEqual(first.split("_")[-1], third.split("_")[-1])
        self.assertRegex(first, r"^\d{8}_\d{6}_x_test_[0-9a-f]{8}\.mp4$")

    def test_encrypted_hls_raises_with_specific_error(self) -> None:
        """加密 m3u8 必须显式报错，不能静默产出空/错误文件。"""
        _RoutingHandler.playlist = (
            b'#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="k.key"\n'
            b"#EXTINF:1,\nseg0.ts\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(EncryptedHlsError):
                download_file(self.base + "/hls/index.m3u8", tmp)
            self.assertEqual(list(Path(tmp).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
