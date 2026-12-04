"""云端解析核心：调用 analysis 接口，从响应中提取真实视频地址。

【实验通道说明】本模块已被 engine/ 统一解析引擎（抖音/视频号直接解析）取代为
默认主通道；仅当 ANALYSIS_ENABLED=true 且请求显式带 engine=analysis 时才走这里。

重要事实（已实证，勿删）：
1. #小程序:// 是微信内部口令，不含视频直链，analysis 接口不直接接受它。
2. analysis 接口硬依赖微信登录态 id/code；缺失时返回 {"code":2,"message":"用户信息为空"}。
3. 本模块的职责是：把「标准视频页 URL + 有效 id/code」交给接口，提取返回的媒体地址。
   对于小程序口令，给出明确引导而非伪造成功。

设计：所有失败都返回结构化 result（ok=False + 可读 message），不抛裸异常到 Web 层。
"""

from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from . import signer

# 微信登录态缺失时接口的标准返回特征
NO_LOGIN_CODE = 2
NO_LOGIN_MSG = "用户信息为空"

MEDIA_KEYS = ("fileUrl", "video_url", "play_url", "v_url", "url", "download_url", "mp4_url")
MEDIA_EXT_RE = re.compile(r"\.(mp4|m3u8|flv|mp3)(\?|$)", re.I)
JSONP_RE = re.compile(r"^\s*[\w.$]+\s*\((.*)\)\s*;?\s*$", re.S)


@dataclass
class ResolveResult:
    ok: bool
    message: str
    source_url: str = ""
    media_urls: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    api_status: int | None = None
    need_login: bool = False


def is_mini_program_token(text: str) -> bool:
    """判断是否为 #小程序:// 分享口令（这类口令不能被 analysis 直接解析）。"""
    return bool(text and text.strip().startswith("#小程序://"))


def normalize_input(text: str) -> tuple[str, str]:
    """规范化用户输入，返回 (url_or_token, 提示信息)。"""
    value = (text or "").strip()
    if not value:
        return "", "输入为空"
    if is_mini_program_token(value):
        # 尝试从口令中提取可能的 http(s) 链接；拿不到就原样返回并给引导
        m = re.search(r"https?://[^\s]+", value)
        if m:
            return m.group(0), "已从口令中提取到 http 链接"
        return value, "小程序口令不含视频直链，需在微信中打开视频页并复制其真实链接"
    if not re.match(r"^https?://", value, re.I):
        return value, "输入既不是 http(s) 链接也不是小程序口令"
    return value, ""


def _strip_jsonp(text: str) -> str:
    """剥掉 callback({...}) 形式的 JSONP 包裹。"""
    m = JSONP_RE.match(text or "")
    return m.group(1) if m else text


def extract_media_urls(obj: Any, _depth: int = 0) -> list[str]:
    """从接口返回的 JSON/JSONP 中递归提取媒体地址。

    - 命中已知字段（fileUrl 等）且值像媒体/链接 → 收
    - 任意字符串值本身以 .mp4/.m3u8 等结尾 → 收
    - 排除 .ts/.m4s 分片（应交由 m3u8 合并）
    - 深度上限 8，防循环嵌套
    """
    found: list[str] = []
    if _depth > 8:
        return found
    if isinstance(obj, dict):
        for key, val in obj.items():
            if isinstance(val, str):
                if key in MEDIA_KEYS or MEDIA_EXT_RE.search(val):
                    candidate = val.strip()
                    if candidate.startswith(("http://", "https://")) and not re.search(r"\.(ts|m4s)(\?|$)", candidate, re.I):
                        found.append(candidate)
            else:
                found.extend(extract_media_urls(val, _depth + 1))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(extract_media_urls(item, _depth + 1))
    elif isinstance(obj, str):
        stripped = _strip_jsonp(obj)
        try:
            found.extend(extract_media_urls(json.loads(stripped), _depth + 1))
        except (ValueError, TypeError):
            pass
    # 去重保序
    seen: set[str] = set()
    return [u for u in found if not (u in seen or seen.add(u))]


def call_api(endpoint: str, data: dict, timeout: int = 20) -> dict[str, Any]:
    """调用小程序 API，返回结构化结果。"""
    url, headers, body, raw, sign = signer.build(endpoint, data)
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", "replace")
            return {"ok": True, "status": resp.status, "text": text,
                    "raw": raw, "sign": sign, "url": url}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": repr(exc), "raw": raw, "sign": sign, "url": url}


def parse(source: str, user_id: str = "", code: str = "", timeout: int = 20) -> ResolveResult:
    """主解析入口。

    Args:
        source: 用户粘贴的小程序口令或视频页 URL
        user_id: 微信登录态 id（从配置/请求传入）
        code: 微信登录态 code
        timeout: 接口超时秒数
    """
    url, hint = normalize_input(source)
    if not url:
        return ResolveResult(ok=False, message=hint or "输入为空", source_url=source)

    if is_mini_program_token(url):
        return ResolveResult(
            ok=False,
            message=("收到小程序口令，但它不含视频直链、analysis 接口无法解析。"
                     "请在微信中打开视频、点分享→复制链接，粘贴该视频页链接后再解析。"
                     f"（接口提示：{hint}）"),
            source_url=source,
            need_login=False,
        )

    if not user_id or not code:
        return ResolveResult(
            ok=False,
            message="缺少微信登录态 id/code：analysis 接口需要有效登录态，当前为空。"
                    "请管理员在服务配置中填入 id 与 code 后重试。",
            source_url=url,
            need_login=True,
        )

    resp = call_api("analysis", {"url": url, "id": user_id, "code": code}, timeout=timeout)
    if not resp.get("ok"):
        return ResolveResult(ok=False, message=f"接口请求失败：{resp.get('error')}",
                             source_url=url, raw={"raw": resp.get("raw"), "sign": resp.get("sign")},
                             api_status=None)

    text = resp["text"]
    try:
        payload = json.loads(_strip_jsonp(text))
    except (ValueError, TypeError):
        payload = {"_raw_text": text}

    api_code = payload.get("code") if isinstance(payload, dict) else None
    api_msg = payload.get("message") if isinstance(payload, dict) else ""
    result = ResolveResult(ok=False, message=str(api_msg or "解析失败"),
                           source_url=url, raw=payload, api_status=resp["status"])

    if api_code == NO_LOGIN_CODE and NO_LOGIN_MSG in str(api_msg):
        result.need_login = True
        result.message = "微信登录态无效或已过期（接口返回：用户信息为空），请更新 id/code。"
        return result

    if api_code not in (0, 200, None):
        return result

    media = extract_media_urls(payload)
    if not media:
        result.message = "接口响应中未发现可下载媒体地址（可能该视频需登录/已失效）。"
        return result

    result.ok = True
    result.message = f"解析成功，发现 {len(media)} 个媒体地址"
    result.media_urls = media
    return result
