#!/usr/bin/env bash
# Run once on a fresh Amazon Linux 2023 EC2 instance (t2.micro / t3.micro, free tier).
#   curl -O https://raw.githubusercontent.com/<you>/atlas/main/deploy/ec2-setup.sh && bash ec2-setup.sh
set -euo pipefail

REPO_URL="${REPO_URL:?export REPO_URL=https://github.com/<you>/atlas.git first}"

sudo dnf install -y docker git
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER"

# docker compose plugin
sudo mkdir -p /usr/local/lib/docker/cli-plugins
sudo curl -SL "https://github.com/docker/compose/releases/latest/download/docker-compose-linux-x86_64" \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
sudo chmod +x /usr/local/lib/docker/cli-plugins/docker-compose

# t2/t3.micro has 1 GB RAM: add swap so the frontend image build doesn't get OOM-killed
if ! swapon --show | grep -q swapfile; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
  sudo mkswap /swapfile && sudo swapon /swapfile
fi

[ -d atlas ] || git clone "$REPO_URL" atlas
cd atlas

if [ ! -f .env ]; then
  cp .env.example .env
  sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 16)|" .env
  sed -i "s|^SECRET_KEY=.*|SECRET_KEY=$(openssl rand -hex 32)|" .env
  sed -i "s|^JWT_SECRET_KEY=.*|JWT_SECRET_KEY=$(openssl rand -hex 32)|" .env
  PUBLIC_IP=$(curl -s -H "X-aws-ec2-metadata-token: $(curl -s -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')" http://169.254.169.254/latest/meta-data/public-ipv4)
  sed -i "s|^CORS_ORIGINS=.*|CORS_ORIGINS=http://${PUBLIC_IP}|" .env
  echo ">> .env created. Add ANTHROPIC_API_KEY to it to enable live AI."
fi

sudo docker compose up -d --build
echo ">> Atlas is starting. Open http://<EC2 public IP>/"
