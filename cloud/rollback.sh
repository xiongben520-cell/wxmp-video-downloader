#!/usr/bin/env bash
# 云端服务回滚脚本：恢复配置备份 + 切回旧 venv + 重启服务。
# 用法：bash rollback.sh
set -euo pipefail

SERVICE_NAME="wxmp-cloud"
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
NGINX_CONF="/etc/nginx/conf.d/${SERVICE_NAME}.conf"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

echo "==> 回滚开始"
# 1) 恢复配置备份（存在才恢复）
for f in "$PROJECT_DIR/cloud/deploy.sh" "$NGINX_CONF" "$SERVICE_FILE" \
         "/etc/nginx/sites-enabled/default.bak.wxmp"; do
  if [ -f "${f}.bak" ]; then
    cp "${f}.bak" "$f"
    echo "    已恢复 ${f}"
  fi
done
# 恢复 Ubuntu 默认站点（若被本部署禁用）
UBUNTU_DEFAULT="/etc/nginx/sites-enabled/default"
UBUNTU_BAK="/etc/nginx/default.bak.wxmp"
if [ ! -f "$UBUNTU_DEFAULT" ] && [ -f "$UBUNTU_BAK" ]; then
  sudo mv "$UBUNTU_BAK" "$UBUNTU_DEFAULT"
  echo "    已恢复 Ubuntu 默认站点"
fi

# 2) 切回旧 venv（存在才切换）
OLD_VENV="$PROJECT_DIR/.venv-cloud-old"
if [ -d "$OLD_VENV" ]; then
  CUR="$PROJECT_DIR/.venv-cloud"
  [ -d "$CUR" ] && mv "$CUR" "$PROJECT_DIR/.venv-cloud-broken"
  mv "$OLD_VENV" "$CUR"
  echo "    已切回旧虚拟环境"
else
  echo "    无旧虚拟环境备份，沿用当前 venv"
fi

# 3) 重启服务
sudo systemctl daemon-reload || true
sudo systemctl restart "$SERVICE_NAME"
sleep 2
HEALTH=$(curl -fsS --max-time 8 http://127.0.0.1/api/health || echo "HEALTH_FAIL")
echo "    /api/health: $HEALTH"
if [ "$HEALTH" = "HEALTH_FAIL" ]; then
  echo "警告：回滚后健康检查仍失败，请排查 journalctl -u $SERVICE_NAME" >&2
  exit 1
fi
echo "==> 回滚完成"
