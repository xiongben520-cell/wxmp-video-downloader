@echo off
chcp 65001 >nul
REM 一键构建 Windows exe（onedir）并打包为 zip。
REM 要求：Python 3.11/3.12 已安装并在 PATH 中。

setlocal
cd /d "%~dp0"

echo [1/4] 创建虚拟环境 .venv ...
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 goto :fail
)

echo [2/4] 安装依赖 ...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" -m pip install "pyinstaller>=6,<7"
if errorlevel 1 goto :fail

echo [3/4] PyInstaller 打包 ...
".venv\Scripts\python.exe" -m PyInstaller wxmp-video-downloader.spec --noconfirm --clean
if errorlevel 1 goto :fail

echo [4/4] 打包 zip ...
if exist "dist\wxmp-video-downloader-v1.0.0-win64.zip" del "dist\wxmp-video-downloader-v1.0.0-win64.zip"
powershell -NoProfile -Command "Compress-Archive -Path 'dist\wxmp-video-downloader\*' -DestinationPath 'dist\wxmp-video-downloader-v1.0.0-win64.zip' -CompressionLevel Optimal"
if errorlevel 1 goto :fail

echo.
echo 构建完成：dist\wxmp-video-downloader-v1.0.0-win64.zip
echo 解压后右键 exe 以管理员身份运行。
endlocal
exit /b 0

:fail
echo.
echo 构建失败，请检查上方错误输出。
endlocal
exit /b 1
