# 云端 Web 版（Linux ECS 分支 `cloud-ecs`）

把解析下载能力部署到阿里云 ECS：本地/手机只需浏览器打开一个 HTML 链接，粘贴视频页链接 → 点解析 → 下载到本机。

> **技术边界（务必先读，与桌面版一致）**
> `#小程序://` 是微信内部口令，**不含视频直链**，云端服务器无法凭它解析出视频。
> 真实地址只在微信客户端实际播放时经网络产生。因此本云服务走的是**逆向接口路线（A）**：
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

## 部署到阿里云 ECS（Linux）

### 1. 准备 ECS
- 系统：CentOS / Ubuntu 均可
- 安全组：放行 **80**（HTTP）；建议后续配 HTTPS 证书放行 443
- 建议给 ECS 实例绑定 **RAM 角色**（含所需权限），避免长期 AK 落盘；本项目代码本身**不需要** AK，AK 只用于你通过阿里云 CLI/SDK 管理 ECS

> **本机 AK 处理方式（已核实，勿改）**：阿里云 AK 不在记忆/环境变量明文保存，而是走本机 DPAPI 加密归档：
> - 密文归档：`<LOCAL_SECRET_REDACTED>`（勿明文落库）
> - 加载脚本：`<LOCAL_SCRIPT_REDACTED>`（dot-source 后注入 `ALIYUN_AK_ID` / `ALIYUN_AK_SECRET` 到当前进程）
> - 调用器：`<LOCAL_SCRIPT_REDACTED>`（AK 只从环境变量读，不打印、不落盘）
> - 用法示例（本机 PowerShell）：
>   ```powershell
>   . <LOCAL_SCRIPT_REDACTED>
>   python <LOCAL_SCRIPT_REDACTED> DescribeInstances --product ecs --region <REGION_REDACTED> PageSize=10
>   ```
> 管理 ECS（查实例/安全组）用上述路径；**部署到 ECS 的应用进程不接触 AK**。

### 2. 上传项目
```bash
# 本地（Windows）用 scp 或 Git 克隆到 ECS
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
浏览器打开 `http://<ECS公网IP>/` → 粘贴链接 → 解析 → 下载。

## 运维命令

```bash
sudo systemctl status wxmp-cloud        # 服务状态
journalctl -u wxmp-cloud -f             # 实时日志
sudo systemctl restart wxmp-cloud       # 重启
curl http://127.0.0.1/api/health        # 健康检查（看 login_ready 是否为 true）
```

## 安全设计

- 凭据只从环境变量读，`.env` 不入库；AK 不写进任何代码
- 下载做**域名白名单**（`ALLOWED_DOMAINS`），防止被当开放代理滥用
- 下载大小上限（默认 2GB）、输入长度上限
- 响应加 `X-Content-Type-Options: nosniff`
- 仅用于下载你有权访问的内容；请勿公网开放给无关人员

## 与桌面版的关系

| 维度 | 桌面版（main 分支） | 云端版（cloud-ecs 分支） |
|---|---|---|
| 运行环境 | Windows 本机 | Linux ECS |
| 获取地址方式 | 本机 MITM 抓包（微信播放一次） | 逆向 analysis 接口 |
| 依赖 | 微信客户端 + 根证书 + 管理员 | 微信登录态 id/code + 服务端签名 |
| 客户端 | exe GUI | 浏览器 HTML |
| 稳定性 | 高（本地抓包真实地址） | 取决于接口与登录态有效性 |

## 出处

同主仓库：技术思路参考 WechatVideoSniffer（xuncv）与 WechatVideoSniffer2.0（kanadeblisst00），签名算法逆向自小程序 `wx190fd86261c66fe7`。详见根目录 README「出处与致谢」节。
