#!/usr/bin/env bash
# Phase 1-3: Install Docker Engine, kubectl, Minikube, and Helm on CentOS 7/8/9
set -euo pipefail

PKG_MGR=$(command -v dnf || command -v yum)
echo "[*] Detected package manager: $PKG_MGR"

echo "[1/5] Installing base utilities..."
sudo "$PKG_MGR" install -y git curl wget tar jq conntrack-tools ca-certificates yum-utils

echo "[2/5] Installing Docker Engine from official CentOS repository..."
if ! command -v docker >/dev/null 2>&1; then
  sudo yum-config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
  sudo "$PKG_MGR" install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
sudo systemctl enable --now docker
sudo usermod -aG docker "$USER" || true

echo "[3/5] Installing kubectl..."
if ! command -v kubectl >/dev/null 2>&1; then
  KUBECTL_VER=$(curl -L -s https://dl.k8s.io/release/stable.txt)
  curl -LO "https://dl.k8s.io/release/${KUBECTL_VER}/bin/linux/amd64/kubectl"
  sudo install -o root -g root -m 0755 kubectl /usr/local/bin/kubectl
  rm -f kubectl
fi

echo "[4/5] Installing Minikube..."
if ! command -v minikube >/dev/null 2>&1; then
  curl -LO https://storage.googleapis.com/minikube/releases/latest/minikube-linux-amd64
  sudo install minikube-linux-amd64 /usr/local/bin/minikube
  rm -f minikube-linux-amd64
fi

echo "[5/5] Installing Helm 3..."
if ! command -v helm >/dev/null 2>&1; then
  curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
fi

echo ""
echo "[OK] Installation complete!"
echo "IMPORTANT: Run 'newgrp docker' or log out and back in so Docker works without sudo."
