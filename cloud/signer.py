"""云端签名模块：从逆向脚本提取的魔改 MD5 + 请求签名。

来源：小程序 wx190fd86261c66fe7 的 utils/encrypt.js 与 utils/request.js。
该 MD5 的初始向量被改写（非标准 MD5），逐字复刻已与原始 JS 验证一致。

本模块自包含，不依赖 <LOCAL_PATH_REDACTED> 下的逆向脚本，便于部署到 ECS。
"""

from __future__ import annotations

import time
import urllib.parse

APPID = "wx190fd86261c66fe7"
SECRET_KEY = "5ZKU5ZKU5piv5aSn5biF5q+U"
BASE = "https://v3.analysis.v1.20kaka.cn/api/xcx/"

_IV = (0x378E1C00, 0x4E54B800, 0x61800000, 0x67260000)
_S = [7, 12, 17, 22] * 4 + [5, 9, 14, 20] * 4 + [4, 11, 16, 23] * 4 + [6, 10, 15, 21] * 4
_K = [v & 0xFFFFFFFF for v in [
    -680876936, -389564586, 606105819, -1044525330, -176418897, 1200080426,
    -1473231341, -45705983, 1770035416, -1958414417, -42063, -1990404162,
    1804603682, -40341101, -1502002290, 1236535329, -165796510, -1069501632,
    643717713, -373897302, -701558691, 38016083, -660478335, -405537848,
    568446438, -1019803690, -187363961, 1163531501, -1444681467, -51403784,
    1735328473, -1926607734, -378558, -2022574463, 1839030562, -35309556,
    -1530992060, 1272893353, -155497632, -1094730640, 681279174, -358537222,
    -722521979, 76029189, -640364487, -421815835, 530742520, -995338651,
    -198630844, 1126891415, -1416354905, -57434055, 1700485571, -1894986606,
    -1051523, -2054922799, 1873313359, -30611744, -1560198380, 1309151649,
    -145523070, -1120210379, 718787259, -343485551,
]]
_MASK = 0xFFFFFFFF


def _lrot(x: int, n: int) -> int:
    x &= _MASK
    return ((x << n) | (x >> (32 - n))) & _MASK


def _fn_for(step: int):
    if step < 16:
        return (_F, step)
    if step < 32:
        return (_G, (5 * step + 1) % 16)
    if step < 48:
        return (_H, (3 * step + 5) % 16)
    return (_I, (7 * step) % 16)


def _F(x, y, z): return (x & y) | (~x & z)
def _G(x, y, z): return (x & z) | (y & ~z)
def _H(x, y, z): return x ^ y ^ z
def _I(x, y, z): return y ^ (x | ~z)


def modified_md5(text: str) -> str:
    """逐字复刻小程序 encrypt.js 的魔改 MD5（含独特的变量轮换顺序）。"""
    data = text.encode("utf-8")
    bitlen = len(data) * 8
    padded = bytearray(data) + b"\x80"
    while len(padded) % 64 != 56:
        padded.append(0)
    padded += bitlen.to_bytes(8, "little")
    f, a, i, h = _IV
    for off in range(0, len(padded), 64):
        M = [int.from_bytes(padded[off + 4 * j:off + 4 * j + 4], "little") for j in range(16)]
        df, da, di, dh = f, a, i, h
        for step in range(64):
            fn, g = _fn_for(step)
            if step % 4 == 0:
                f = (_lrot((f + fn(a, i, h) + M[g] + _K[step]) & _MASK, _S[step]) + a) & _MASK
            elif step % 4 == 1:
                h = (_lrot((h + fn(f, a, i) + M[g] + _K[step]) & _MASK, _S[step]) + f) & _MASK
            elif step % 4 == 2:
                i = (_lrot((i + fn(h, f, a) + M[g] + _K[step]) & _MASK, _S[step]) + h) & _MASK
            else:
                a = (_lrot((a + fn(i, h, f) + M[g] + _K[step]) & _MASK, _S[step]) + i) & _MASK
        f = (f + df) & _MASK; a = (a + da) & _MASK
        i = (i + di) & _MASK; h = (h + dh) & _MASK
    return "".join("%02x" % b for w in (f, a, i, h) for b in w.to_bytes(4, "little"))


def uri_encode(s: str) -> str:
    """等价 JS encodeURIComponent：保留 A-Za-z0-9-_.!~*'()"""
    return urllib.parse.quote(str(s), safe="-_.!~*'()")


def build(
    endpoint: str,
    data: dict,
    ts: int | None = None,
    appid: str = APPID,
    platform: str = "devtools",
    version: str = "1.0.0",
):
    """构造请求 URL、headers、body、签名串。"""
    common = {"version": version, "ts": ts if ts is not None else int(time.time()),
              "appid": appid, "platform": platform}
    h = dict(common)
    h.update(data)
    if "url" in h:
        h["url"] = uri_encode(h["url"])
    raw = "&".join("%s=%s" % (k, h[k]) for k in sorted(h.keys())) + "&key=" + SECRET_KEY
    sign = modified_md5(raw)
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "version": common["version"], "ts": str(common["ts"]),
        "appid": appid, "platform": platform, "sign": sign,
    }
    body = urllib.parse.urlencode(data).encode("utf-8")
    return BASE + endpoint, headers, body, raw, sign
