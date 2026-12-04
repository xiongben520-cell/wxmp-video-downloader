#!/usr/bin/env bash
# 阿里云 ECS（Linux）一键部署脚本 —— 在 ECS 上以具备 sudo 权限的用户执行。
# 用法：bash deploy.sh
#
# 前置条件：
#   1. 已把整个项目上传到 ECS（例如 /opt/wxmp-video-downloader）
#   2. 已在项目根目录创建 cloud/.env（参考 cloud/.env.example 填写）
#   3. 安全组已放行 80（HTTP）；若用 HTTPS 还需 443
#   4. 强烈建议用 ECS 绑定的 RAM 角色访问阿里云 API，不要长期 AK 落盘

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

echo "==> [1/6] 安装系统依赖"
if command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update -y
  sudo apt-get install -y python3 python3-venv python3-pip nginx curl
elif command -v yum >/dev/null 2>&1; then
  sudo yum install -y python3 python3-pip nginx curl
else
  echo "未识别的包管理器（仅支持 apt-get/yum），请手动安装 python3/nginx。" >&2
  exit 1
fi

echo "==> [2/6] 创建虚拟环境并安装依赖"
python3 -m venv "$VENV_DIR"
"$VENV_DIR/bin/pip" install --upgrade pip
"$VENV_DIR/bin/pip" install -r "$PROJECT_DIR/cloud/requirements-web.txt"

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
ExecStart=$VENV_DIR/bin/gunicorn -w 2 -b 127.0.0.1:8000 --timeout 120 'cloud.web_app:create_app()'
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
PUBLIC_IP=$(curl -s --max-time 5 http://169.254.169.254/latest/meta-data/public-ipv4 || true)
if [ -n "$PUBLIC_IP" ]; then
  echo "     ECS 公网 IP: $PUBLIC_IP"
  echo "     访问: http://$PUBLIC_IP/"
else
  echo "     健康检查: $(curl -s http://127.0.0.1/api/health)"
fi

echo "==> [6/6] 完成"
echo "服务已部署。浏览器访问 http://<ECS公网IP>/ 即可使用。"
echo "常用命令："
echo "  查看日志: journalctl -u $SERVICE_NAME -f"
echo "  重启服务: sudo systemctl restart $SERVICE_NAME"
echo "  健康检查: curl http://127.0.0.1/api/health"
