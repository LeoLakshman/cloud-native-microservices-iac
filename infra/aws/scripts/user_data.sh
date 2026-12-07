#!/usr/bin/env bash
set -euo pipefail

dnf update -y || apt-get update -y
if command -v dnf >/dev/null 2>&1; then
  dnf install -y docker
  systemctl enable --now docker
else
  apt-get install -y docker.io docker-compose-plugin
  systemctl enable --now docker
fi

mkdir -p /opt/microservices
cat <<'EOF' > /opt/microservices/bootstrap.env
APP_ENV=production
LOG_LEVEL=INFO
EOF
