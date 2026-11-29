#!/usr/bin/env bash
# Lightweight Minikube Chaos Toolkit (zero extra operator RAM required)
# Usage:
#   ./chaos/native-chaos.sh pod-kill      -> Hard-kills one order-service pod (--grace-period=0 --force)
#   ./chaos/native-chaos.sh error-burst   -> Injects 15% HTTP 500 errors on order-service
#   ./chaos/native-chaos.sh latency       -> Injects 600ms latency on inventory-service
#   ./chaos/native-chaos.sh reset         -> Clears all injected faults across all services

set -euo pipefail

ACTION="${1:-help}"
NS="containerops"

set_chaos() {
  local svc="$1"
  local port="$2"
  local err="$3"
  local lat="$4"
  echo "[*] Configuring chaos on ${svc}: error_rate=${err}, latency_ms=${lat}"
  for pod in $(kubectl get pods -n "$NS" -l "app=${svc}" -o jsonpath='{.items[*].metadata.name}'); do
    kubectl exec -n "$NS" "$pod" -- python -c "
import urllib.request, json
req = urllib.request.Request(
    'http://127.0.0.1:${port}/chaos',
    data=json.dumps({'error_rate': ${err}, 'latency_ms': ${lat}}).encode(),
    headers={'Content-Type': 'application/json'},
    method='POST'
)
print('${pod}:', urllib.request.urlopen(req, timeout=3).read().decode())
"
  done
}

case "$ACTION" in
  pod-kill)
    POD=$(kubectl get pods -n "$NS" -l app=order-service -o jsonpath='{.items[0].metadata.name}')
    echo "[!] Hard-killing pod ${POD} with --grace-period=0 --force (simulating OOMKill/crash)..."
    kubectl delete pod -n "$NS" "$POD" --grace-period=0 --force
    echo "[*] Watching Kubernetes ReplicaSet self-healing..."
    kubectl get pods -n "$NS" -l app=order-service -w --request-timeout=25s || true
    ;;
  error-burst)
    set_chaos "order-service" 8001 0.15 0
    echo "[!] 15% HTTP 500 error injection active on order-service."
    echo "    Keep traffic running for 2.5 minutes to trigger High5xxErrorRate (>1% for 2m)."
    echo "    Run './chaos/native-chaos.sh reset' when done."
    ;;
  latency)
    set_chaos "inventory-service" 8002 0.0 600
    echo "[!] 600ms latency injection active on inventory-service."
    echo "    Run './chaos/native-chaos.sh reset' when done."
    ;;
  reset)
    set_chaos "api-gateway" 8000 0.0 0
    set_chaos "order-service" 8001 0.0 0
    set_chaos "inventory-service" 8002 0.0 0
    echo "[OK] All injected faults cleared."
    ;;
  *)
    echo "Usage: $0 {pod-kill|error-burst|latency|reset}"
    exit 1
    ;;
esac
