"""m3u8 模块单元测试（纯文本与临时文件，离线运行）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.m3u8 import (
    EncryptedHlsError,
    is_encrypted,
    is_m3u8,
    merge_segments,
    parse_segments,
)


class TestM3u8(unittest.TestCase):
    """明文 HLS 解析与合并测试。"""

    PLAYLIST = """#EXTM3U
#EXT-X-VERSION:3
#EXT-X-TARGETDURATION:10
#EXTINF:10.0,
seg0.ts
#EXTINF:10.0,
seg1.ts
#EXT-X-ENDLIST
"""

    def test_is_m3u8(self) -> None:
        self.assertTrue(is_m3u8(self.PLAYLIST))
        self.assertTrue(is_m3u8("https://cdn.test/a.m3u8?token=1"))
        self.assertFalse(is_m3u8("https://cdn.test/a.mp4"))
        self.assertFalse(is_m3u8(""))

    def test_is_encrypted(self) -> None:
        self.assertFalse(is_encrypted(self.PLAYLIST))
        self.assertFalse(
            is_encrypted("#EXTM3U\n#EXT-X-KEY:METHOD=NONE\nseg0.ts\n")
        )
        self.assertTrue(
            is_encrypted(
                "#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI=\"key.key\"\nseg0.ts\n"
            )
        )

    def test_parse_segments_relative(self) -> None:
        segments = parse_segments(self.PLAYLIST, "https://cdn.test/hls/index.m3u8")
        self.assertEqual(
            segments,
            ["https://cdn.test/hls/seg0.ts", "https://cdn.test/hls/seg1.ts"],
        )

    def test_parse_segments_absolute(self) -> None:
        playlist = "#EXTM3U\n#EXTINF:1,\nhttps://cdn.test/a.ts\n"
        self.assertEqual(parse_segments(playlist), ["https://cdn.test/a.ts"])

    def test_parse_segments_encrypted_raises(self) -> None:
        playlist = (
            '#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="k"\n'
            "#EXTINF:1,\nseg0.ts\n"
        )
        with self.assertRaises(EncryptedHlsError) as context:
            parse_segments(playlist)
        self.assertIn("key/IV", str(context.exception))

    def test_merge_segments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "a.ts"
            second = Path(tmp) / "b.ts"
            first.write_bytes(b"AAA")
            second.write_bytes(b"BBB")
            output = Path(tmp) / "out.mp4"
            result = merge_segments([str(first), str(second)], str(output))
            self.assertEqual(result, str(output))
            self.assertEqual(output.read_bytes(), b"AAABBB")

    def test_merge_segments_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                merge_segments([str(Path(tmp) / "missing.ts")], str(Path(tmp) / "o.mp4"))


if __name__ == "__main__":
    unittest.main()
