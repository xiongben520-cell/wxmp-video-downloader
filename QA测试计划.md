# QA 测试计划：微信小程序分享链接视频下载工具

| 项 | 内容 |
|---|---|
| 文档版本 | v1.0 |
| 作者 | 严过关（Yan，QA 工程师） |
| 日期 | 2026-12-04 |
| 状态 | 阶段 1 完成，等待代码就绪后执行阶段 2 |
| 目标项目 | `G:/AI/wxmp-video-downloader/`（Python 3.11 + mitmproxy 10 + PySide6） |
| 依据文档 | `PRD_GUI视频下载工具.md`、`逆向分析_视频抓包原型.md`（重点第 3 节） |

> 说明：截至本计划编写时，`G:/AI/wxmp-video-downloader/` 目录尚未创建（工程师仍在实现中）。本计划先行落在备选路径 `G:/AI/wxvideo/QA测试计划.md`；待项目目录就绪后复制为 `G:/AI/wxmp-video-downloader/QA测试计划.md`。

---

## 1. 测试范围与验收依据

### 1.1 测试目标

验证工具能稳定完成「粘贴分享链接 → 一键初始化 → 微信播放 → 识别真实地址 → 自动下载落盘」主链路，且核心纯函数、配置持久化、离线下载、HLS 解析行为符合 PRD 与逆向报告定义。

### 1.2 验收标准映射（来自 PRD 第 2.2 节）

| 编号 | 验收标准 | 对应测试 |
|---|---|---|
| S1 | 首次 ≤3 次点击、再次 ≤1 次点击进入「监测中」 | 人工验证清单 #2/#3/#4 |
| S2 | 微信播放后 ≤10 秒识别地址；直链 mp4 成功率 ≥90% | 离线 e2e + 人工验证 #1（自动化仅覆盖识别→下载逻辑） |
| S3 | 干净 Windows 可按 README 编译运行 | 静态检查 + import 冒烟 + README/LICENSE 存在性检查 |

### 1.3 需求覆盖（P0 必测 / P1 抽测）

- **P0-01** 链接输入与格式提示 → 人工 #1（GUI 部分）
- **P0-02** 一键初始化（证书+代理+抓包）→ 人工 #2/#3/#4
- **P0-04** URL 关键字过滤（含 `.m3u8`、`/play.do?callback=`、排除 `.ts`、命中 `mp4/.m3u8/v_url/mp3/.flv`）→ 单元测试 rules（TC-R 系列）
- **P0-05** 自动下载带 Referer/UA/Range → 离线 e2e（请求头校验）
- **P0-06** 本地目录与命名 `时间戳_域名_短hash.ext` → 离线 e2e（命名校验）
- **P0-07** 缓存清理引导 → 人工 #5
- **P0-08** 日志区 → 人工 #1
- **P1-01** m3u8 明文合并 → 单元测试 m3u8（TC-M 系列）
- **P1-02** AES-128 解密 → 本期仅验证「检测到加密分片并给出未支持提示」，不验证真实解密（PRD Q3 定为 P1、MVP 不承诺）

### 1.4 不在自动化范围（明确边界）

以下依赖真实 Windows 环境、管理员权限、微信客户端，本环境无法自动执行，列入人工验证清单：真实 CA 安装/卸载、系统代理注册表改写与还原、mitmproxy 对 WeChatAppEx 流量的 MITM 解密、微信缓存删除。

---

## 2. 测试环境要求

| 项 | 要求 | 备注 |
|---|---|---|
| 操作系统 | Windows 10/11 x64 | MVP 仅支持 Windows |
| Python | 3.11.x | 用 `python --version` 确认 |
| 依赖 | mitmproxy 10、PySide6、pytest、requests | `pip install -r requirements.txt` |
| 权限 | 管理员权限（证书/代理相关人工项） | 自动化项无需管理员 |
| 网络 | 离线 e2e 仅需本机回环 127.0.0.1 | 无需外网；pip 安装可能需要外网 |

**环境缺失处理原则（强制）**：若 PySide6 / mitmproxy 未安装或 pip 因网络不可用失败，必须如实记录为「环境缺失/阻塞」，**不得**将 import 冒烟标为通过。区分「模块自身语法/逻辑错误」与「第三方依赖未安装」两类失败：前者为源码 Bug，后者为环境问题。

---

## 3. 单元测试设计

> 每个用例以「编号 / 用例名 / 输入 / 预期 / 优先级」描述，可直接转化为 pytest 参数化用例。文件名对应项目 `tests/test_rules.py`、`tests/test_config.py`、`tests/test_m3u8.py`。若工程师交付的 `tests/` 中缺少下列用例，QA 在阶段 2 按本计划补齐。

### 3.1 rules.py（`tests/test_rules.py`）

#### 3.1.1 `is_wechat_ua(headers)` — 微信 UA 判定

| 编号 | 用例名 | 输入 headers | 预期 | 优先级 |
|---|---|---|---|---|
| TC-R-01 | 含 MiniProgramEnv 命中 | `{"User-Agent": "Mozilla/5.0 MiniProgramEnv/Windows"}` | True | P0 |
| TC-R-02 | 含 WindowsWechat/WMPF 命中 | `{"User-Agent": "... WindowsWechat/WMPF ..."}` | True | P0 |
| TC-R-03 | 含 MicroMessenger 命中 | `{"User-Agent": "... MicroMessenger/8.0.40 ..."}` | True | P0 |
| TC-R-04 | 四种变体组合命中 | UA 同时含四种关键字 | True | P1 |
| TC-R-05 | 普通浏览器 UA 不命中 | `{"User-Agent": "Mozilla/5.0 Chrome/120.0"}` | False | P0 |
| TC-R-06 | 键名大小写不敏感 | `{"user-agent": "... MiniProgramEnv/Windows ..."}` | True | P1 |
| TC-R-07 | 空 headers / 缺 UA 键 | `{}` / `{"Accept": "*/*"}` | False（不得抛异常） | P0 |
| TC-R-08 | headers 为 None | `None` | False（不得抛异常） | P1 |

#### 3.1.2 `url_hit(url, include, exclude)` — URL 命中/排除优先级

规则来源：逆向报告 3.3 伪代码 —— 先算 include（任一命中即通过），再算 exclude（任一命中即否决），**exclude 优先**；大小写不敏感。

| 编号 | 用例名 | 输入 (url, include, exclude) | 预期 | 优先级 |
|---|---|---|---|---|
| TC-R-10 | include 命中且 exclude 未命中 | `("https://x/hp4/a.mp4", ["hp4"], ["ts"])` | True | P0 |
| TC-R-11 | include 与 exclude 同时命中 → 排除优先 | `("https://x/a.ts.mp4", ["mp4"], ["ts"])` | False | P0 |
| TC-R-12 | include 未命中 | `("https://x/a.jpg", ["mp4"], ["ts"])` | False | P0 |
| TC-R-13 | 大小写不敏感 | `("https://X/PLAY.DO?Callback=json", ["play.do?callback="], ["ts"])` | True | P1 |
| TC-R-14 | `.m3u8` include 命中 | `("https://x/index.m3u8", [".m3u8"], ["ts"])` | True | P0 |
| TC-R-15 | `/play.do?callback=` include 命中 | `("https://x/play.do?callback=jQuery", ["play.do?callback=", ".m3u8"], [".ts"])` | True | P0 |
| TC-R-16 | `.ts` 分片被 exclude 排除（假阳性防护） | `("https://x/seg123.ts", ["hp4", ".m3u8"], ["ts"])` | False | P0 |
| TC-R-17 | include 为空列表 | `("https://x/a.mp4", [], ["ts"])` | 待与工程师确认：按伪代码应视为「不筛选」→ True | P1 |
| TC-R-18 | exclude 为空列表 | `("https://x/a.mp4", ["mp4"], [])` | True | P1 |
| TC-R-19 | include/exclude 为 None | `("https://x/a.mp4", None, None)` | 不得抛异常，行为与设计一致 | P1 |

> TC-R-17 的语义需在阶段 2 与工程师/设计对齐：伪代码 `if (inc.length && ...)` 表示 include 空则不拦截。若实现为「include 空 → 全部否决」，记为设计歧义并上报，不直接判源码 Bug。

#### 3.1.3 `body_hit(text)` — 响应体关键字命中

| 编号 | 用例名 | 输入 text | 预期 | 优先级 |
|---|---|---|---|---|
| TC-R-20 | 命中 mp4 | `'{"fileUrl":"https://x/a.mp4"}'` | True | P0 |
| TC-R-21 | 命中 v_url | `'{"v_url":"https://x/a.mp4"}'` | True | P0 |
| TC-R-22 | 命中 .m3u8 | `'{"play_url":"https://x/i.m3u8"}'` | True | P0 |
| TC-R-23 | 命中 mp3 / .flv | `'{"url":"https://x/a.mp3"}'` / `'...flv...'` | True | P1 |
| TC-R-24 | 均不命中 | `'{"title":"hello","code":0}'` | False | P0 |
| TC-R-25 | 大小写不敏感 | `'{"fileUrl":"https://x/A.MP4"}'` | True | P1 |
| TC-R-26 | None / 空串 | `None` / `""` | False（不得抛异常） | P1 |

#### 3.1.4 `extract_media_urls(text)` — JSON 递归媒体地址提取

| 编号 | 用例名 | 输入 text | 预期 | 优先级 |
|---|---|---|---|---|
| TC-R-30 | 顶层 fileUrl | `'{"fileUrl":"https://x/a.mp4"}'` | 含该 URL | P0 |
| TC-R-31 | 五种键全覆盖 | 含 fileUrl / video_url / url / play_url / v_url 的 JSON | 五个 URL 均被提取 | P0 |
| TC-R-32 | 嵌套 dict + list 递归 | `{"data":{"list":[{"url":"..."}]}}` | 深层 URL 被提取 | P0 |
| TC-R-33 | 去重 | 同一 URL 出现两次 | 结果中仅 1 次 | P1 |
| TC-R-34 | 假阳性 .ts 分片 | `{"fileUrl":"https://x/seg1.ts"}` | 按设计：不应作为媒体 URL 返回（或显式标注为分片） | P0 |
| TC-R-35 | 非 JSON 文本 | `"plain text not json"` | 返回空列表，不得抛异常 | P0 |
| TC-R-36 | JSONP 包裹 | `callback({"fileUrl":"https://x/a.mp4"})` | 能提取到 URL（若设计支持）或优雅返回空 | P1 |
| TC-R-37 | 值为空/非字符串 | `{"url":""}`, `{"url":null}`, `{"url":123}` | 忽略无效值，不抛异常 | P1 |
| TC-R-38 | 带查询参数的签名 URL | `{"fileUrl":"https://x/a.mp4?t=1&rlimit=3&us=abc"}` | 完整保留查询串 | P0 |

> TC-R-34 / TC-R-36 预期需与工程师确认最终设计；若实现有合理差异，记录为「设计澄清」而非 Bug。

#### 3.1.5 `guess_ext(url, content_type)` — 扩展名推断

| 编号 | 用例名 | 输入 | 预期 | 优先级 |
|---|---|---|---|---|
| TC-R-40 | URL 路径 .mp4 | `("https://x/a.mp4", "")` | `.mp4` | P0 |
| TC-R-41 | 带查询串的 .mp4 | `("https://x/a.mp4?t=123", "")` | `.mp4` | P0 |
| TC-R-42 | 路径 .m3u8 | `("https://x/i.m3u8", "")` | `.m3u8` | P0 |
| TC-R-43 | Content-Type 兜底 | `("https://x/download", "video/mp4")` | `.mp4` | P1 |
| TC-R-44 | m3u8 Content-Type | `("https://x/play", "application/vnd.apple.mpegurl")` | `.m3u8` | P1 |
| TC-R-45 | 无扩展名无类型 | `("https://x/download", "")` | 默认 `.mp4`（或设计默认值） | P1 |
| TC-R-46 | 路径参数含误导字符串 | `("https://x/get?name=a.mp4", "text/html")` | 不误判为 .mp4（按设计） | P1 |

### 3.2 config.py（`tests/test_config.py`）

| 编号 | 用例名 | 步骤 | 预期 | 优先级 |
|---|---|---|---|---|
| TC-C-01 | 默认值 | 首次加载（无配置文件） | 返回默认过滤规则、默认下载目录 `./downloads`、默认代理端口、证书状态未安装 | P0 |
| TC-C-02 | 写入→读回往返 | 写入规则/目录/端口/证书状态后重新加载 | 各字段值与写入一致 | P0 |
| TC-C-03 | 中文值往返 | 写入中文下载目录与中文规则值 | 编码正确，读回一致 | P1 |
| TC-C-04 | 配置更新保留其他字段 | 仅修改端口后读回 | 规则、目录等其他字段不变 | P1 |
| TC-C-05 | 损坏 JSON 容错 | 写入非法 JSON 后加载 | 不抛异常，回退默认值（并可提示） | P1 |
| TC-C-06 | 配置文件不存在 | 删除配置文件后加载 | 自动创建或回退默认，不抛异常 | P1 |

### 3.3 m3u8.py（`tests/test_m3u8.py`）

| 编号 | 用例名 | 输入 playlist | 预期 | 优先级 |
|---|---|---|---|---|
| TC-M-01 | 明文 playlist 解析 | `#EXTM3U` + 3 段 `#EXTINF` + URI | 解析出 3 个分片，顺序正确 | P0 |
| TC-M-02 | 相对 URI 解析 | base=`https://x/live/i.m3u8`，URI=`seg1.ts` | 拼为 `https://x/live/seg1.ts` | P0 |
| TC-M-03 | 绝对 URI 保留 | URI=`https://y/seg1.ts` | 保持绝对地址 | P1 |
| TC-M-04 | EXT-X-KEY AES-128 检测 | 含 `#EXT-X-KEY:METHOD=AES-128,URI="key://k",IV=0x...` | 识别为加密，返回「需 key/IV 暂未支持」提示，不尝试解密 | P0 |
| TC-M-05 | METHOD=NONE | 含 `#EXT-X-KEY:METHOD=NONE` | 视为明文，正常解析 | P1 |
| TC-M-06 | 仅 header / 空 playlist | `#EXTM3U` | 返回空分片列表，不抛异常 | P1 |
| TC-M-07 | 注释行忽略 | 含 `#` 开头注释 | 正确忽略 | P1 |
| TC-M-08 | 合并顺序 | 明文分片按序合并 | 输出字节顺序与 playlist 顺序一致（可用桩分片验证） | P1 |

### 3.4 downloader.py（可测部分）

| 编号 | 用例名 | 输入 | 预期 | 优先级 |
|---|---|---|---|---|
| TC-D-01 | 文件命名格式 | URL `https://1259064512.vod2.myqcloud.com/a/v.mp4?t=1`，固定时间 | 匹配 `YYYYMMDD_HHMMSS_domain_shorthash.mp4`，domain 取 host、shorthash 稳定 | P0 |
| TC-D-02 | 短 hash 稳定性 | 同一 URL 调用两次 | shorthash 一致 | P1 |
| TC-D-03 | 不同 URL 不同 hash | 两个不同 URL | shorthash 不同 | P1 |
| TC-D-04 | 临时文件→rename | 下载到临时文件再落盘 | 完成后无残留 `.tmp`；最终文件名符合规范 | P0 |
| TC-D-05 | 请求头 | 发起下载请求 | 携带 `Referer: servicewechat.com...`、`User-Agent` 含 `MiniProgramEnv/Windows`、（如设计）`Range` | P0 |

> TC-D 系列中 QThread/信号部分若在无 Qt 显示环境不稳定，优先测命名函数与请求头（可纯函数化/mock）；Qt 事件循环相关用离线 e2e 覆盖。

### 3.5 certificate.py / system_proxy.py（谨慎隔离，mock 为主）

| 编号 | 用例名 | 预期 | 优先级 |
|---|---|---|---|
| TC-X-01 | certutil 命令构造 | 安装/卸载/检测 CA 的命令行参数正确（mock subprocess 断言调用），不实际执行 | P1 |
| TC-X-02 | 代理注册表键值 | 设置代理写入的注册表路径/键值正确（mock），含 wininet 通知调用 | P1 |
| TC-X-03 | 退出还原 | 还原逻辑恢复原代理状态（mock 前后状态对比） | P1 |

> 这两模块涉及系统真实变更，**自动化仅 mock，不实际调用**。真实行为放入人工验证清单 #3/#4。

---

## 4. 离线端到端测试设计（`tests/test_e2e_offline.py`）

### 4.1 测试夹具

- 使用 `http.server.ThreadingHTTPServer` 在 `127.0.0.1` 随机端口起本地服务，测试结束自动关闭。
- 路由：
  - `GET /video.mp4` → 返回一段固定 mp4 字节（含 `ftyp` 头），`Content-Type: video/mp4`；记录收到的请求头供断言。
  - `GET /api/play.do?callback=json` → 返回 JSON/JSONP：`{"fileUrl":"http://127.0.0.1:<port>/video.mp4?token=abc"}`。
  - `GET /plain` → 返回无媒体关键字的普通文本（负例）。
- 临时下载目录：pytest `tmp_path` 夹具。

### 4.2 用例

| 编号 | 用例名 | 流程 | 预期 | 优先级 |
|---|---|---|---|---|
| TC-E-01 | 识别→下载→落盘主链路 | 请求 `/api/play.do` → `body_hit` 命中 → `extract_media_urls` 得直链 → 下载器下载 | 下载目录出现 1 个文件；字节内容与 `/video.mp4` 完全一致 | P0 |
| TC-E-02 | 命名规范 | 检查 TC-E-01 落盘文件名 | 匹配 `YYYYMMDD_HHMMSS_domain_shorthash.mp4`，domain 为 `127.0.0.1`（或设计约定） | P0 |
| TC-E-03 | 请求头正确 | 断言 `/video.mp4` 收到的请求头 | 含 `Referer`（servicewechat.com）、`User-Agent`（MiniProgramEnv/Windows WindowsWechat/WMPF）、（如设计）`Range` | P0 |
| TC-E-04 | 无临时残留 | 下载完成后列目录 | 无 `.tmp`/`.part` 残留文件 | P0 |
| TC-E-05 | 负例：无媒体关键字 | 请求 `/plain` | 不触发下载，目录为空 | P1 |
| TC-E-06 | 签名查询串保留 | fileUrl 带 `?token=abc` | 下载请求 URL 含完整查询串 | P1 |

---

## 5. 静态检查与冒烟测试

| 编号 | 项目 | 命令 | 通过标准 | 优先级 |
|---|---|---|---|---|
| TC-S-01 | 全量语法编译 | `python -m py_compile main.py app/*.py tests/*.py` | 退出码 0，无 SyntaxError | P0 |
| TC-S-02 | 项目结构 | 列出目录树 | 含 `main.py/README.md/LICENSE/requirements.txt/run.bat` 与 `app/`、`tests/` 全部约定文件 | P0 |
| TC-S-03 | 依赖安装 | `pip install -r requirements.txt` | 成功；失败如实记录（网络/环境） | P0 |
| TC-S-04 | import 冒烟（纯逻辑模块） | `python -c "import app.rules, app.config, app.m3u8"` | 无异常 | P0 |
| TC-S-05 | import 冒烟（重依赖模块） | `python -c "import app.downloader, app.sniffer, app.main_window"` | 依赖齐全时无异常；缺 PySide6/mitmproxy 时记录为环境缺失，不判通过 | P0 |
| TC-S-06 | pytest 全量 | `python -m pytest tests/ -q` | 全部通过，报告通过/失败数 | P0 |
| TC-S-07 | 开源基础 | 检查 README/LICENSE 内容 | LICENSE 为 MIT（或 S3 允许）；README 含依赖/编译/首次配置/缓存清理指引/合法使用声明 | P1 |

---

## 6. 人工验证清单（本环境无法自动执行）

> 执行前提：以**管理员权限**运行程序，已按 README 清理微信缓存，准备一个自己有权下载的小程序视频样本。

### #1 真机微信播放 → 抓包命中

- **步骤**：启动程序 → 一键初始化 → 开始监测 → 在微信打开Share链接并播放视频 → 观察「拦截到的视频」列表与日志。
- **预期**：播放后 ≤10 秒内列表出现 mp4/m3u8 真实地址；日志出现「捕获 wechatappex → .mp4，开始下载」类事件；下载自动开始并落盘。
- **失败判据**：>10 秒无地址、列表被 `.ts` 分片刷屏、日志无捕获事件。

### #2 管理员权限提权（UAC）

- **步骤**：普通权限双击 `run.bat` / 程序 → 观察提权行为。
- **预期**：程序检测到非管理员时给出 UAC 提权引导；提权后可正常安装证书/设置代理；非管理员执行敏感操作有明确提示而非静默失败。

### #3 证书安装 / 卸载

- **步骤**：点击初始化 → 检查 `certmgr.msc`「受信任的根证书颁发机构」→ 点击卸载/退出清理 → 再次检查证书库。
- **预期**：初始化后证书库出现本程序根证书；卸载/退出后该根证书被清除，无残留。

### #4 系统代理设置与退出还原

- **步骤**：记录操作前代理设置（IE/WinINET）→ 启动代理 → 检查设置变为 `127.0.0.1:<port>` → 正常退出程序 → 再检查代理设置。
- **预期**：启动后系统代理指向本地抓包端口；退出后**完全还原**为操作前状态（含自动代理配置、绕过本地地址设置）；不残留代理导致整机断网。

### #5 缓存清理指引

- **步骤**：按 README/程序指引定位 `.../Tencent/WeChat/radium/web/profiles` → 关闭微信 → 删除 → 重启监测。
- **预期**：指引路径准确、步骤完整（含「先关闭微信」）；删除后能正常抓包；指引说明清理影响范围。

---

## 7. 测试执行策略与智能路由判定

最多 **2 轮**，严格按 `写/修测试 → 执行 → 分析 → 路由` 流转：

- **第 1 轮**：补齐/运行测试 → 分析结果。
  - 全通过 → 报告成功（Send To: NoOne）。
  - 源码 Bug（断言符合 PRD/设计但输出错误）→ 将失败测试名、预期 vs 实际、文件与行号、复现命令发给主理人转工程师（Send To: Engineer），不改源码。
  - 测试 Bug（断言写错）→ QA 自行修复，记为第 1 轮完成。
- **第 2 轮**（工程师修复或自修后）：回归测试。
  - 全通过 → 报告成功。
  - 仍失败 → 立即停止，所有遗留问题写入「已知问题」，不进入第 3 轮。

**环境/权限问题**：如实标注为阻塞或环境缺失，不伪装为通过。

---

## 8. 交付物

1. `QA测试计划.md`（本文档，阶段 1）
2. `QA验证报告.md`（阶段 2，含执行命令、退出码、通过/失败数、覆盖率说明、人工验证清单、遗留问题）
3. 必要的测试代码补齐（仅当工程师交付的 `tests/` 缺少本计划用例时，阶段 2 补齐；不修改 `app/` 源码）

---

## 9. 备注

- 本计划所有自动化用例聚焦纯函数与离线主链路，不涉及真实微信流量与系统级变更，避免对环境造成不可逆影响。
- 涉及解密（AES-128 / WxIsaac64 XOR）的真实算法验证不在本期范围（PRD Q3 定为 P1），仅验证加密检测与提示分支。
- 任何「待与工程师确认」的设计歧义，在阶段 2 执行时以工程师实现与 PRD 为准，记录为澄清项而非 Bug。
