# 云端 Web 版（分支 `cloud-ecs`，可自部署）

把解析下载能力部署到**你自己的任意 Linux 服务器**（云主机 / 内网机均可）：本地/手机只需浏览器打开页面，粘贴视频页链接 → 点解析 → 下载到本机。

本项目仓库**不内置任何官方云服务**，也不指向任何部署实例——云端完全由使用者自行部署、自行运维。

> **技术边界（务必先读，与桌面版一致）**
> `#小程序://` 是微信内部口令，**不含视频直链**，服务器无法凭它解析出视频。
> 真实地址只在微信客户端实际播放时经网络产生。因此本服务走的是**逆向接口路线**：
> 调用小程序 `analysis` 接口解析**标准视频页 URL**（抖音/视频号等分享出来的 http 链接）。
> 该接口**硬依赖微信登录态 `id`/`code`**——缺它任何链接都返回 `用户信息为空`。
> 所以"粘贴即下"的前提是服务端配置了**有效的登录态**，且接口未变更。

## 架构

```
浏览器（手机/电脑）
   │ ① 打开 HTML 页面
   │ ② 粘贴视频页 URL → POST /api/parse
   ▼
Nginx (:80) → Gunicorn → Flask
                          │ ③ 魔改 MD5 签名 + 调 analysis 接口
                          │ ④ 提取返回的 fileUrl 等真实地址
                          │ ⑤ POST /api/download 流式代理下载（带微信头）
                          ▼
                     浏览器保存到本机
```

- `signer.py`：魔改 MD5 签名（已与逆向脚本逐字节验证一致）
- `resolver.py`：调用接口 + 提取真实地址 + 结构化错误
- `web_app.py`：Flask 路由（`/`、`/api/health`、`/api/parse`、`/api/download`）
- `templates/index.html`：单页深色 UI，手机/电脑自适应

## HTTP API 接口（供其他开发者对接自己的云）

服务只暴露 4 个 HTTP 接口，前端页面只是这些接口的参考实现。你可以用自己的前端、App 或脚本直接对接：

### 1. `GET /api/health` — 健康检查

```json
{
  "ok": true,
  "service": "wxmp-video-downloader-cloud",
  "login_ready": true,
  "video_ready": true,
  "engine_version": "direct-parse/1.0",
  "time": "2026-12-04T12:00:00"
}
```

### 2. `POST /api/parse` — 解析链接

请求（`Content-Type: application/json`）：

```json
{ "url": "https://v.douyin.com/xxxx/", "timeout": 20 }
```

- `url`：分享链接或口令文本（支持从"复制链接"整段文本中自动提取 URL）
- `quality`（可选）：清晰度偏好，透传给引擎

响应（结构化，失败也返回可读原因）：

```json
{
  "ok": true,
  "kind": "douyin",
  "title": "视频标题",
  "media_urls": ["https://...cdn.../video.mp4"],
  "message": "解析成功",
  "need_login": false
}
```

- `ok=false` 且 `need_login=true`：服务端缺少对应登录态（抖音 Cookie / 视频号 auth.json），按部署文档配置即可。
- 实际可下载地址在 `media_urls`；抖音 CDN 直链约 2 小时过期，解析后请立即下载。

### 3. `POST /api/download` — 流式代理下载

请求：

```json
{
  "url": "<media_urls 中的地址>",
  "filename": "可选，自定义文件名",
  "headers": { "Referer": "可选", "User-Agent": "可选", "Range": "可选" }
}
```

- 响应为二进制文件流（`Content-Disposition: attachment`），浏览器直接保存。
- `headers` 仅接受 **Referer / User-Agent / Range** 三个键（白名单），其余一律忽略，防止 Cookie 等敏感请求头经公网 API 传递。
- 下载地址受**域名白名单**（`ALLOWED_DOMAINS`）与**大小上限**（`MAX_DOWNLOAD_BYTES`，默认 2GB）约束，防开放代理滥用。

### 4. `GET /` — 参考前端

单页 HTML UI，调用上述接口，可直接使用或替换为自己的前端。

## 部署到自己的 Linux 服务器

### 1. 准备服务器
- 系统：主流 Linux 发行版均可（CentOS / Ubuntu / Debian 等），Python ≥ 3.10
- 防火墙/安全组：放行 **80**（HTTP）；建议后续配 HTTPS 证书放行 443
- 本项目代码本身**不需要**任何云平台 AK/密钥；请在你的云控制台用 RAM 角色/最小权限原则管理服务器

### 2. 上传项目
```bash
git clone -b cloud-ecs https://github.com/xiongben520-cell/wxmp-video-downloader.git /opt/wxmp-video-downloader
cd /opt/wxmp-video-downloader
```

### 3. 配置（敏感信息不入库）
```bash
cp cloud/.env.example cloud/.env
vi cloud/.env
```
必填：`WX_USER_ID`、`WX_CODE`（微信登录态）、`FLASK_SECRET`（随机串）。
这几个字段在 `.gitignore` 中已排除，不会被提交到仓库。

### 4. 一键部署
```bash
cd /opt/wxmp-video-downloader
bash cloud/deploy.sh
```
脚本会：装 Python/Nginx → 建 venv 装依赖 → 配 systemd 服务 → 配 Nginx 反代 → 健康检查。

### 5. 访问
浏览器打开 `http://<你的服务器IP或域名>/` → 粘贴链接 → 解析 → 下载。

## 登录态配置（服务端）

| 平台 | 凭据 | 配置方式 |
|---|---|---|
| 视频号 | `auth.json`（桌面版扫码生成） | 放到 `WX_CHANNELS_HOME`（默认 `~/.config/wx-channels/`）目录，权限 0600 |
| 抖音 | Cookie | `cloud/.env` 中 `DOUYIN_COOKIE`（环境变量注入，0600，不入库） |

## 运维命令

```bash
sudo systemctl status wxmp-cloud        # 服务状态
journalctl -u wxmp-cloud -f             # 实时日志
sudo systemctl restart wxmp-cloud       # 重启
curl http://127.0.0.1/api/health        # 健康检查（看 login_ready 是否为 true）
```

## 安全设计

- 凭据只从环境变量读，`.env` 不入库
- 下载做**域名白名单**（`ALLOWED_DOMAINS`），防止被当开放代理滥用
- 下载大小上限（默认 2GB）、输入长度上限
- 响应加 `X-Content-Type-Options: nosniff`
- 仅用于下载你有权访问的内容；请勿公网开放给无关人员

## 与桌面版的关系

| 维度 | 桌面版（main 分支） | 云端版（cloud-ecs 分支） |
|---|---|---|
| 运行环境 | Windows 本机 | 使用者自备的 Linux 服务器 |
| 获取地址方式 | 本机 MITM 抓包（微信播放一次） | 逆向 analysis 接口 |
| 依赖 | 微信客户端 + 根证书 + 管理员 | 微信登录态 id/code + 服务端签名 |
| 客户端 | exe GUI | 浏览器 HTML / 自行对接 API |
| 稳定性 | 高（本地抓包真实地址） | 取决于接口与登录态有效性 |

## 出处

同主仓库：技术思路参考 WechatVideoSniffer（xuncv）与 WechatVideoSniffer2.0（kanadeblisst00），签名算法逆向自小程序 `wx190fd86261c66fe7`。详见根目录 README「出处与致谢」节。
