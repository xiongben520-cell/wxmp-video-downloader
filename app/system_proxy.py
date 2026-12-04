"""Windows 系统代理管理。

通过注册表 HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings
设置 ProxyEnable / ProxyServer，并调用 wininet.dll!InternetSetOptionW 通知系统刷新。
启用前保存原值，退出时通过 restore() 还原。

所有操作返回结构化结果 ProxyResult；在非 Windows 平台返回明确失败原因，
保证模块可被安全导入和单元测试。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
INTERNET_OPTION_SETTINGS_CHANGED = 39
INTERNET_OPTION_REFRESH = 37

_saved_original: bool = False
_saved_enable: int = 0
_saved_server: str = ""


@dataclass
class ProxyResult:
    """代理操作的结构化返回结果。"""

    ok: bool
    message: str


def _get_winreg() -> Any:
    """导入 winreg 模块；不可用时返回 None。"""
    try:
        import winreg
    except ImportError:
        return None
    return winreg


def _open_key(writable: bool = False) -> Any:
    """按读写需求打开注册表键。"""
    winreg = _get_winreg()
    if winreg is None:
        raise RuntimeError("当前平台不支持 Windows 注册表操作。")
    access = winreg.KEY_READ
    if writable:
        access |= winreg.KEY_WRITE
    return winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, access)


def _read_value(name: str, default: Any) -> Any:
    """读取注册表值，缺失时返回默认值。"""
    winreg = _get_winreg()
    key = _open_key(False)
    try:
        value, _ = winreg.QueryValueEx(key, name)
        return value
    except FileNotFoundError:
        return default
    finally:
        key.Close()


def _write_value(name: str, value: Any, value_type: int) -> None:
    """写入注册表值。"""
    winreg = _get_winreg()
    key = _open_key(True)
    try:
        winreg.SetValueEx(key, name, 0, value_type, value)
    finally:
        key.Close()


def _notify_system() -> bool:
    """通知系统代理设置已变更。"""
    try:
        import ctypes

        wininet = ctypes.windll.wininet
        wininet.InternetSetOptionW(0, INTERNET_OPTION_SETTINGS_CHANGED, 0, 0)
        wininet.InternetSetOptionW(0, INTERNET_OPTION_REFRESH, 0, 0)
        return True
    except Exception:
        return False


def _save_original() -> None:
    """保存启用代理之前的注册表原值，只保存一次。"""
    global _saved_original, _saved_enable, _saved_server
    if _saved_original:
        return
    winreg = _get_winreg()
    if winreg is None:
        raise RuntimeError("当前平台不支持 Windows 注册表操作。")
    _saved_enable = int(_read_value("ProxyEnable", 0))
    _saved_server = str(_read_value("ProxyServer", ""))
    _saved_original = True


def enable(port: int) -> ProxyResult:
    """启用系统代理并指向本地抓包端口。"""
    try:
        _save_original()
        winreg = _get_winreg()
        _write_value("ProxyEnable", 1, winreg.REG_DWORD)
        _write_value("ProxyServer", f"127.0.0.1:{int(port)}", winreg.REG_SZ)
        notified = _notify_system()
        suffix = "" if notified else "（系统刷新通知失败，可能需要重启应用）"
        return ProxyResult(True, f"系统代理已启用: 127.0.0.1:{int(port)}{suffix}")
    except Exception as exc:
        return ProxyResult(False, f"启用系统代理失败: {exc}")


def disable() -> ProxyResult:
    """临时关闭系统代理（保留代理地址原值）。"""
    try:
        winreg = _get_winreg()
        _write_value("ProxyEnable", 0, winreg.REG_DWORD)
        _notify_system()
        return ProxyResult(True, "系统代理已关闭。")
    except Exception as exc:
        return ProxyResult(False, f"关闭系统代理失败: {exc}")


def restore() -> ProxyResult:
    """还原到启用代理之前的注册表状态。"""
    try:
        winreg = _get_winreg()
        if not _saved_original:
            # 未启用过代理，无需改动，仅做一次刷新通知。
            _notify_system()
            return ProxyResult(True, "代理未被本程序修改，无需还原。")
        _write_value("ProxyEnable", int(_saved_enable), winreg.REG_DWORD)
        _write_value("ProxyServer", _saved_server, winreg.REG_SZ)
        _notify_system()
        return ProxyResult(
            True,
            f"系统代理已还原: ProxyEnable={_saved_enable}, ProxyServer={_saved_server or '(空)'}",
        )
    except Exception as exc:
        return ProxyResult(False, f"还原系统代理失败: {exc}")


def current() -> dict[str, Any]:
    """读取当前代理设置，供界面显示。"""
    try:
        return {
            "proxy_enable": int(_read_value("ProxyEnable", 0)),
            "proxy_server": str(_read_value("ProxyServer", "")),
        }
    except Exception as exc:
        return {"proxy_enable": 0, "proxy_server": "", "error": str(exc)}
