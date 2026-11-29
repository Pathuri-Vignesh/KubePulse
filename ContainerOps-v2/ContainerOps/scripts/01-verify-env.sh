#!/usr/bin/env bash
# Phase 1: CentOS VMware Workstation Environment Audit
set -euo pipefail

echo "=============================================="
echo " ContainerOps - Phase 1 Environment Audit"
echo "=============================================="

echo -e "\n[1] OS & Kernel:"
grep -E '^(NAME|VERSION)=' /etc/os-release || true
uname -r

echo -e "\n[2] Hardware Resources:"
echo "vCPUs: $(nproc)"
free -h | awk 'NR==1 || NR==2 {print}'
df -h / | awk 'NR==1 || NR==2 {print}'

echo -e "\n[3] Security & System States:"
echo "SELinux:   $(command -v getenforce >/dev/null && getenforce || echo 'N/A')"
echo "Firewalld: $(systemctl is-active firewalld 2>/dev/null || echo 'inactive')"

echo -e "\n[4] Outbound Connectivity:"
for url in https://github.com https://hub.docker.com; do
  status=$(curl -sIo /dev/null -w "%{http_code}" --max-time 5 "$url" || echo "FAIL")
  printf "  %-28s -> HTTP %s\n" "$url" "$status"
done

echo -e "\n[5] DevOps CLI Toolchain:"
for cmd in git curl wget jq tar conntrack docker kubectl minikube helm python3; do
  if command -v "$cmd" >/dev/null 2>&1; then
    printf "  [OK]      %-10s -> %s\n" "$cmd" "$(command -v "$cmd")"
  else
    printf "  [MISSING] %-10s\n" "$cmd"
  fi
done

echo -e "\n=============================================="
echo " Recommended VM Specs: >= 4 vCPUs, >= 8GB RAM (12GB ideal), >= 30GB free disk"
echo "=============================================="
