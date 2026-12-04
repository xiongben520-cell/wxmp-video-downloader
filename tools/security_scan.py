#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""安全审查门禁脚本：git push 前置检查（用户硬性要求）。

用法：
    python tools/security_scan.py --root . --report security_report.json
    python tools/security_scan.py --root . --staged          # 仅扫 git 暂存区（门禁推荐）

退出码：0=无 FAIL（可 push，WARN 需人工清单确认）；1=存在 FAIL（禁止 push）；2=内部错误。

设计依据：ARCH_DESIGN_direct_parse.md §5。所有命中片段强制脱敏为 ***MASKED***，
报告本身不得泄露凭据。白名单：源码行内注释 `# security-allow: <TAG>` 可将命中降级。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# ---------------- 扫描规则定义 ----------------  # security-allow: PATTERN_DEFINITIONS
# (id, severity, 正则, 说明)  # security-allow: PATTERN_DEFINITIONS
PATTERNS = [  # security-allow: PATTERN_DEFINITIONS
    ("AK_LEAK", "BLOCKER",
     re.compile(r"LTAI[0-9A-Za-z]{12,}|AKIA[0-9A-Z]{16}|ALIYUN_AK_(ID|SECRET)\s*=\s*\S+"),
     "云厂商 AccessKey 泄露"),
    ("COOKIE_LEAK", "BLOCKER",
     re.compile(r"hy_user=|hy_token=|Cookie:\s*\S{32,}|sessionid=\S{16,}"),  # security-allow: PATTERN_DEFINITIONS
     "登录态 Cookie 泄露"),
    ("PRIVATE_KEY", "BLOCKER",
     re.compile(r"BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY|\.p12|\.pfx"),  # security-allow: PATTERN_DEFINITIONS
     "私钥/证书文件引用"),
    ("DEBUG_BACKDOOR", "HIGH",
     re.compile(r"app\.run\([^)]*debug\s*=\s*True|verify\s*=\s*False\b"),  # security-allow: PATTERN_DEFINITIONS
     "调试后门/关闭证书校验"),
    ("DANGEROUS_CODE", "HIGH",
     # (?<![.\w]) 排除 Qt 的 obj.exec()/obj.eval() 等成员调用，只匹配内置函数裸调用
     re.compile(r"(?<![.\w])eval\(|(?<![.\w])exec\(|os\.system\(|shell\s*=\s*True|pickle\.loads\(|(?<![.\w])__import__\("),  # security-allow: PATTERN_DEFINITIONS
     "危险代码模式"),
]

# 敏感文件名：被 git 跟踪即 BLOCKER
SENSITIVE_FILES = {".env", "auth.json", "security_report.json"}
SENSITIVE_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".secrets")  # security-allow: PATTERN_DEFINITIONS

# 依赖冲突检查：同一 requirements 文件不得同时出现
CONFLICT_PAIRS = [("mitmproxy", ("wx-downloader", "httpx>=0.2"))]

# requirements 中禁止同文件共存的包（h11 冲突根因）
REQ_FORBIDDEN_PAIRS = [
    ("mitmproxy", "wx-downloader"),
]

WHITELIST_TAG = "security-allow"


def _iter_target_files(root: Path, staged: bool):
    """返回 (相对路径, 内容) 迭代器。staged 模式只扫 git 暂存区。"""
    if staged:
        out = subprocess.run(
            ["git", "-C", str(root), "diff", "--cached", "--name-only", "-z"],
            capture_output=True, text=True, check=True,
        )
        names = [n for n in out.stdout.split("\0") if n]
    else:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"], capture_output=True, text=True, check=True
        )
        names = [n for n in out.stdout.split("\0") if n]
    for name in names:
        p = root / name
        if not p.is_file():
            continue
        try:
            yield name, p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue


def _line_has_whitelist(line: str) -> bool:
    return WHITELIST_TAG in line


def _check_patterns(files, checks):
    for cid, severity, regex, reason in PATTERNS:
        entry = {"id": cid, "severity": severity, "status": "PASS", "findings": []}
        for name, content in files:
            # .gitignore 本身是"敏感文件不入库"的声明清单，文件名模式不是泄露
            if name.lower().endswith(".gitignore") and cid in ("PRIVATE_KEY", "COOKIE_LEAK"):
                continue
            # 文档(.md)里的模式是"扫描项说明文字"而非可执行泄露；AK 真值除外（保留全扫）
            if name.lower().endswith(".md") and cid != "AK_LEAK":
                continue
            for lineno, line in enumerate(content.splitlines(), 1):
                if regex.search(line):
                    whitelisted = _line_has_whitelist(line)
                    entry["findings"].append({
                        "file": name, "line": lineno,
                        "snippet": "***MASKED***",
                        "reason": reason,
                        "whitelisted": whitelisted,
                    })
        hard = [f for f in entry["findings"] if not f["whitelisted"]]
        if hard:
            entry["status"] = "FAIL" if severity == "BLOCKER" else "WARN"
        elif entry["findings"]:
            entry["status"] = "WARN"
        checks.append(entry)


def _check_sensitive_tracked(root: Path, staged: bool, checks):
    entry = {"id": "SENSITIVE_TRACKED", "severity": "BLOCKER", "status": "PASS", "findings": []}
    if staged:
        out = subprocess.run(
            ["git", "-C", str(root), "diff", "--cached", "--name-only", "-z"],
            capture_output=True, text=True, check=True,
        )
        names = out.stdout.split("\0")
    else:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"], capture_output=True, text=True, check=True
        )
        names = out.stdout.split("\0")
    for name in names:
        low = name.lower()
        base = low.rsplit("/", 1)[-1]
        if base in SENSITIVE_FILES or low.endswith(SENSITIVE_SUFFIXES) or "/.secrets/" in low:
            entry["findings"].append({"file": name, "line": 0, "snippet": "***MASKED***",
                                      "reason": "敏感文件被 git 跟踪", "whitelisted": False})
    if entry["findings"]:
        entry["status"] = "FAIL"
    checks.append(entry)


def _check_dependency_conflicts(root: Path, checks):
    entry = {"id": "DEPENDENCY_CONFLICT", "severity": "BLOCKER", "status": "PASS", "findings": []}
    for req in root.rglob("requirements*.txt"):
        # 只看有效安装行（剥离 # 注释），注释里的说明文字不算依赖声明
        lines = [
            ln.strip() for ln in req.read_text(encoding="utf-8", errors="replace").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        text = "\n".join(lines).lower()
        has_mitm = "mitmproxy" in text
        has_wx = "wx-downloader" in text
        if has_mitm and has_wx:
            entry["findings"].append({
                "file": str(req.relative_to(root)), "line": 0, "snippet": "***MASKED***",
                "reason": "mitmproxy(h11<=0.14) 与 wx-downloader(httpx 需 h11>=0.16) 不可同文件安装",
                "whitelisted": False,
            })
    if entry["findings"]:
        entry["status"] = "FAIL"
    checks.append(entry)


def _check_domain_whitelist(root: Path, checks):
    entry = {"id": "DOMAIN_WHITELIST", "severity": "HIGH", "status": "PASS", "findings": []}
    web = root / "cloud" / "web_app.py"
    if web.is_file():
        text = web.read_text(encoding="utf-8", errors="replace")
        # 白名单不能出现通配全部
        if re.search(r"BASE_ALLOWED_DOMAINS\s*=\s*\{\s*\}", text) or '"*"' in text.split("MAX_DOWNLOAD")[0]:
            entry["findings"].append({"file": "cloud/web_app.py", "line": 0,
                                      "snippet": "***MASKED***",
                                      "reason": "域名白名单被清空或通配", "whitelisted": False})
        if "_domain_allowed" not in text:
            entry["findings"].append({"file": "cloud/web_app.py", "line": 0,
                                      "snippet": "***MASKED***",
                                      "reason": "/api/download 缺域名校验", "whitelisted": False})
    if entry["findings"]:
        entry["status"] = "FAIL"
    checks.append(entry)


def _check_upload_bound(root: Path, checks):
    entry = {"id": "UPLOAD_BOUND", "severity": "HIGH", "status": "PASS", "findings": []}
    web = root / "cloud" / "web_app.py"
    if web.is_file():
        text = web.read_text(encoding="utf-8", errors="replace")
        if "MAX_DOWNLOAD_BYTES" not in text or "MAX_CONTENT_LENGTH" not in text:
            entry["findings"].append({"file": "cloud/web_app.py", "line": 0,
                                      "snippet": "***MASKED***",
                                      "reason": "缺少大小上限", "whitelisted": False})
    if entry["findings"]:
        entry["status"] = "FAIL"
    checks.append(entry)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="安全审查门禁脚本")
    ap.add_argument("--root", default=".", help="仓库根目录")
    ap.add_argument("--staged", action="store_true", help="仅扫 git 暂存区")
    ap.add_argument("--report", default="", help="报告输出 JSON 路径（不入 git）")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    if not (root / ".git").exists():
        print(json.dumps({"error": f"{root} 不是 git 仓库"}, ensure_ascii=False))
        return 2

    checks = []
    try:
        files = list(_iter_target_files(root, args.staged))
        _check_patterns(files, checks)
        _check_sensitive_tracked(root, args.staged, checks)
        _check_dependency_conflicts(root, checks)
        _check_domain_whitelist(root, checks)
        _check_upload_bound(root, checks)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"error": repr(exc)}, ensure_ascii=False))
        return 2

    failed = sum(1 for c in checks if c["status"] == "FAIL")
    warned = sum(1 for c in checks if c["status"] == "WARN")
    whitelist_hits = sum(
        1 for c in checks for f in c["findings"] if f.get("whitelisted")
    )
    verdict = "PASS" if failed == 0 else "FAIL"
    report = {
        "scanned_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "root": str(root),
        "mode": "staged" if args.staged else "all",
        "summary": {
            "total": len(checks), "passed": len(checks) - failed - warned,
            "failed": failed, "warnings": warned, "verdict": verdict,
        },
        "checks": checks,
        "whitelist_hits": whitelist_hits,
        "exit_code": 0 if failed == 0 else 1,
    }
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        Path(args.report).write_text(rendered, encoding="utf-8")
    print(rendered)
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
