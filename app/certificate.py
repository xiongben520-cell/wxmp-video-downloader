"""证书管理：定位/生成 mitmproxy CA，安装/卸载 Windows 根证书。

所有操作返回结构化结果 CertResult，字段说明：
    ok       命令/操作本身是否成功；
    message  人类可读的结果或失败原因；
    path     相关证书文件路径；
    installed 证书是否已安装到系统根存储。

注意：安装根证书后本机会信任该 CA 签发的全部证书，存在安全风险，
必须提供卸载能力并在文档中显著提示。
"""

from __future__ import annotations

import hashlib
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CA_DIR: Path = Path.home() / ".mitmproxy"
CA_CER: Path = CA_DIR / "mitmproxy-ca-cert.cer"
CA_PEM: Path = CA_DIR / "mitmproxy-ca-cert.pem"
# mitmproxy 10 把私钥与证书合并保存在 mitmproxy-ca.pem，而非单独的 -key.pem。
CA_BUNDLE: Path = CA_DIR / "mitmproxy-ca.pem"


@dataclass
class CertResult:
    """证书操作的结构化返回结果。"""

    ok: bool
    message: str
    path: str = ""
    installed: bool = False


def _run_certutil(args: list[str]) -> CertResult:
    """调用 certutil 并返回结构化结果。"""
    try:
        completed = subprocess.run(
            ["certutil", *args],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except FileNotFoundError:
        return CertResult(False, "未找到 certutil.exe，请在 Windows 环境使用本功能。")
    except subprocess.TimeoutExpired:
        return CertResult(False, "certutil 执行超时（60 秒）。")
    except OSError as exc:
        return CertResult(False, f"certutil 启动失败: {exc}")

    output = ((completed.stdout or "") + "\n" + (completed.stderr or "")).strip()
    return CertResult(completed.returncode == 0, output[:4000])


def _load_der(data: bytes) -> bytes:
    """把 PEM 或 DER 格式的证书内容统一转换为 DER。"""
    if data.lstrip().startswith(b"-----BEGIN"):
        try:
            from cryptography import x509
            from cryptography.hazmat.primitives.serialization import Encoding

            cert = x509.load_pem_x509_certificate(data)
            return cert.public_bytes(Encoding.DER)
        except Exception:
            return data
    return data


def _sha1_spaced(cer_path: Path) -> str:
    """计算证书的 SHA1 指纹并格式化为 certutil 输出样式。"""
    digest = hashlib.sha1(_load_der(cer_path.read_bytes())).hexdigest().upper()
    return " ".join(digest[index : index + 2] for index in range(0, len(digest), 2))


def _serial_hex(cer_path: Path) -> str:
    """读取证书序列号并格式化为 certutil 可识别的十六进制字符串。"""
    try:
        from cryptography import x509

        data = cer_path.read_bytes()
        if data.lstrip().startswith(b"-----BEGIN"):
            cert = x509.load_pem_x509_certificate(data)
        else:
            cert = x509.load_der_x509_certificate(data)
        serial = format(cert.serial_number, "x").upper()
        if len(serial) % 2:
            serial = "0" + serial
        return serial
    except Exception as exc:
        raise RuntimeError(f"无法读取证书序列号: {exc}") from exc


def ensure_ca() -> CertResult:
    """确保 mitmproxy CA 证书文件存在，必要时主动生成。

    Returns:
        CertResult：成功时 path 指向 ``mitmproxy-ca-cert.cer``。
    """
    if CA_CER.exists() and CA_PEM.exists():
        return CertResult(True, f"CA 证书已存在: {CA_CER}", str(CA_CER))

    try:
        CA_DIR.mkdir(parents=True, exist_ok=True)
        from mitmproxy import certs

        # from_store 在文件缺失时会自动生成默认 CA（pem + key）。
        certs.CertStore.from_store(str(CA_DIR), "mitmproxy", 2048)
    except Exception as exc:
        return CertResult(
            False,
            f"生成 CA 失败: {exc}。请先执行一次监测或手动运行 mitmdump 生成证书。",
        )

    if not CA_PEM.exists():
        return CertResult(False, "mitmproxy 未生成 CA 证书文件。")

    # 部分 mitmproxy 版本不生成 Windows 用的 .cer，这里用 cryptography 转换。
    if not CA_CER.exists():
        try:
            from cryptography import x509
            from cryptography.hazmat.primitives.serialization import Encoding

            cert = x509.load_pem_x509_certificate(CA_PEM.read_bytes())
            CA_CER.write_bytes(cert.public_bytes(Encoding.DER))
        except Exception as exc:
            return CertResult(False, f"生成 Windows .cer 证书失败: {exc}")

    return CertResult(True, f"CA 证书已生成: {CA_CER}", str(CA_CER))


def is_installed() -> CertResult:
    """检查 CA 证书是否已安装到 Windows 根证书存储。"""
    if not CA_CER.exists():
        return CertResult(False, "未找到 CA 证书文件，无法检查安装状态。")

    result = _run_certutil(["-store", "ROOT"])
    if not result.ok:
        return CertResult(False, f"查询根证书存储失败: {result.message}")

    try:
        fingerprint = _sha1_spaced(CA_CER)
    except Exception as exc:
        return CertResult(False, f"计算证书指纹失败: {exc}")

    installed = fingerprint in result.message.upper()
    text = "CA 证书已安装。" if installed else "CA 证书尚未安装。"
    return CertResult(True, text, str(CA_CER), installed)


def install() -> CertResult:
    """把 CA 证书安装到 Windows 根证书存储（需管理员权限）。"""
    ensured = ensure_ca()
    if not ensured.ok:
        return ensured

    current = is_installed()
    if current.ok and current.installed:
        return CertResult(True, "CA 证书已存在，无需重复安装。", str(CA_CER), True)

    result = _run_certutil(["-addstore", "-f", "ROOT", str(CA_CER)])
    if not result.ok:
        return CertResult(False, f"安装证书失败: {result.message}", str(CA_CER))

    return CertResult(True, "CA 证书安装成功。", str(CA_CER), True)


def uninstall() -> CertResult:
    """从 Windows 根证书存储卸载 CA 证书（需管理员权限）。"""
    if not CA_CER.exists():
        return CertResult(False, "未找到 CA 证书文件，无法卸载。")

    try:
        serial = _serial_hex(CA_CER)
    except RuntimeError as exc:
        return CertResult(False, str(exc))

    result = _run_certutil(["-delstore", "ROOT", serial])
    if not result.ok:
        return CertResult(False, f"卸载证书失败: {result.message}", str(CA_CER))

    return CertResult(True, f"CA 证书已卸载（序列号 {serial}）。", str(CA_CER), False)


def certificate_info() -> dict[str, Any]:
    """返回证书相关路径信息，供设置界面展示。"""
    return {
        "ca_dir": str(CA_DIR),
        "cer": str(CA_CER),
        "pem": str(CA_PEM),
        "bundle": str(CA_BUNDLE),
    }
