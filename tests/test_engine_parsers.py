# -*- coding: utf-8 -*-
"""统一解析引擎离线测试：路由分类、降级、契约行为。不依赖真实网络。"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine import router  # noqa: E402
from engine.contracts import ParseOptions, ParseResult, UrlKind  # noqa: E402
from engine.direct import is_direct_media  # noqa: E402
from engine.douyin import expand_short_url, parse as douyin_parse  # noqa: E402
from engine.mini_token import is_mini_token  # noqa: E402
from engine.wechat_channels import (  # noqa: E402
    auth_exists,
    is_sph_url,
    parse as sph_parse,
)


class TestClassify(unittest.TestCase):
    """路由分类测试。"""

    def test_douyin_short(self):
        self.assertEqual(router.classify("https://v.douyin.com/iABC123/"), UrlKind.DOUYIN)

    def test_douyin_long(self):
        self.assertEqual(
            router.classify("https://www.douyin.com/video/7234567890123456789"),
            UrlKind.DOUYIN,
        )

    def test_douyin_share_text(self):
        # 分享文本含中文与链接，应提取出 URL
        text = '8.88 Kfx:/ 复制打开抖音，看看【xxx】的作品 https://v.douyin.com/iAbCdE/ 出发'
        self.assertEqual(router.classify(text), UrlKind.DOUYIN)

    def test_sph(self):
        self.assertEqual(
            router.classify("https://weixin.qq.com/sph/ABCdef123"),
            UrlKind.WECHAT_CHANNELS,
        )

    def test_mini_token(self):
        self.assertEqual(
            router.classify("#小程序://健康武汉官微/ZHAXb73nuwpvJXm"),
            UrlKind.MINI_PROGRAM_TOKEN,
        )

    def test_direct_media(self):
        self.assertEqual(
            router.classify("https://1259064512.vod2.myqcloud.com/v.f841868.mp4?t=1"),
            UrlKind.DIRECT_MEDIA,
        )

    def test_unknown(self):
        self.assertEqual(router.classify("https://example.com/page"), UrlKind.UNKNOWN)
        self.assertEqual(router.classify(""), UrlKind.UNKNOWN)
        self.assertEqual(router.classify("随便一段话"), UrlKind.UNKNOWN)


class TestMiniToken(unittest.TestCase):
    def test_need_capture(self):
        r = router.parse("#小程序://test/abc")
        self.assertFalse(r.ok)
        self.assertTrue(r.need_capture)
        self.assertFalse(r.need_login)
        self.assertEqual(r.kind, UrlKind.MINI_PROGRAM_TOKEN)

    def test_is_mini_token(self):
        self.assertTrue(is_mini_token("  #小程序://x/y"))
        self.assertFalse(is_mini_token("https://weixin.qq.com/sph/x"))


class TestSphHelpers(unittest.TestCase):
    def test_is_sph_url(self):
        self.assertTrue(is_sph_url("https://weixin.qq.com/sph/ABC123"))
        self.assertFalse(is_sph_url("https://weixin.qq.com/f/ABC"))
        self.assertFalse(is_sph_url("not a url"))

    def test_auth_exists_default_missing(self):
        # 默认环境无 auth.json（本机未登录）→ False；不读内容只判存在
        opts = ParseOptions(wx_auth_path=str(Path(__file__).parent / "_no_such_dir"))
        self.assertFalse(auth_exists(opts))


class TestSphParseNoAuth(unittest.TestCase):
    def test_need_login_without_auth(self):
        opts = ParseOptions(wx_auth_path=str(Path(__file__).parent / "_no_such_dir"))
        r = sph_parse("https://weixin.qq.com/sph/ABC123", opts)
        self.assertFalse(r.ok)
        self.assertTrue(r.need_login)
        self.assertIn("登录", r.message)


class TestDouyinParse(unittest.TestCase):
    def _fake_info(self):
        return {
            "url": "https://v26-cold.douyinvod.com/video.mp4?sig=1",
            "ext": "mp4",
            "http_headers": {"Referer": "https://www.douyin.com/", "User-Agent": "UA"},
        }

    @mock.patch("engine.douyin.extract_media")
    def test_success(self, m_extract):
        from engine.contracts import MediaCandidate

        m_extract.return_value = [
            MediaCandidate(url="https://cdn/video.mp4", ext=".mp4", expires_in_hint=7200)
        ]
        r = douyin_parse("https://www.douyin.com/video/123", ParseOptions())
        self.assertTrue(r.ok)
        self.assertEqual(len(r.media_urls), 1)
        self.assertEqual(r.media_urls[0].url, "https://cdn/video.mp4")
        self.assertIsNotNone(r.expires_at)

    @mock.patch("engine.douyin.extract_media")
    def test_need_login_on_cookie_error(self, m_extract):
        m_extract.side_effect = RuntimeError("Fresh cookies are needed")
        r = douyin_parse("https://v.douyin.com/abc/", ParseOptions())
        self.assertFalse(r.ok)
        self.assertTrue(r.need_login)
        self.assertIn("Cookie", r.message)

    @mock.patch("engine.douyin.extract_media")
    def test_generic_failure(self, m_extract):
        m_extract.side_effect = ValueError("boom")
        r = douyin_parse("https://v.douyin.com/abc/", ParseOptions())
        self.assertFalse(r.ok)
        self.assertFalse(r.need_login)
        self.assertIn("boom", r.message)

    def test_expand_short_url_uses_mobile_ua(self):
        # 只验证带移动端 UA 与 redirects（不发真实网络请求，mock requests.get）
        with mock.patch("engine.douyin.requests.get") as m_get:
            m_get.return_value.url = "https://www.douyin.com/video/123"
            m_get.return_value.raise_for_status = lambda: None
            out = expand_short_url("https://v.douyin.com/abc/")
            self.assertEqual(out, "https://www.douyin.com/video/123")
            headers = m_get.call_args.kwargs["headers"]
            self.assertIn("Android", headers["User-Agent"])
            self.assertTrue(m_get.call_args.kwargs.get("allow_redirects"))


class TestDirect(unittest.TestCase):
    def test_is_direct_media(self):
        self.assertTrue(is_direct_media("https://a.com/v.mp4"))
        self.assertTrue(is_direct_media("https://a.com/v.m3u8?token=1"))
        self.assertFalse(is_direct_media("https://a.com/page"))
        self.assertFalse(is_direct_media("https://a.com/photo.ts"))

    def test_parse_direct(self):
        r = router.parse("https://cdn.example.com/v.f1.mp4")
        self.assertTrue(r.ok)
        self.assertEqual(r.kind, UrlKind.DIRECT_MEDIA)
        self.assertEqual(len(r.media_urls), 1)


class TestContract(unittest.TestCase):
    def test_parse_result_to_dict(self):
        r = ParseResult(ok=True, kind=UrlKind.DOUYIN, message="m")
        d = r.to_dict()
        self.assertEqual(d["kind"], "douyin")
        self.assertIn("media_urls", d)
        self.assertIn("need_capture", d)

    def test_normalize_extracts_url(self):
        text = '看看这个 https://v.douyin.com/iAbC/）很好看'
        self.assertEqual(router._normalize(text), "https://v.douyin.com/iAbC/")


if __name__ == "__main__":
    unittest.main()
