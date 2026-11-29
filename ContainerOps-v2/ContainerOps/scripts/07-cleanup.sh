#!/usr/bin/env bash
# Clean teardown of ContainerOps workloads and observability releases
set -euo pipefail

echo "[*] Removing Helm releases in namespace: observability..."
for rel in tempo fluent-bit loki kps; do
  helm uninstall "$rel" -n observability 2>/dev/null || true
done

echo "[*] Removing namespaces..."
kubectl delete namespace containerops observability chaos-testing --ignore-not-found=true
kubectl delete pv redis-pv --ignore-not-found=true

echo "[OK] Cleanup finished. Run 'minikube stop' or 'minikube delete' if you also want to stop the cluster."
