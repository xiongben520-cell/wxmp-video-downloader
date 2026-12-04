"""rules 模块单元测试（纯函数，离线运行）。"""

from __future__ import annotations

import json
import unittest

from app.rules import (
    body_hit,
    extract_media_urls,
    get_header,
    guess_ext,
    is_wechat_ua,
    looks_like_media_url,
    url_hit,
)


class TestRules(unittest.TestCase):
    """抓包规则函数测试。"""

    def test_get_header_case_insensitive(self) -> None:
        self.assertEqual(
            get_header({"user-agent": "abc"}, "User-Agent"),
            "abc",
        )
        self.assertEqual(get_header(None, "User-Agent"), "")

    def test_is_wechat_ua(self) -> None:
        positive = [
            "Mozilla/5.0 MiniProgramEnv/Windows WindowsWechat/WMPF",
            "Mozilla/5.0 MicroMessenger/8.0",
            "Mozilla/5.0 WMPF",
        ]
        negative = [
            "Mozilla/5.0 (Windows NT 10.0) Chrome/120.0.0.0",
            "curl/8.0",
            "",
        ]
        for user_agent in positive:
            with self.subTest(user_agent=user_agent):
                self.assertTrue(is_wechat_ua({"User-Agent": user_agent}))
        for user_agent in negative:
            with self.subTest(user_agent=user_agent):
                self.assertFalse(is_wechat_ua({"User-Agent": user_agent}))

    def test_url_hit_include_and_exclude(self) -> None:
        self.assertTrue(url_hit("https://x/v.f841868.mp4?t=1"))
        self.assertTrue(url_hit("https://x/a.m3u8?token=2"))
        self.assertTrue(url_hit("https://x/play.do?callback=jsonp"))
        self.assertFalse(url_hit("https://x/a.m3u8/index.ts"))
        self.assertFalse(url_hit("https://x/logo.png"))
        self.assertFalse(url_hit("https://x/unknown"))
        self.assertTrue(url_hit("https://x/anything", include=[]))
        self.assertFalse(url_hit("", include=[]))

    def test_url_hit_exclude_priority(self) -> None:
        # include 为空时只做排除判断；exclude 永远优先于 include。
        self.assertTrue(url_hit("https://x/anything", include=[]))
        self.assertFalse(url_hit("https://x/logo.png", include=[]))
        self.assertFalse(url_hit("https://x/logo.png", include=[".png"]))
        self.assertTrue(url_hit("https://x/v.f1.mp4", include=[], exclude=[]))

    def test_body_hit(self) -> None:
        self.assertTrue(body_hit('{"v_url":"https://x/a.mp4"}'))
        self.assertTrue(body_hit("PLAYLIST m3u8"))
        self.assertFalse(body_hit('{"title":"hello"}'))
        self.assertFalse(body_hit(""))

    def test_extract_media_urls_from_nested_json(self) -> None:
        payload = (
            '{"code":0,"data":{"item":{"fileUrl":"https://a.test/v.mp4?t=1",'
            '"extra":{"video_url":"https://a.test/b.m3u8"}},"list":'
            '[{"play_url":"https://a.test/c.flv"}]},"msg":"ok"}'
        )
        urls = extract_media_urls(payload)
        self.assertEqual(
            urls,
            [
                "https://a.test/v.mp4?t=1",
                "https://a.test/b.m3u8",
                "https://a.test/c.flv",
            ],
        )

    def test_extract_media_urls_dedup_and_text_fallback(self) -> None:
        text = (
            "result: https://cdn.test/path/v.f123.mp4?t=9 "
            "and https://cdn.test/path/v.f123.mp4?t=9 "
            "and https://cdn.test/a.png"
        )
        urls = extract_media_urls(text)
        self.assertEqual(urls, ["https://cdn.test/path/v.f123.mp4?t=9"])

    def test_extract_media_urls_empty(self) -> None:
        self.assertEqual(extract_media_urls(""), [])
        self.assertEqual(extract_media_urls("nothing here"), [])

    def test_extract_media_urls_excludes_segments(self) -> None:
        # .ts / .m4s 分片必须排除，交给 m3u8 合并流程，不能作为完整视频。
        payload = json.dumps(
            {
                "data": {
                    "fileUrl": "https://cdn.test/hls/seg0.ts?token=1",
                    "video_url": "https://cdn.test/hls/seg1.m4s?token=2",
                    "play_url": "https://cdn.test/full.mp4?t=3",
                }
            }
        )
        self.assertEqual(extract_media_urls(payload), ["https://cdn.test/full.mp4?t=3"])

    def test_extract_media_urls_jsonp(self) -> None:
        inner = json.dumps(
            {
                "code": 0,
                "data": {
                    "fileUrl": "https://cdn.test/v.f888.mp4?t=7",
                    "v_url": "https://cdn.test/b.m3u8",
                },
            }
        )
        cases = [
            f"jso1234({inner});",
            f"callback({inner})",
            f"callback && callback({inner});",
        ]
        for payload in cases:
            with self.subTest(payload=payload[:30]):
                self.assertEqual(
                    extract_media_urls(payload),
                    ["https://cdn.test/v.f888.mp4?t=7", "https://cdn.test/b.m3u8"],
                )

    def test_guess_ext(self) -> None:
        self.assertEqual(guess_ext("https://x/v.f841868.mp4?t=1"), ".mp4")
        self.assertEqual(guess_ext("https://x/a.m3u8?token=2"), ".m3u8")
        self.assertEqual(guess_ext("https://x/a.mp3"), ".mp3")
        self.assertEqual(guess_ext("https://x/a", "application/vnd.apple.mpegurl"), ".m3u8")
        self.assertEqual(guess_ext("https://x/a", "video/x-flv"), ".flv")
        self.assertEqual(guess_ext("https://x/a"), ".mp4")

    def test_looks_like_media_url(self) -> None:
        self.assertTrue(looks_like_media_url("https://x/v.f1.mp4?t=1"))
        self.assertTrue(looks_like_media_url("https://x/a.m3u8"))
        self.assertFalse(looks_like_media_url("https://x/play.do?callback=1"))
        self.assertFalse(looks_like_media_url(""))


if __name__ == "__main__":
    unittest.main()
