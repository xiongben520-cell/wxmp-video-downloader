"""抓包过滤规则（纯函数模块）。

提供微信 User-Agent 识别、URL 命中判断、响应体关键字判断、
从文本/JSON 中递归提取真实媒体地址以及文件扩展名推断。

本模块不依赖任何第三方库，可离线单元测试。
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterable, Mapping, Sequence

# 微信（Windows 小程序环境）User-Agent 特征，命中任意一个即可认定为微信流量。
WECHAT_UA_TOKENS: tuple[str, ...] = (
    "MiniProgramEnv/Windows",
    "WindowsWechat",
    "WMPF",
    "MicroMessenger",
)

# 默认 URL 包含关键字（命中其中任意一个）。
DEFAULT_URL_INCLUDE: tuple[str, ...] = (
    ".m3u8",
    "/play.do?callback=",
    "hp4",
    "v.f",
    "/video/",
)

# 默认 URL 排除关键字（命中其中任意一个则丢弃）。
DEFAULT_URL_EXCLUDE: tuple[str, ...] = (
    ".ts",
    ".m4s",
    ".png",
    ".jpg",
)

# 默认响应体关键字（命中其中任意一个视为可能含真实地址）。
DEFAULT_BODY_KEYWORDS: tuple[str, ...] = (
    "mp4",
    "m3u8",
    "v_url",
    "mp3",
    "flv",
)

# 允许提取媒体地址的 JSON 字段名（大小写与下划线不敏感后比较）。
MEDIA_FIELD_KEYS: frozenset[str] = frozenset(
    {
        "fileurl",
        "videourl",
        "url",
        "playurl",
        "vurl",
        "mediaurl",
        "downloadurl",
        "src",
    }
)

# 媒体直链扩展名，用于判断一个 URL 是否就是最终媒体文件。
MEDIA_EXTENSIONS: tuple[str, ...] = (
    ".mp4",
    ".m3u8",
    ".flv",
    ".mp3",
    ".m4a",
    ".webm",
)

_URL_RE = re.compile(r"https?://[^\s\"'<>\\，。；）]+", re.IGNORECASE)
_MEDIA_EXT_RE = re.compile(r"\.(mp4|m3u8|flv|mp3|m4a|webm)(\?|$)", re.IGNORECASE)

# JSONP 包裹：callback({...}) / jso123({...}) / callback && callback({...})
_JSONP_RE = re.compile(
    r"^\s*(?:[\w$.]+\s*&&\s*)?[\w$.]+\s*\(\s*(.*)\s*\)\s*;?\s*$",
    re.DOTALL,
)
# HLS 分片扩展名：分片必须交给 m3u8 合并流程，不能当作完整视频下载。
_SEGMENT_EXT_RE = re.compile(r"\.(ts|m4s)(\?|$)", re.IGNORECASE)


def get_header(headers: Mapping[str, Any] | None, name: str) -> str:
    """大小写不敏感地读取请求头。

    Args:
        headers: 请求头映射，允许为 None。
        name: 头字段名。

    Returns:
        头字段值；不存在时返回空字符串。
    """
    if not headers:
        return ""
    target = name.lower()
    for key, value in headers.items():
        if str(key).lower() == target:
            return str(value) if value is not None else ""
    return ""


def is_wechat_ua(headers: Mapping[str, Any] | None) -> bool:
    """判断请求是否来自微信 Windows 客户端 / 小程序环境。

    Args:
        headers: HTTP 请求头映射。

    Returns:
        命中任一微信特征返回 True，否则返回 False。
    """
    ua = get_header(headers, "User-Agent").lower()
    if not ua:
        return False
    return any(token.lower() in ua for token in WECHAT_UA_TOKENS)


def url_hit(
    url: str,
    include: Iterable[str] = DEFAULT_URL_INCLUDE,
    exclude: Iterable[str] = DEFAULT_URL_EXCLUDE,
) -> bool:
    """判断 URL 是否符合抓包过滤规则。

    规则：命中 exclude 中任一项则丢弃；include 非空时必须命中其中一项，
    include 为空时视为不做包含限制。

    Args:
        url: 待判断的 URL。
        include: 包含关键字集合。
        exclude: 排除关键字集合。

    Returns:
        URL 是否命中。
    """
    if not url:
        return False
    low = url.lower()
    if any(str(word).lower() in low for word in exclude if str(word)):
        return False
    include_words = [str(word) for word in include if str(word)]
    if not include_words:
        return True
    return any(word.lower() in low for word in include_words)


def body_hit(text: str, keywords: Iterable[str] = DEFAULT_BODY_KEYWORDS) -> bool:
    """判断响应体文本是否含有媒体地址线索。

    Args:
        text: 响应体文本。
        keywords: 关键字集合。

    Returns:
        命中任一关键字返回 True。
    """
    if not text:
        return False
    low = text.lower()
    return any(str(word).lower() in low for word in keywords if str(word))


def _normalize_key(key: Any) -> str:
    """将 JSON 字段名规范化为纯小写字母数字形式。"""
    return re.sub(r"[^a-z0-9]", "", str(key).lower())


def _strip_jsonp(text: str) -> str:
    """剥离 JSONP 外层函数调用，返回内部 JSON 文本。

    支持 ``callback({...})``、``jso123({...})`` 以及
    ``callback && callback({...})`` 三种真实接口形态；非 JSONP 文本原样返回。
    """
    stripped = (text or "").strip()
    if not stripped:
        return stripped
    match = _JSONP_RE.match(stripped)
    if match:
        return match.group(1).strip()
    return stripped


def _is_segment_url(url: str) -> bool:
    """判断是否为 HLS 分片地址（.ts / .m4s）。"""
    path = (url or "").split("?", 1)[0].split("#", 1)[0]
    return bool(_SEGMENT_EXT_RE.search(path))


def _walk_json(obj: Any, out: list[str]) -> None:
    """递归遍历 JSON 对象，收集媒体地址字段值。"""
    if isinstance(obj, dict):
        for key, value in obj.items():
            normalized = _normalize_key(key)
            if normalized in MEDIA_FIELD_KEYS:
                if isinstance(value, str):
                    out.append(value)
                elif isinstance(value, (list, tuple)):
                    out.extend(item for item in value if isinstance(item, str))
            _walk_json(value, out)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _walk_json(item, out)
    elif isinstance(obj, str):
        stripped = obj.strip()
        # 有些接口把 JSON 再序列化成字符串，尝试二次解析。
        if stripped.startswith(("{", "[")):
            try:
                _walk_json(json.loads(stripped), out)
            except (ValueError, TypeError):
                pass


def extract_media_urls(text: str) -> list[str]:
    """从响应文本中提取真实媒体地址。

    先剥离可能的 JSONP 外层函数调用，再按 JSON 解析并递归查找
    fileUrl / video_url / url / play_url / v_url 等字段；若解析失败或结果为空，
    再用正则扫描文本中的 http(s) 媒体直链。

    结果去重且保持出现顺序，仅保留 http(s) 协议地址；
    ``.ts`` / ``.m4s`` 分片地址会被主动排除，交给 m3u8 合并流程处理，
    不作为完整视频下载项返回。

    Args:
        text: 响应体文本，可为纯 JSON 或 JSONP 包裹形式。

    Returns:
        媒体地址列表。
    """
    if not text:
        return []

    payload = _strip_jsonp(text)
    found: list[str] = []
    try:
        parsed = json.loads(payload)
        _walk_json(parsed, found)
    except (ValueError, TypeError):
        pass

    # 正则兜底：文本中直接出现的带媒体扩展名的直链。
    for candidate in _URL_RE.findall(payload):
        cleaned = candidate.rstrip(".,;)】】\"'")
        if _MEDIA_EXT_RE.search(cleaned):
            found.append(cleaned)

    result: list[str] = []
    seen: set[str] = set()
    for raw in found:
        if not isinstance(raw, str):
            continue
        value = raw.strip()
        lowered = value.lower()
        if not lowered.startswith(("http://", "https://")):
            continue
        if _is_segment_url(value):
            continue
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def looks_like_media_url(url: str) -> bool:
    """判断 URL 是否看起来就是最终的媒体文件直链。"""
    if not url:
        return False
    path = url.split("?", 1)[0].split("#", 1)[0].lower()
    return path.endswith(MEDIA_EXTENSIONS)


def guess_ext(url: str, content_type: str = "") -> str:
    """根据 URL 路径或 Content-Type 推断文件扩展名。

    Args:
        url: 媒体地址。
        content_type: HTTP 响应头 Content-Type，可为空。

    Returns:
        带前导点的扩展名，例如 ``.mp4``。无法确定时返回 ``.mp4``。
    """
    ct = (content_type or "").lower()
    path = (url or "").split("?", 1)[0].split("#", 1)[0]
    match = re.search(r"\.([a-z0-9]{1,5})$", path, re.IGNORECASE)
    if match:
        ext = "." + match.group(1).lower()
        if ext in {".mp4", ".m3u8", ".flv", ".mp3", ".m4a", ".webm", ".ts", ".m4s"}:
            return ".mp4" if ext in {".ts", ".m4s"} else ext

    if "mpegurl" in ct or "m3u8" in ct:
        return ".m3u8"
    if "audio/mpeg" in ct or "mp3" in ct:
        return ".mp3"
    if "x-flv" in ct or "video/flv" in ct or "flv" in ct:
        return ".flv"
    if "video/mp4" in ct or "mp4" in ct:
        return ".mp4"
    return ".mp4"
