@echo off
chcp 65001 >nul
title 微信小程序视频下载器

rem 检测管理员权限，不足则通过 UAC 提权后重新以管理员身份运行本脚本
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo 正在请求管理员权限（安装根证书与修改系统代理需要管理员权限）...
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b 1
)

cd /d "%~dp0"

where python >nul 2>&1
if %errorlevel% neq 0 (
    echo 未找到 python，请先安装 Python 3.11 或以上版本并加入 PATH。
    pause
    exit /b 1
)

echo 正在启动微信小程序视频下载器...
python main.py
set EXITCODE=%errorlevel%
if not "%EXITCODE%"=="0" (
    echo.
    echo 程序退出码: %EXITCODE%
    pause
)
exit /b %EXITCODE%
