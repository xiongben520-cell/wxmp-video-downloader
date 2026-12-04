# 安全审查人工清单（git push 前门禁之二）

> 规则：`tools/security_scan.py` 脚本 PASS **且** 本清单逐项人工确认后，才允许 `git push`。
> 任一未确认即停止上传。清单与脚本共同构成双重门禁（用户硬性要求）。

## 门禁记录

| 项 | 结论 | 日期 | 执行人 |
|---|---|---|---|
| security_scan.py（全仓库） | ☐ PASS / ☐ FAIL | | |
| security_scan.py --staged（暂存区） | ☐ PASS / ☐ FAIL | | |
| 本清单 7 项人工确认 | ☐ 全过 / ☐ 有未确认 | | |

## 人工确认项

1. **阿里云 AK**：AK 仅存在于本机 DPAPI 加密归档（`<LOCAL_SECRET_REDACTED>`）与进程内存；代码、文档、日志、聊天记录零明文。若曾在对话中明文出现，须提醒用户在阿里云控制台**轮换该 AK**。
   - ☐ 确认
2. **元宝登录态（视频号 Cookie）**：auth.json 仅存在于用户本机家目录 / ECS 服务账号家目录（0600）；只经 0600 的 `cloud/.env`（EnvironmentFile）注入路径；仓库、日志、`raw` 字段零明文。
   - ☐ 确认
3. **抖音 Cookie**：`DOUYIN_COOKIE` 仅经环境变量注入、服务端内存使用；未写入仓库/测试夹具/日志。
   - ☐ 确认
4. **网络边界**：`/api/download` 域名白名单未被放宽；`MAX_DOWNLOAD_BYTES`/`MAX_CONTENT_LENGTH` 上限保留；`/api/download` 请求头白名单（Referer/User-Agent/Range）未被突破；ECS 安全组仅放行必要端口。
   - ☐ 确认
5. **依赖隔离**：云端 venv 未安装 mitmproxy（无 h11 冲突）；requirements 拆分正确；`pip check` 通过。
   - ☐ 确认
6. **脚本报告复核**：`security_report.json` 的 `verdict=PASS`；所有 `whitelisted` 命中已逐条人工复核（当前仅 `cloud/signer.py` 逆向公开常量适用）。
   - ☐ 确认
7. **授权与声明**：README 授权范围与合法使用声明已更新；wx-downloader（MIT + Commons Clause）许可声明已保留。
   - ☐ 确认

## 违规处置

- 脚本 FAIL：禁止 push，先修复命中项再重扫。
- 清单任一项无法确认：禁止 push，升级给仓库所有者决策。
- 事后发现泄露：立即在对应平台（阿里云/微信/抖音）作废凭据，git 历史需要时用 `git filter-repo` 清洗。
