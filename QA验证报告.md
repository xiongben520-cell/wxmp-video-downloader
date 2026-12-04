# QA 验证报告：微信小程序分享链接视频下载工具

| 项 | 内容 |
|---|---|
| 版本 | v1.0（阶段 2 独立验证） |
| 作者 | 严过关（Yan，QA 工程师） |
| 日期 | 2026-12-04 |
| 测试轮次 | 2 轮（第 1 轮发现并自修 2 处测试断言错误；第 2 轮全绿） |
| **最终结论** | **全部通过 — 路由 NoOne（未发现源码 Bug）** |

> 声明：本报告所有结果均由 QA 独立执行命令取得，未采信工程师自报数据。未修改 `app/` 下任何源码，仅新增 1 个测试文件 `tests/test_qa_supplement.py` 与 1 个一次性探针脚本（位于 `G:/AI/wxvideo/_qa_probe.py`，不属于交付测试套件）。

---

## 1. 测试环境（实测）

| 环境 | 解释器 | 依赖实测 | 结论 |
|---|---|---|---|
| 隔离 venv（主验证环境） | `C:/Users/Administrator/AppData/Local/Temp/wxmp-venv311/Scripts/python.exe`，Python **3.11.9** | mitmproxy **10.4.2**、PySide6 **6.12.1**、requests 均 OK；pytest 缺失 | 满足项目要求，用于全量测试与 GUI 导入 |
| 系统默认 Python | Python **3.13.14** | PySide6 6.12.1 OK、requests OK；**mitmproxy MISSING**、pytest MISSING | 如实记录：mitmproxy 10 不支持 3.13，`sniffer.py` 已容错降级（实测 `_MITM_AVAILABLE=False`） |
| 显示环境 | `QT_QPA_PLATFORM=offscreen` | GUI 模块导入无异常 | 无头验证可行 |

依赖安装命令（隔离 venv）：
```
"C:/Users/Administrator/AppData/Local/Temp/wxmp-venv311/Scripts/python.exe" -m pip install -r "G:/AI/wxmp-video-downloader/requirements.txt"
```
退出码 **0**（全部 Requirement already satisfied）。

**环境事实澄清**：工程师报告「默认 3.13 装不了 mitmproxy 10」属实；但默认 3.13 已装 PySide6，因此 GUI 导入在 3.13 下亦可成功，真正阻塞项是 mitmproxy 而非 PySide6。

---

## 2. 执行命令与结果汇总

| # | 验证项 | 执行命令 | 退出码 | 结果 |
|---|---|---|---|---|
| 1 | 全量语法编译 | `py -3.11 -m py_compile main.py app/*.py tests/*.py` | **0** | 通过，无 SyntaxError |
| 2 | 依赖安装 | `pip install -r requirements.txt`（隔离 venv） | **0** | 依赖已满足 |
| 3 | import 冒烟（全模块） | `QT_QPA_PLATFORM=offscreen ... -c "import app.rules, app.config, app.m3u8, app.downloader, app.sniffer, app.certificate, app.system_proxy, app.main_window; import main"` | **0** | `SMOKE_OK_ALL_MODULES` |
| 4 | import 冒烟（3.13 纯逻辑） | `python -c "import app.rules, app.config, app.m3u8"` | **0** | `PURE_LOGIC_OK_ON_3.13` |
| 5 | 全量测试（第 1 轮） | `... -m unittest discover -s tests -t . -v` | **1** | 38 项中 1 项 ERROR（QA 测试断言错误，见 §4） |
| 6 | 全量测试（第 2 轮回归） | 同上 | **0** | **38/38 OK，耗时 3.154s** |
| 7 | addon 核心识别独立探针 | `... python "G:/AI/wxvideo/_qa_probe.py"` | **0** | `ADDON_PROBE_ALL_OK` |
| 8 | 文档合规 | README/LICENSE 关键词核查 | — | MIT LICENSE；README 含依赖、编译、管理员权限、缓存清理路径、合法使用声明、FAQ |

**通过/失败数：38 通过 / 0 失败**
- 工程师交付测试：27 项（`test_config` 5、`test_e2e_offline` 3、`test_m3u8` 8、`test_rules` 11）
- QA 独立补充：11 项（`test_qa_supplement.py`）

> 说明：工程师自报「unittest 23/23」，QA 实测 discover 收集到 27 项；差异应为统计口径不同，不影响结论。隔离 venv 与系统默认环境均未安装 pytest，故以标准库 `unittest discover` 执行全量，已覆盖全部测试文件。

---

## 3. 覆盖率说明

| 模块 | 覆盖内容 | 状态 |
|---|---|---|
| `app/rules.py` | `is_wechat_ua`（4 种 UA 变体、大小写不敏感键名、空/None）、`url_hit`（include/exclude 优先级、`.ts` 排除、空规则、大小写）、`body_hit`、`extract_media_urls`（嵌套 JSON、5 种字段键、去重、JSONP、`.ts/.m4s` 假阳性、无效值、签名查询串保留）、`guess_ext`、`looks_like_media_url` | 充分 |
| `app/config.py` | 默认值、保存/加载往返、中文值往返、类型校正、非法端口、未知字段忽略、文件缺失/损坏容错 | 充分 |
| `app/m3u8.py` | `is_m3u8`、`is_encrypted`（AES-128 / METHOD=NONE）、`parse_segments`（相对/绝对/空/加密抛错）、`merge_segments`（顺序、缺失文件） | 充分 |
| `app/downloader.py` | 命名格式与 hash 稳定性、请求头**真实送达服务端**、签名查询串完整保留、进度回调、无 `.part` 残留、加密 HLS 显式报错 | 充分 |
| `app/sniffer.py` | `CaptureAddon` 钩子：微信 UA 直链捕获、非微信 UA 忽略、`.ts` 排除、JSONP 响应体提取真实地址 | 逻辑层探针覆盖 |
| `app/certificate.py` / `app/system_proxy.py` | 系统级操作（certutil / 注册表），本环境不实际执行 | 未自动覆盖，转人工验证 |
| GUI 事件循环 / QThread 信号 / DownloadThread | 依赖真实 Qt 事件循环与显示交互 | 未自动覆盖，转人工验证 |
| 真实 mitmproxy TLS 解密 / 微信客户端流量 | 需微信客户端、管理员权限、根证书 | 未自动覆盖，转人工验证 |

**覆盖率定性**：纯函数与离线主链路（PRD P0-04/P0-05/P0-06、P1-01 的自动化部分）覆盖充分；系统级与真实抓包链路按计划转人工验证，不以自动化冒充通过。

---

## 4. 智能路由判定

### 4.1 源码 Bug：**0 项**
未发现需转交工程师修复的实现缺陷。

### 4.2 测试代码 Bug：**2 项，QA 已自行修复**

| # | 失败测试 | 错误断言 | 判定依据 | 处理 |
|---|---|---|---|---|
| 1 | `TestQARulesBoundary.test_url_hit_case_insensitive_and_none_args` | 期望 `url_hit(url, None, None)` 不抛异常 | `url_hit` 类型注解为 `Iterable[str]`（非 Optional）；`CaptureAddon.__init__` 中 `self.include/exclude = list(...)`，调用链恒传 list。传 None 属违反契约的非法调用 | 改为用 `[]` 表达「不限制」，重命名测试 |
| 2 | `TestQARulesBoundary.test_url_hit_case_insensitive_and_empty_rules` | 期望 `url_hit(".ts", [], [])` 为 False | `exclude=[]` 语义即「不排除任何 URL」，返回 True 符合设计；排除 `.ts` 需显式传入 `exclude=[".ts"]` | 修正断言为 True，并补充显式 exclude 的负例 |

两处均为 QA 补充测试自身断言错误，非源码问题；第 2 轮回归后 38/38 全绿。

### 4.3 环境问题（如实标注，不伪装通过）
- 默认 Python 3.13 缺 mitmproxy 10 —— 已改用 3.11 隔离 venv 完成全量验证；`sniffer.py` 降级容错实测正常。
- pytest 未安装 —— 以 `unittest discover` 执行全部测试文件。
- 管理员权限、根证书、系统代理等系统级验证在本环境未执行。

### 4.4 结论
**Send To: NoOne** — 全部自动化测试通过，无源码 Bug 需修复。

---

## 5. 人工验证清单（本环境无法自动执行，需在有微信与管理员权限的 Windows 上完成）

| # | 项目 | 操作步骤 | 预期结果 | 失败判据 |
|---|---|---|---|---|
| 1 | 真机微信播放 → 抓包命中 | 管理员启动程序 → 一键初始化 → 开始监测 → 微信打开分享链接并播放视频 → 观察拦截列表与日志 | ≤10 秒出现 mp4/m3u8 真实地址；日志出现捕获事件；自动下载落盘 | 超时无地址；列表被 `.ts` 分片刷屏；无捕获日志 |
| 2 | 管理员权限提权（UAC） | 普通权限双击 `run.bat` / 程序 | 检测非管理员时给出 UAC 提权引导；提权后证书/代理操作正常；非管理员有明确提示而非静默失败 | 静默失败或无引导 |
| 3 | 证书安装 / 卸载 | 初始化后查看 `certmgr.msc` 受信任根证书 → 执行卸载/退出清理 → 再次检查 | 初始化后出现本程序根证书；卸载后无残留 | 证书残留或安装失败无提示 |
| 4 | 系统代理设置与退出还原 | 记录操作前代理 → 启动代理 → 检查变为 `127.0.0.1:9898` → 正常退出 → 再检查 | 启动后指向本地端口；退出后完全还原（含绕过本地设置），不残留导致断网 | 退出后代理未还原 |
| 5 | 缓存清理指引 | 按 README/程序指引关闭微信 → 删除 `%APPDATA%\Tencent\WeChat\radium\web\profiles` → 重启监测 | 路径与步骤准确（含「先关闭微信」）；清理后可正常抓包；说明影响范围 | 路径错误或清理后仍抓不到 |

---

## 6. 遗留问题与观察项（均非阻断 Bug）

1. **Python 版本约束**：默认 Python 3.13 无法安装 mitmproxy 10，必须使用 3.11/3.12；README 已明确说明（实测核实）。
2. **pytest 缺失**：两环境均未安装 pytest，测试以 `unittest discover` 执行，全部测试文件均被收集。
3. **`url_hit` 健壮性建议（非 Bug）**：对 `None` 参数不容错；当前调用链保证传 list，建议后续可选增强为 `None` 容错。
4. **默认下载目录差异（设计选择）**：实现为 `~/Videos/wxmp-video-downloader`，PRD Q2 推荐 `./downloads`；属推荐值而非硬性标准，且设置中可修改，记为观察项。
5. **m3u8 进度回调语义（观察项）**：`_download_m3u8` 的 `progress_cb` 传分片序号（如 `2/5`），而 `download_file` 文档描述为字节数；UI 按 `done/total` 比例显示时结果正确，不影响功能，建议后续统一语义。
6. **真实抓包链路未自动化**：mitmproxy TLS 解密、微信客户端识别、证书/代理系统级变更依赖真人环境，已列入 §5 人工验证清单；本次未执行，不宣称通过。

---

## 7. 交付物

- 测试计划：`G:/AI/wxmp-video-downloader/QA测试计划.md`（从备选路径复制）
- 验证报告：`G:/AI/wxmp-video-downloader/QA验证报告.md`（本文档）
- QA 补充测试：`G:/AI/wxmp-video-downloader/tests/test_qa_supplement.py`（11 项）
- 一次性探针：`G:/AI/wxvideo/_qa_probe.py`（非交付测试套件）

---

## 8. 增量复验（针对最新版 4 个文件）

主理人通知工程师在本次验证后又更新了 `app/rules.py`、`tests/test_rules.py`、`tests/test_e2e_offline.py`、`README.md` 四个文件。QA 做针对性增量复验，未全盘重跑。

### 8.1 版本时序核实

| 文件 | 修改时间 | 与上次验证（11:06–11:08）关系 |
|---|---|---|
| `app/rules.py` | 11:02:43 | 早于上次验证 → 上次所读已是最新版 |
| `tests/test_rules.py` | 11:03:05 | 同上 |
| `tests/test_e2e_offline.py` | 11:03:16 | 同上 |
| `README.md` | 11:03:43 | 同上 |

结论：上一轮的 38/38 全量验证已覆盖最新版代码，无需推翻重来。

### 8.2 三个口径用例真实存在性（源码行号实证）

| 口径 | 实现位置 | 用例位置 |
|---|---|---|
| ① url_hit exclude 优先 + include 空通过 | `app/rules.py:119 url_hit()` | `tests/test_rules.py:57 test_url_hit_exclude_priority`、`test_url_hit_include_and_exclude` |
| ② `.ts`/`.m4s` 分片排除（含带 query） | `app/rules.py:184 _is_segment_url()` + `extract_media_urls()` 过滤 | `tests/test_rules.py:99 test_extract_media_urls_excludes_segments` |
| ③ JSONP 三种包裹剥离 | `app/rules.py:169 _strip_jsonp()` / `_JSONP_RE` | `tests/test_rules.py:112 test_extract_media_urls_jsonp`、`tests/test_e2e_offline.py:119 test_jsonp_to_download` |

### 8.3 精确重跑 5 个口径用例

```
... -m unittest -v tests.test_rules.TestRules.test_url_hit_exclude_priority \
  tests.test_rules.TestRules.test_url_hit_include_and_exclude \
  tests.test_rules.TestRules.test_extract_media_urls_excludes_segments \
  tests.test_rules.TestRules.test_extract_media_urls_jsonp \
  tests.test_e2e_offline.TestOfflineE2E.test_jsonp_to_download
```
结果：**Ran 5 tests / OK / 退出码 0**（耗时 0.534s）。

### 8.4 探索性边界变形探测（工程师邀请补充）

| 场景类别 | 探测项 | 结果 |
|---|---|---|
| JSONP 函数名变形 | `window.cb_1(...)`、`_cb$1(...)`、换行后接括号、首尾空格 | 4/4 全部正确提取 |
| 分片 URL 变形 | 大写 `.TS`、带 fragment `#frag`、大写 `.M4S`、query 中含多参数 | 4/4 全部正确排除 |
| 假阳性防护 | 完整媒体名 `a.ts.mp4`（含子串 `.ts` 但非分片） | 正确保留，未误杀 |

**未发现新增缺口，无需工程师补实现。**

### 8.5 README 记录一致性

README「验证记录」记载 `Ran 27 tests / OK / 27/27`，与 QA 实测 discover 收集到的 27 项原生测试一致；三个口径新增用例描述与实际文件一致。

### 8.6 增量复验结论

三个验收口径的实现与用例**真实存在且全部通过**；额外边界变形探测无新缺口。**最终结论不变：全部通过，路由 NoOne。**
