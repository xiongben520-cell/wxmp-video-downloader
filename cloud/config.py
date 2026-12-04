"""云端配置：全部来自环境变量，绝不硬编码凭据、绝不写入仓库。

环境变量清单（见 .env.example）：
- WX_USER_ID / WX_CODE : 微信登录态 id 与 code（analysis 实验通道用，默认关闭）
- WX_REFERER / WX_UA  : 下载真实地址时携带的请求头
- FLASK_SECRET        : Flask session 密钥
- PORT / HOST         : 监听地址
- MAX_CONTENT_LENGTH  : 上传/输入大小上限
- WX_CHANNELS_HOME    : 元宝登录态凭据目录（含 auth.json，0600；视频号解析必需）
- ANALYSIS_ENABLED    : 是否启用 analysis 实验通道（true/false，默认 false）
- DOUYIN_COOKIE       : 抖音 Cookie（可选；仅失败降级时用，绝不写日志）
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

DEFAULT_REFERER = "https://servicewechat.com/"
DEFAULT_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 "
              "MiniProgramEnv/Windows WindowsWechat/WMPF")

ENGINE_VERSION = "direct-parse/1.0"


@dataclass(frozen=True)
class CloudConfig:
    wx_user_id: str
    wx_code: str
    referer: str
    user_agent: str
    secret_key: str
    host: str
    port: int
    max_content_length: int
    # 新增字段必须带默认值（兼容旧 CloudConfig(...) 位置构造的测试红线）
    wx_auth_path: str = ""
    analysis_enabled: bool = False
    douyin_cookie: str = ""

    @property
    def login_ready(self) -> bool:
        return bool(self.wx_user_id and self.wx_code)

    @classmethod
    def from_env(cls) -> "CloudConfig":
        return cls(
            wx_user_id=os.environ.get("WX_USER_ID", "").strip(),
            wx_code=os.environ.get("WX_CODE", "").strip(),
            referer=os.environ.get("WX_REFERER", DEFAULT_REFERER).strip(),
            user_agent=os.environ.get("WX_UA", DEFAULT_UA).strip(),
            secret_key=os.environ.get("FLASK_SECRET", "dev-only-change-me"),
            host=os.environ.get("HOST", "0.0.0.0"),
            port=int(os.environ.get("PORT", "8000")),
            max_content_length=int(os.environ.get("MAX_CONTENT_LENGTH", str(1024 * 1024))),
            wx_auth_path=os.environ.get("WX_CHANNELS_HOME", "").strip(),
            analysis_enabled=os.environ.get("ANALYSIS_ENABLED", "false").strip().lower()
            in ("1", "true", "yes"),
            douyin_cookie=os.environ.get("DOUYIN_COOKIE", "").strip(),
        )
