# -*- coding: utf-8 -*-
"""抓包子进程入口（wxmp-sniffer.exe）：mitmproxy MITM + JSON lines stdout。

与主 exe 依赖隔离：本进程只装 mitmproxy（h11<=0.14），不 import PySide6；
识别逻辑复用 app/rules.py 纯函数（标准库实现，无 Qt）。

用法（由主进程 Popen 调用，不建议手动跑）：
    sniffer_cli.py --port 9898 --include "a,b" --exclude "c,d" --body "e,f"

stdout 每行一个 JSON 事件：{"kind","url","source","time","media_urls"}；
错误写 stderr。停止由主进程 terminate 进程实现。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime

from app.rules import (
    is_wechat_ua,
    url_hit,
    body_hit,
    extract_media_urls,
)

# mitmproxy 延迟导入：--help 等场景无需加载


def _split(text: str) -> list[str]:
    return [t.strip() for t in (text or "").split(",") if t.strip()]


def build_addon(args):
    """构造 mitmproxy addon（识别逻辑与桌面 SnifferThread 保持一致）。"""
    include = _split(args.include)
    exclude = _split(args.exclude)
    body_kw = _split(args.body)

    class CliAddon:
        """捕获事件并写 stdout（JSON lines）。"""

        def request(self, flow):
            ua = flow.request.headers.get("User-Agent", "")
            if not is_wechat_ua({"User-Agent": ua}):
                return
            url = flow.request.pretty_url
            if not url_hit(url, include, exclude):
                return
            if "m3u8" in url:
                kind = "m3u8"
            elif any(x in url for x in (".mp4", "mp4")):
                kind = "mp4"
            else:
                kind = "media"
            self._emit(kind, url, [])

        def response(self, flow):
            ua = flow.request.headers.get("User-Agent", "")
            if not is_wechat_ua({"User-Agent": ua}):
                return
            content_type = flow.response.headers.get("Content-Type", "")
            text = ""
            if "json" in content_type or "javascript" in content_type or "text" in content_type:
                try:
                    text = flow.response.get_text(strict=False) or ""
                except Exception:  # noqa: BLE001
                    return
            if not body_hit(text):
                return
            media = extract_media_urls(text)
            if media:
                url = media[0]
                kind = "m3u8" if ".m3u8" in url else "media"
                self._emit(kind, url, media)

        def _emit(self, kind, url, media_urls):
            event = {
                "kind": kind,
                "url": url,
                "source": "sniffer-cli",
                "time": datetime.now().isoformat(timespec="seconds"),
                "media_urls": media_urls,
            }
            sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")
            sys.stdout.flush()

    return CliAddon()


async def _run(args) -> None:
    from mitmproxy import options as mopt
    from mitmproxy.tools.dump import DumpMaster

    addon = build_addon(args)
    opts = mopt.Options(listen_host="127.0.0.1", listen_port=args.port)
    master = DumpMaster(opts, with_termlog=False, with_dumper=False)
    master.addons.add(addon)
    try:
        await master.run()
    except KeyboardInterrupt:
        pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="wxmp 抓包子进程")
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--include", default="")
    ap.add_argument("--exclude", default="")
    ap.add_argument("--body", default="")
    args = ap.parse_args(argv)
    try:
        asyncio.run(_run(args))
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"sniffer error: {exc!r}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
