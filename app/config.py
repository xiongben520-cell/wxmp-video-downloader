"""应用配置管理。

使用 dataclass 定义配置结构，并提供 JSON 文件的读取与保存。
配置文件默认位于用户目录下的 ``.wxmp-video-downloader/config.json``，
避免污染程序安装目录。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Sequence

from .rules import (
    DEFAULT_BODY_KEYWORDS,
    DEFAULT_URL_EXCLUDE,
    DEFAULT_URL_INCLUDE,
)

DEFAULT_PORT = 9898
DEFAULT_REFERER = "https://servicewechat.com/"
DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 "
    "MiniProgramEnv/Windows WindowsWechat/WMPF"
)


def default_config_dir() -> Path:
    """返回默认配置目录。"""
    return Path.home() / ".wxmp-video-downloader"


def default_config_path() -> Path:
    """返回默认配置文件路径。"""
    return default_config_dir() / "config.json"


def default_download_dir() -> str:
    """返回默认下载目录字符串。"""
    return str(Path.home() / "Videos" / "wxmp-video-downloader")


def _as_string_list(value: Any, fallback: Sequence[str]) -> list[str]:
    """把配置值安全转换为字符串列表。"""
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return list(fallback)


@dataclass
class AppConfig:
    """应用配置数据类。"""

    download_dir: str = field(default_factory=default_download_dir)
    port: int = DEFAULT_PORT
    url_include: list[str] = field(default_factory=lambda: list(DEFAULT_URL_INCLUDE))
    url_exclude: list[str] = field(default_factory=lambda: list(DEFAULT_URL_EXCLUDE))
    body_keywords: list[str] = field(
        default_factory=lambda: list(DEFAULT_BODY_KEYWORDS)
    )
    header_referer: str = DEFAULT_REFERER
    header_ua: str = DEFAULT_UA
    use_range: bool = True
    auto_download: bool = True
    cert_installed: bool = False
    wx_logged_in: bool = False      # 视频号元宝登录态状态（只存布尔，不存凭据）
    prefer_quality: str = ""        # 视频号画质偏好：h264 / h265
    cookie_browser: str = ""        # 抖音游客 Cookie 来源浏览器："chrome"/"edge"/"firefox"

    def to_dict(self) -> dict[str, Any]:
        """转换为可 JSON 序列化的字典。"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "AppConfig":
        """从字典构造配置，自动忽略未知字段并校正类型。"""
        config = cls()
        if not isinstance(data, dict):
            return config

        if isinstance(data.get("download_dir"), str) and data["download_dir"].strip():
            config.download_dir = data["download_dir"].strip()
        try:
            port = int(data.get("port", config.port))
            if 1 <= port <= 65535:
                config.port = port
        except (TypeError, ValueError):
            pass
        config.url_include = _as_string_list(
            data.get("url_include"), DEFAULT_URL_INCLUDE
        )
        config.url_exclude = _as_string_list(
            data.get("url_exclude"), DEFAULT_URL_EXCLUDE
        )
        config.body_keywords = _as_string_list(
            data.get("body_keywords"), DEFAULT_BODY_KEYWORDS
        )
        if isinstance(data.get("header_referer"), str):
            config.header_referer = data["header_referer"]
        if isinstance(data.get("header_ua"), str):
            config.header_ua = data["header_ua"]
        if isinstance(data.get("use_range"), bool):
            config.use_range = data["use_range"]
        if isinstance(data.get("auto_download"), bool):
            config.auto_download = data["auto_download"]
        if isinstance(data.get("cert_installed"), bool):
            config.cert_installed = data["cert_installed"]
        return config

    def save(self, path: Path | str | None = None) -> Path:
        """保存配置到 JSON 文件，返回实际写入的路径。"""
        target = Path(path) if path is not None else default_config_path()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return target

    @classmethod
    def load(cls, path: Path | str | None = None) -> "AppConfig":
        """从 JSON 文件加载配置；文件不存在或内容损坏时返回默认配置。"""
        target = Path(path) if path is not None else default_config_path()
        if not target.exists():
            return cls()
        try:
            data = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return cls()
        return cls.from_dict(data)
