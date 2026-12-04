"""config 模块单元测试（临时目录，离线运行）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.config import AppConfig, DEFAULT_PORT, DEFAULT_REFERER


class TestConfig(unittest.TestCase):
    """配置读写与类型校正测试。"""

    def test_defaults(self) -> None:
        config = AppConfig()
        self.assertEqual(config.port, DEFAULT_PORT)
        self.assertEqual(config.header_referer, DEFAULT_REFERER)
        self.assertIn(".m3u8", config.url_include)
        self.assertIn(".ts", config.url_exclude)
        self.assertTrue(config.auto_download)

    def test_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            config = AppConfig()
            config.download_dir = str(Path(tmp) / "downloads")
            config.port = 9999
            config.url_include = ["a", "b"]
            config.body_keywords = ["mp4"]
            config.auto_download = False

            saved_path = config.save(path)
            self.assertEqual(saved_path, path)
            self.assertTrue(path.exists())

            loaded = AppConfig.load(path)
            self.assertEqual(loaded.download_dir, config.download_dir)
            self.assertEqual(loaded.port, 9999)
            self.assertEqual(loaded.url_include, ["a", "b"])
            self.assertEqual(loaded.body_keywords, ["mp4"])
            self.assertFalse(loaded.auto_download)

    def test_from_dict_coerces_types(self) -> None:
        config = AppConfig.from_dict(
            {
                "port": "7777",
                "url_include": "a, b,,c",
                "body_keywords": ["mp4", 123],
                "unknown_field": "ignored",
                "auto_download": False,
            }
        )
        self.assertEqual(config.port, 7777)
        self.assertEqual(config.url_include, ["a", "b", "c"])
        self.assertEqual(config.body_keywords, ["mp4", "123"])
        self.assertFalse(config.auto_download)
        self.assertNotIn("unknown_field", config.to_dict())

    def test_from_dict_invalid_port_keeps_default(self) -> None:
        config = AppConfig.from_dict({"port": "not-a-number"})
        self.assertEqual(config.port, DEFAULT_PORT)

    def test_load_missing_or_broken_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.json"
            self.assertEqual(AppConfig.load(missing).port, DEFAULT_PORT)

            broken = Path(tmp) / "broken.json"
            broken.write_text("{not json", encoding="utf-8")
            self.assertEqual(AppConfig.load(broken).port, DEFAULT_PORT)


if __name__ == "__main__":
    unittest.main()
