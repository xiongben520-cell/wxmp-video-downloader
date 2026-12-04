#!/usr/bin/env bash
# Linux 服务器（云主机/自托管均可）一键部署脚本 —— 在服务器上以具备 sudo 权限的用户执行。
# 用法：bash deploy.sh
#
# 前置条件：
#   1. 已把整个项目上传到你的服务器（例如 /opt/wxmp-video-downloader）
#   2. 已在项目根目录创建 cloud/.env（参考 cloud/.env.example 填写）
#   3. 安全组已放行 80（HTTP）；若用 HTTPS 还需 443
#   4. 本项目代码不需要任何云平台 AK/密钥；请用云平台 RAM 角色等最小权限方式管理你的服务器

set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE_NAME="wxmp-cloud"
VENV_DIR="$PROJECT_DIR/.venv-cloud"
ENV_FILE="$PROJECT_DIR/cloud/.env"

echo "==> 项目目录: $PROJECT_DIR"

if [ ! -f "$ENV_FILE" ]; then
  echo "错误：未找到 $ENV_FILE，请先复制 cloud/.env.example 并填写配置。" >&2
  exit 1
fi

echo "==> [1/6] 系统依赖（检测后按需补装，幂等）"
if command -v apt-get >/dev/null 2>&1; then
  MISSING=""
  command -v python3 >/dev/null 2>&1 || MISSING="$MISSING python3"
  dpkg -s python3-venv >/dev/null 2>&1 || MISSING="$MISSING python3-venv"
  command -v pip3 >/dev/null 2>&1 || MISSING="$MISSING python3-pip"
  command -v nginx >/dev/null 2>&1 || MISSING="$MISSING nginx"
  command -v curl >/dev/null 2>&1 || MISSING="$MISSING curl"
  if [ -n "$MISSING" ]; then
    sudo apt-get update -y && sudo apt-get install -y $MISSING
  else
    echo "    系统依赖齐备，跳过安装"
  fi
elif command -v yum >/dev/null 2>&1; then
  command -v python3 >/dev/null 2>&1 || sudo yum install -y python3
  command -v pip3 >/dev/null 2>&1 || sudo yum install -y python3-pip
  command -v nginx >/dev/null 2>&1 || sudo yum install -y nginx
  command -v curl >/dev/null 2>&1 || sudo yum install -y curl
else
  echo "未识别的包管理器（仅支持 apt-get/yum），请手动安装 python3/nginx。" >&2
  exit 1
fi

echo "==> [2/6] 创建虚拟环境并安装依赖（解析引擎与 Web 分开装，无 mitmproxy）"
python3 -m venv "$VENV_DIR"
"$VENV_DIR/bin/pip" install --upgrade pip
"$VENV_DIR/bin/pip" install -r "$PROJECT_DIR/cloud/requirements-web.txt"
"$VENV_DIR/bin/pip" install -r "$PROJECT_DIR/cloud/requirements-parse.txt"
"$VENV_DIR/bin/pip" check || echo "警告：pip check 有冲突，请排查后再启动" >&2

echo "==> [2.5/6] 元宝凭据 0600 注入校验（不读内容、不打印任何 Cookie）"
AUTH_HOME="${WX_CHANNELS_HOME:-$HOME/.config/wx-channels}"
AUTH_FILE="$AUTH_HOME/auth.json"
if [ -f "$AUTH_FILE" ]; then
  CURRENT_PERM=$(stat -c "%a" "$AUTH_FILE" 2>/dev/null || echo "?")
  if [ "$CURRENT_PERM" != "600" ]; then
    chmod 600 "$AUTH_FILE"
    echo "    已将 auth.json 权限从 $CURRENT_PERM 修正为 600"
  else
    echo "    auth.json 存在且权限 600，视频号解析可用"
  fi
else
  echo "警告：未找到 $AUTH_FILE，视频号解析将返回 need_login（服务仍可启动）" >&2
fi
CURRENT_ENV_PERM=$(stat -c "%a" "$ENV_FILE" 2>/dev/null || echo "?")
if [ "$CURRENT_ENV_PERM" != "600" ]; then
  chmod 600 "$ENV_FILE"
  echo "    已将 .env 权限修正为 600"
fi

echo "==> [3/6] 配置 systemd 服务"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
sudo tee "$SERVICE_FILE" > /dev/null <<EOF
[Unit]
Description=WXMP Video Downloader Cloud
After=network.target

[Service]
Type=simple
User=$(whoami)
WorkingDirectory=$PROJECT_DIR
EnvironmentFile=$ENV_FILE
ExecStart=$VENV_DIR/bin/gunicorn -w 2 -b 127.0.0.1:8000 --timeout 180 'cloud.web_app:create_app()'
Restart=on-failure
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable "$SERVICE_NAME"
sudo systemctl restart "$SERVICE_NAME"
sleep 2
if ! sudo systemctl is-active --quiet "$SERVICE_NAME"; then
  echo "错误：服务启动失败，请查看 journalctl -u $SERVICE_NAME -n 50" >&2
  exit 1
fi
echo "    服务状态: $(sudo systemctl is-active "$SERVICE_NAME")"

echo "==> [4/6] 配置 Nginx 反向代理"
NGINX_CONF="/etc/nginx/conf.d/${SERVICE_NAME}.conf"
# Ubuntu 自带 sites-enabled/default 占用 80 端口 default_server；
# 备份必须移出 sites-enabled（nginx 会加载目录内所有文件），rollback.sh 可恢复
UBUNTU_DEFAULT="/etc/nginx/sites-enabled/default"
UBUNTU_BAK="/etc/nginx/default.bak.wxmp"
if [ -f "$UBUNTU_DEFAULT" ] && grep -q "default_server" "$UBUNTU_DEFAULT" 2>/dev/null; then
  sudo mv "$UBUNTU_DEFAULT" "$UBUNTU_BAK"
  echo "    已备份并禁用 Ubuntu 默认站点（备份：$UBUNTU_BAK）"
fi
sudo tee "$NGINX_CONF" > /dev/null <<'EOF'
server {
    listen 80 default_server;
    server_name _;

    client_max_body_size 2m;
    proxy_read_timeout 300s;
    proxy_buffering off;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
EOF
sudo nginx -t
sudo systemctl restart nginx

echo "==> [5/6] 健康检查"
HEALTH=$(curl -fsS --max-time 8 http://127.0.0.1/api/health || echo "HEALTH_FAIL")
echo "    /api/health: $HEALTH"
if [ "$HEALTH" = "HEALTH_FAIL" ]; then
  echo "错误：健康检查失败，请查看 journalctl -u $SERVICE_NAME -n 50" >&2
  exit 1
fi
echo "    公网访问: http://<你的服务器公网IP或域名>/（部署完成后用此地址访问）"

echo "==> [6/6] 完成"
echo "服务已部署。浏览器访问 http://<你的服务器公网IP或域名>/ 即可使用。"
echo "常用命令："
echo "  查看日志: journalctl -u $SERVICE_NAME -f"
echo "  重启服务: sudo systemctl restart $SERVICE_NAME"
echo "  健康检查: curl http://127.0.0.1/api/health"
