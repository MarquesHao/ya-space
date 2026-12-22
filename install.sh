#!/usr/bin/env bash
# 芽空间中心一键部署（Debian/Ubuntu）
# 用法：先把域名 DNS 解析到本机，然后：
#   sudo DOMAIN=center.example.com bash install.sh
# 只需改 DOMAIN 一处。脚本可重复运行（幂等），不会清数据。
set -euo pipefail

DOMAIN="${DOMAIN:-}"
if [ -z "$DOMAIN" ]; then
  echo "请先设置域名，例如：sudo DOMAIN=center.example.com bash install.sh" >&2
  exit 1
fi
if [ "$(id -u)" -ne 0 ]; then
  echo "请用 root 或 sudo 运行。" >&2
  exit 1
fi

APP_DIR=/srv/ya-center-app
DATA_DIR=/srv/ya-center-data
SRC_DIR="$(cd "$(dirname "$0")" && pwd)/center"
export DEBIAN_FRONTEND=noninteractive

echo "==> 安装依赖（python3 + Caddy）"
apt-get update -qq
apt-get install -y -qq python3 curl gnupg debian-keyring debian-archive-keyring apt-transport-https >/dev/null
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
    > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -qq
  apt-get install -y -qq caddy >/dev/null
fi

echo "==> 部署中心代码到 $APP_DIR"
install -d "$APP_DIR" "$DATA_DIR" "$DATA_DIR/media" "$DATA_DIR/backups"
cp "$SRC_DIR/app.py" "$SRC_DIR/cli.py" "$SRC_DIR/backup.py" "$SRC_DIR/index.html" "$APP_DIR/"

echo "==> systemd 服务 ya-center"
cat > /etc/systemd/system/ya-center.service <<EOF
[Unit]
Description=Ya Space Center
After=network.target

[Service]
WorkingDirectory=$APP_DIR
Environment=YA_DATA_DIR=$DATA_DIR
Environment=YA_PORT=8787
Environment=YA_PUBLIC_BASE=https://$DOMAIN
ExecStart=/usr/bin/python3 $APP_DIR/app.py
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/systemd/system/ya-center-backup.service <<EOF
[Unit]
Description=Ya Space Center daily backup

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 $APP_DIR/backup.py
EOF

cat > /etc/systemd/system/ya-center-backup.timer <<'EOF'
[Unit]
Description=Daily Ya Space Center backup

[Timer]
OnCalendar=daily
Persistent=true

[Install]
WantedBy=timers.target
EOF

echo "==> Caddy 反代 $DOMAIN（自动 HTTPS 证书）"
if [ -f /etc/caddy/Caddyfile ] && ! grep -q "$DOMAIN" /etc/caddy/Caddyfile; then
  cp /etc/caddy/Caddyfile "/etc/caddy/Caddyfile.bak-$(date +%Y%m%d%H%M%S)"
  echo "    原 Caddyfile 已备份"
fi
cat > /etc/caddy/Caddyfile <<EOF
$DOMAIN {
	handle /health {
		reverse_proxy 127.0.0.1:8787
	}
	handle /api/* {
		reverse_proxy 127.0.0.1:8787
	}
	handle /media/* {
		root * $DATA_DIR
		file_server
	}
	handle {
		root * $APP_DIR
		file_server
	}
	encode gzip
}
EOF

systemctl daemon-reload
systemctl enable --now ya-center.service >/dev/null
systemctl restart ya-center.service
systemctl enable --now ya-center-backup.timer >/dev/null
systemctl restart caddy

sleep 3
echo "==> 健康检查"
curl -fsS "https://$DOMAIN/health" && echo
echo "完成。生成第一个邀请码：cd $APP_DIR && python3 cli.py invite"
