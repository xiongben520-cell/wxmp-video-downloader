# 微信小程序视频下载器（wxmp-video-downloader）

一个开源的双端视频下载工具：

- **桌面版（Windows GUI）**：粘贴**抖音 / 视频号分享链接**，点[直接解析]即自动下载（无需在客户端播放）；`#小程序://` 口令仍走「一键初始化 + 抓包兜底」（微信中播放一次）。
- **云端版（自部署 Web，`cloud-ecs` 分支）**：部署到你自己的 Linux 服务器后，手机/电脑浏览器打开页面，粘贴链接直接解析下载，无需安装任何客户端。仓库不指向任何现成云服务，API 接口见 `cloud/README.md`。

> **能力边界（如实说明）**：抖音分享链接（yt-dlp，无 Cookie 约 70% 成功率）与视频号分享链接（元宝登录态，需扫码一次）支持**粘贴即解析**；`#小程序://` 口令是微信内部协议、不含视频直链，**无法**直接解析，只能抓包兜底——程序不会伪造成功。
>
> 抖音 CDN 直链约 2 小时过期，解析成功后请立即下载。

## v1.1.0 更新：直接解析引擎

- 新增统一解析引擎 `engine/`：`parse(url) → ParseResult`，四类路由（抖音 / 视频号 / 小程序口令 / 媒体直链），任何异常都转结构化结果。
- **抖音**：短链展开（移动端 UA）+ yt-dlp 原生 extractor（`app_name=douyin_web, aid=6383`）。
- **视频号**：复用 [wx-downloader 0.1.2](https://github.com/QinGeneral/wx-downloader)（MIT + Commons Clause）的腾讯元宝登录态解析 `weixin.qq.com/sph/...`，无需微信客户端/抓包/系统代理。桌面版点[视频号登录]扫码一次；云端把 auth.json（0600）预置到服务器 `WX_CHANNELS_HOME` 目录。
- **依赖隔离**：wx-downloader 与 mitmproxy 的 h11 版本冲突，桌面版拆为主程序（requirements-core.txt，含解析引擎）+ 独立抓包子程序 `wxmp-sniffer.exe`（requirements-sniffer.txt），后者仅小程序口令兜底时按需拉起。
- **安全门禁**：`tools/security_scan.py`（9 项扫描 + 白名单 + 脱敏报告）+ `SECURITY_CHECKLIST.md` 人工清单，**双重门禁全过才允许 git push**。

## 与原型项目的关系 / 出处（Attribution）

本项目是**独立重写**的开源实现，技术思路参考了以下公开项目与文章，在此致谢。项目**未复制**其源码，全部代码用 Python 重新实现，且刻意避开了商业授权组件。

| 来源 | 链接 | 本项目参考了什么 |
|---|---|---|
| WechatVideoSniffer（xuncv） | https://github.com/xuncv/WechatVideoSniffer | 原型思路：Windows 系统代理 + 根证书 MITM 拦截微信视频流量、URL 过滤去重、抓包后下载 |
| WechatVideoSniffer2.0（kanadeblisst00） | https://github.com/kanadeblisst00/WechatVideoSniffer2.0 | 增强思路：按进程（WeChatAppEx.exe）捕获、响应体递归解析真实地址、视频解密思路 |
| 看雪论坛 · 视频号视频解密分析 | https://bbs.kanxue.com/thread-279740-1.htm | 理解加密视频（WxIsaac64 密钥流 XOR）原理；本项目当前仅支持明文 HLS，未集成该解密 |
| wx-downloader（QinGeneral） | https://github.com/QinGeneral/wx-downloader | 视频号直接解析：本项目 engine/wechat_channels.py 复用其元宝登录态库接口（wx_channels_cli），许可 MIT + Commons Clause |

> 原型使用 **aardio + FiddlerCore4**。FiddlerCore4 是商业授权组件，不适合开源分发，因此本项目改用 **Python + mitmproxy（MIT 协议）+ PySide6（LGPL/GPL 兼容）** 完全重写。

## 我在原型之上开发了什么

相对上述原型，本项目的原创工作包括：

1. **技术栈整体替换**：aardio/FiddlerCore → Python 3.11 + mitmproxy 10 + PySide6，消除商业授权依赖，可在任意 Python 环境自行编译。
2. **GUI 重写**：四区单窗口界面（链接输入 / 拦截列表 / 下载队列 / 日志）+ 设置弹窗 + 统一深色主题（`app/theme.py`），状态机驱动按钮启停。
3. **UA 特征识别**：mitmproxy 无进程信息，改用 `User-Agent` 中的 `MiniProgramEnv/Windows`、`WindowsWechat`、`WMPF`、`MicroMessenger` 特征识别小程序流量。
4. **通用过滤规则**：把原型硬编码域名改为可配置的「URL 包含/不包含 + 响应体关键字」规则（`app/rules.py`），并支持 JSONP 剥壳后递归提取 `fileUrl` / `v_url` 等真实地址字段。
5. **自动下载管线**：带微信 Referer/UA/Range 的流式下载、进度/暂停/续传、原子落盘与规范命名（`app/downloader.py`），明文 HLS 分片合并（`app/m3u8.py`）。
6. **证书与代理的窗口化封装**：CA 生成/安装/卸载、注册表系统代理设置与**退出时保证还原**（`app/certificate.py`、`app/system_proxy.py`），全部在 GUI 内一键完成并给出结构化错误。
7. **离线可验证的测试体系**：38 项单元测试 + 本地 `http.server` 端到端测试，无需微信即可验证识别→提取→下载→落盘全链路（`tests/`）。
8. **Windows exe 打包**：提供 PyInstaller 构建配置，可分发为免 Python 环境的独立应用。

## 快速开始（exe 用户）

下载 Releases 中的 `wxmp-video-downloader-v1.0.0-win64.zip`，解压后：

1. 右键 `wxmp-video-downloader.exe` → **以管理员身份运行**（证书与代理操作需要管理员权限）。
2. 首次使用按窗口内提示：点 **[⚙ 设置]** 确认下载目录 → **[清理微信缓存]** 并关闭重启微信 → 回到主界面。
3. 粘贴 `#小程序://...` 分享链接 → **[一键初始化]** → 在微信中播放视频一次 → 自动识别并下载。
4. 结束点 **[■ 停止]** 或直接关窗，程序会自动还原系统代理；证书可在设置中卸载。

> exe 为 onedir 打包：请保持解压后的目录结构完整，不要单独移动 exe 文件。

## 功能特性

- 微信 Windows 客户端 / 小程序环境流量识别（依据 User-Agent 特征）
- 本地 HTTPS MITM 抓包（mitmproxy），可配置 URL 包含/不包含关键字与响应体关键字
- 从 JSON 响应中递归提取 `fileUrl` / `video_url` / `url` / `play_url` / `v_url` 等字段中的真实媒体地址
- 自动下载（可关闭），带微信 Referer / User-Agent 请求头，流式写入、原子落盘
- 下载队列：进度条、暂停/继续、打开目录
- 拦截列表：双击查看完整 URL，支持手动兜底下载
- 明文 HLS（m3u8）分片下载与合并；加密分片给出明确提示
- 一键初始化 / 停止 / 退出时自动还原系统代理
- 日志区显示证书、代理、抓包、下载的具体错误原因（不吞错误）
- 提供证书卸载与微信缓存清理入口

## 环境与依赖

- 操作系统：Windows 10/11 x64（证书安装与系统代理为 Windows 专属实现）
- Python：**3.11 或 3.12 推荐**（本工具在 Python 3.13 上因 mitmproxy 10 依赖的 `msgpack` 无预编译包而无法完整安装，请改用 3.11/3.12）
- 依赖：`mitmproxy>=10,<11`、`PySide6>=6.6`、`requests>=2.31`

## 安装

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

以**管理员身份**运行：

```bat
run.bat
```

`run.bat` 会检测管理员权限，不足时通过 UAC 请求提权。也可手动：

```bat
python main.py
```

## 首次配置与使用流程

1. 以管理员身份启动程序。
2. 点击 **[⚙ 设置]** 确认下载目录、代理端口（默认 `9898`）、过滤关键字与请求头模板。
3. 若是首次抓包，建议先点 **[清理微信缓存]** 并关闭微信。缓存目录：
   `%APPDATA%\Tencent\WeChat\radium\web\profiles`
   （连接复用 / 证书未命中会导致抓不到流量。）
4. 点击 **[一键初始化]**：程序会确保 CA 证书存在、安装根证书、设置系统代理并启动抓包。
5. 在微信中打开目标小程序并**完整播放一次视频**。
6. 程序在「拦截列表」显示捕获到的真实地址，并按设置自动下载；也可手动点击「下载」。
7. 点 **[■ 停止]** 停止抓包并关闭系统代理；直接关闭窗口也会在 `closeEvent` 中还原代理原值。

## 从源码构建 exe

环境：Python 3.11 / 3.12（mitmproxy 10 不支持 3.13）。

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m pip install pyinstaller
pyinstaller wxmp-video-downloader.spec --noconfirm
```

产物在 `dist/wxmp-video-downloader/`（onedir 目录，含 `wxmp-video-downloader.exe`）。
仓库根目录已提供 `wxmp-video-downloader.spec`（PyInstaller 配置）与 `build_exe.bat`（一键构建 + 打包 zip）。

编译后仍需以管理员身份运行生成的 exe（证书与代理操作需要）。切勿单独移动 exe，需保持 onedir 目录完整。

## 安全与合法使用声明

- **根证书风险（务必阅读）**：本程序会向 Windows 根证书存储安装 mitmproxy 的 CA 证书。这意味着本机信任该 CA 签发的所有证书，可能被用于解密本机 HTTPS 流量。请仅在自己拥有并信任的机器上使用，用完后可通过 **[设置] → [卸载证书]** 卸载。
- **仅下载你有权访问的内容**：本工具仅用于下载你自己制作、或已获得明确授权的内容。请遵守相关法律法规与平台服务条款，不得用于窃取、传播他人的受版权保护内容。
- 本工具为本地自用性质，不上传任何数据到外部服务；抓包数据仅在本机内存与日志中处理。

## FAQ

**Q：为什么粘贴 `#小程序://...` 后不能直接下载？**
A：该链接只是小程序的启动口令，不含视频地址。真实地址由微信播放时发起网络请求才产生，必须抓包获取。

**Q：点了一键初始化但微信播放后没有捕获？**
A：按顺序检查：① 是否以管理员运行；② 证书是否安装成功（看日志）；③ 系统代理是否为 `127.0.0.1:9898`；④ 是否已清理微信缓存并重启微信；⑤ 过滤关键字是否过严；⑥ 播放的是视频而非图片/图文。

**Q：下载失败或 403？**
A：少数 CDN 校验请求头。可在设置中调整 Referer / User-Agent；默认已使用 `https://servicewechat.com/` 与 `MiniProgramEnv/Windows WindowsWechat/WMPF`。

**Q：提示“需 key/IV，暂未支持”是什么意思？**
A：该视频使用加密 HLS（`#EXT-X-KEY`），本工具只支持明文 HLS 合并，需要密钥才能解密，当前版本未实现。

**Q：程序退出后代理会残留吗？**
A：不会。停止监测会关闭代理，关闭窗口会在 `closeEvent` 中调用 `system_proxy.restore()` 还原启用前的注册表原值。

## 项目结构

```
wxmp-video-downloader/
├── main.py                 入口
├── run.bat                 管理员权限检测与提权
├── app/
│   ├── config.py           配置 JSON 读写
│   ├── rules.py            抓包过滤纯函数
│   ├── certificate.py      CA 证书生成/安装/卸载
│   ├── system_proxy.py     系统代理设置/还原
│   ├── sniffer.py          mitmproxy addon + QThread
│   ├── downloader.py       下载线程与文件落盘
│   ├── m3u8.py             明文 HLS 解析合并
│   └── main_window.py      PySide6 主窗口
└── tests/                  离线单元测试与端到端测试
```

## 验证记录

以下结果均为本次实现后在本机真实执行所得，命令与输出摘要如实记录。

### 1. 语法编译（py_compile）

```
python -m compileall -q G:/AI/wxmp-video-downloader
```
退出码 `0`，全部 `.py` 文件编译通过（Python 3.13.14）。

### 2. import 冒烟

```
python -c "import app.rules, app.config, app.m3u8, app.downloader, app.sniffer; print('SMOKE_OK')"
```

- Python 3.13.14：输出 `SMOKE_OK`（该环境未安装 mitmproxy，sniffer 走可导入降级分支）
- Python 3.11 隔离 venv（mitmproxy 10.4.2）：输出 `SMOKE_OK mitmproxy_available= True`
- 附加检查 `import app.main_window, main` → `GUI_IMPORT_OK`

### 3. 单元测试

```
python -m unittest discover -s G:/AI/wxmp-video-downloader/tests -p 'test_*.py' -v
```

结果：`Ran 27 tests`、`OK`（**27/27 通过**，在 Python 3.13 与 Python 3.11 两套环境各跑一次，结果一致）。

针对 QA 拍板的三个验收口径新增/强化了 4 项用例：`url_hit` 的 include 为空与 exclude 优先、`.ts` / `.m4s` 分片排除、JSONP（`callback({...})` / `jso123({...})` / `callback && callback({...})`）剥离后提取，以及 JSONP 响应驱动的离线端到端下载。

其中 `tests/test_e2e_offline.py` 的 3 项离线端到端测试：用 `http.server` 在 `127.0.0.1` 起临时服务，返回含 `fileUrl` 的 JSON / JSONP 与 mp4 字节，验证了 **rules 命中 → 真实地址提取 → 按微信请求头下载 → 文件名格式 `YYYYMMDD_HHMMSS_domain_shorthash.mp4` 落盘 → 无 `.part` 残留 → 进度回调** 的完整链路。

### 4. 真实 mitmproxy 抓包探针（非微信流量，本地代理）

在 Python 3.11 隔离 venv 中用 mitmproxy 10.4.2 实际启动 `SnifferThread`，通过代理发送带微信 UA 的本地 HTTP 请求，输出：

```
SNIFF_STARTED
HTTP_STATUS 200
EVENT_COUNT 2
EVENT 直链 http://127.0.0.1:41830/video/v.f123.mp4?x=1
EVENT 接口 https://cdn.test/v.f999.mp4?t=1
ERRORS []
THREAD_RUNNING False
PROBE_DONE
```

说明：addon 的 `request`/`response` 钩子、UA 识别、URL 过滤、JSON 递归提取、pyqtSignal 回传与 `stop()` 停止线程均实际跑通。

### 5. CA 证书生成

在同一环境调用 `certificate.ensure_ca()`：返回 `ENSURE_CA_OK= True`，`~/.mitmproxy/mitmproxy-ca-cert.cer` 已生成。mitmproxy 10 实际生成的文件名与代码假设已核对一致（私钥位于 `mitmproxy-ca.pem`）。

### 6. GUI 无头冒烟

```
QT_QPA_PLATFORM=offscreen python -c "from PySide6.QtWidgets import QApplication; from app.main_window import MainWindow; ..."
```

输出 `WINDOW_TITLE 微信小程序视频下载器`、`TABLE_COLUMNS 4`、`BUTTONS 一键初始化 ▶ 开始监测 ■ 停止`、`GUI_SMOKE_OK`。四区界面构建与按钮初始化正常。

### 7. 本环境无法验证的环节（如实说明）

- **真实微信小程序抓包**：需要 Windows 微信客户端实际打开并播放视频，本环境没有该用户行为，无法验证。
- **根证书安装/卸载**：需管理员权限并通过 `certutil` 写入系统根证书存储，属于改变本机安全状态的操作，未实际执行；代码路径与结构化返回结果已实现。
- **系统代理启用/还原**：会修改注册表 `HKCU\...\Internet Settings`，为避免影响本机环境未实际执行；启用、关闭、还原三条路径的代码已实现（`closeEvent` 中保证调用还原）。
- **真实 CDN 直链下载**：没有授权的真实媒体链接，已用本地 HTTP 服务替代验证完整链路。

### 8. 依赖安装备注

- Python 3.13 上 `pip install -r requirements.txt` 会失败：mitmproxy 10 依赖的 `msgpack==1.0.8` 无 cp313 预编译包，源码编译又因本机 MSVC 头文件不全而失败。**请使用 Python 3.11 / 3.12。**
- 在 Python 3.11 系统环境直接安装时，pip 尝试卸载旧版 protobuf 触发了本机沙箱的批量删除保护而中断；最终在隔离 venv 中完成全部依赖安装与第 2～6 项验证。这属于本机环境的安装限制，与项目代码无关。

### 9. GUI 主题美化与 exe 打包验证（v1.0.0 新增）

- 新增 `app/theme.py` 统一深色主题，三个主按钮设置 objectName 应用分层配色；美化后回归：
  - `compileall` 退出码 `0`；`unittest discover` → `Ran 38 tests`、`OK`（38/38）
  - GUI 无头冒烟输出 `WINDOW_TITLE 微信小程序视频下载器`、`TABLE_COLUMNS 4`、`BUTTONS 一键初始化 ▶ 开始监测 ■ 停止`、`OBJNAMES btn_primary btn_success btn_danger`、`GUI_THEME_SMOKE_OK`
- PyInstaller onedir 打包：
  - `python -m PyInstaller wxmp-video-downloader.spec --noconfirm --clean` → `BUILD_EXIT=0`，`Build complete`
  - 产物 `dist/wxmp-video-downloader/wxmp-video-downloader.exe`（12,354,904 字节）+ `_internal/`
  - 无头启动验证：exe 启动后 6 秒进程稳定存活、无崩溃、可干净终止 → `EXE_LAUNCH_SMOKE PASS`
  - zip 打包：`wxmp-video-downloader-v1.0.0-win64.zip`（68,984,506 字节，333 条目），`testzip()` 返回 `None`（无损坏），含 exe 与 `_internal/`
  - 打包警告仅为 WinDivert 内核驱动依赖（透明代理模式才用）与可选 POSIX 模块，本项目使用系统代理模式，不影响功能。
