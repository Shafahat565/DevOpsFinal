#!/usr/bin/env bash
# =============================================================================
# ChainVault FinOps — Azure Ubuntu VM (IaaS) Automated Setup Script
# Follows CSC418 Chapter 5.1 (Ubuntu VM + Nginx) + Docker Compose + Security
#
# Run on a fresh Ubuntu 22.04 LTS Azure VM (inbound ports 22 and 80 open):
#   sudo bash infra/azure-vm-setup.sh <your-github-repo-url>
# =============================================================================
set -euo pipefail

REPO_URL="${1:?Usage: sudo bash infra/azure-vm-setup.sh <github-repo-url>}"
APP_DIR="/opt/chainvault-finops"

echo "==> 1. Updating OS packages and installing Git, Nginx, Docker, Compose"
apt-get update -y
apt-get upgrade -y
apt-get install -y git nginx ca-certificates curl gnupg

if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable docker nginx
systemctl start docker nginx

echo "==> 2. Creating least-privilege service user 'devops'"
if ! id -u devops >/dev/null 2>&1; then
  useradd --create-home --shell /bin/bash devops
fi
usermod -aG docker devops

echo "==> 3. Cloning repository into ${APP_DIR}"
if [ -d "${APP_DIR}/.git" ]; then
  git -C "${APP_DIR}" pull --ff-only
else
  git clone "${REPO_URL}" "${APP_DIR}"
fi
chown -R devops:devops "${APP_DIR}"

echo "==> 4. Generating local .env with random secrets (never committed to Git)"
if [ ! -f "${APP_DIR}/.env" ]; then
  cat > "${APP_DIR}/.env" <<EOF
CV_SECRET_KEY=$(openssl rand -hex 32)
WITNESS_SECRET=$(openssl rand -hex 32)
CV_WITNESS_WRITE_TOKEN=$(openssl rand -hex 16)
CV_WITNESS_READ_TOKEN=$(openssl rand -hex 16)
GRAFANA_USER=admin
GRAFANA_PASSWORD=$(openssl rand -hex 12)
EOF
  chmod 600 "${APP_DIR}/.env"
  chown devops:devops "${APP_DIR}/.env"
fi

echo "==> 5. Starting Docker Compose stack (MongoDB + Witness + Web + Prometheus + Grafana)"
su - devops -c "cd ${APP_DIR} && docker compose up -d --build"

echo "==> 6. Configuring Nginx reverse proxy (HTTP port 80 -> Flask port 5000)"
cat > /etc/nginx/sites-available/chainvault <<'EOF'
server {
    listen 80;
    server_name _;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
EOF
rm -f /etc/nginx/sites-enabled/default
ln -sf /etc/nginx/sites-available/chainvault /etc/nginx/sites-enabled/chainvault
nginx -t
systemctl reload nginx

echo "==> Done! Open http://<AZURE_VM_PUBLIC_IP> in your browser."
