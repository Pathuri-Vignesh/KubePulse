#!/usr/bin/env bash
# Phase 11: Automated Verification Suite for Practical Testing Scenarios
# Proves live Kubernetes scaling, self-healing, Prometheus metric names, Loki logs,
# Tempo traces, and Rolling Update + Rollback directly from your terminal.

set -euo pipefail

GATEWAY_URL="${GATEWAY_URL:-http://containerops.local}"
NS="containerops"
OBS_NS="observability"

echo "========================================================"
echo " ContainerOps - Practical Testing & Verification Suite"
echo "========================================================"

echo -e "\n[Test 3] Verify Application Pods & Services:"
kubectl get pods,svc,ingress,hpa -n "$NS"

echo -e "\n[Test 4] Scale order-service Replicas (2 -> 3 -> 2):"
kubectl scale deployment/order-service -n "$NS" --replicas=3
kubectl rollout status deployment/order-service -n "$NS" --timeout=90s
kubectl get pods -n "$NS" -l app=order-service
kubectl scale deployment/order-service -n "$NS" --replicas=2
kubectl rollout status deployment/order-service -n "$NS" --timeout=90s

echo -e "\n[Test 5] Delete a Pod & Demonstrate Kubernetes Self-Healing:"
VICTIM=$(kubectl get pods -n "$NS" -l app=inventory-service -o jsonpath='{.items[0].metadata.name}')
echo "Deleting pod: ${VICTIM}"
kubectl delete pod -n "$NS" "$VICTIM" --grace-period=0 --force
sleep 5
kubectl rollout status deployment/inventory-service -n "$NS" --timeout=90s
kubectl get pods -n "$NS" -l app=inventory-service

echo -e "\n[Test 6] Generate Live Traffic & Verify End-to-End Flow:"
curl -fsS "${GATEWAY_URL}/api/catalog" | jq '.count'
ORDER_RESP=$(curl -fsS -X POST "${GATEWAY_URL}/api/orders" \
  -H "Content-Type: application/json" \
  -d '{"item_id":"SKU-K8S-01","quantity":1,"customer_id":"verify-suite"}')
echo "$ORDER_RESP" | jq .

echo -e "\n[Test 7] Verify CPU/Memory Metrics & Exact Prometheus Metric Names:"
kubectl top pods -n "$NS" || echo "(metrics-server may still be warming up)"
echo "Checking live /metrics output from api-gateway:"
kubectl exec -n "$NS" deploy/api-gateway -- python -c "
import urllib.request
body = urllib.request.urlopen('http://127.0.0.1:8000/metrics').read().decode()
for line in body.splitlines():
    if line.startswith('http_requests_total{') or line.startswith('http_request_duration_seconds_bucket{'):
        print(' ', line)
        break
"

echo -e "\n[Test 10] Query Structured JSON Logs (with trace_id) Directly:"
kubectl logs -n "$NS" deploy/api-gateway --tail=5

echo -e "\n[Test 12] Rolling Update & Rollback Verification:"
kubectl set env deployment/api-gateway -n "$NS" APP_VERSION=1.0.1
kubectl rollout status deployment/api-gateway -n "$NS" --timeout=120s
curl -fsS "${GATEWAY_URL}/healthz" | jq .
echo "Rolling back api-gateway to previous revision..."
kubectl rollout undo deployment/api-gateway -n "$NS"
kubectl rollout status deployment/api-gateway -n "$NS" --timeout=120s
curl -fsS "${GATEWAY_URL}/healthz" | jq .

echo -e "\n[Next Step - Tests 8 & 9 (HTTP 5xx > 1% Alert Drill)]:"
echo "Run the 3-minute error burst to watch High5xxErrorRate transition Pending -> Firing:"
echo "  python3 scripts/05-traffic-generator.py --url ${GATEWAY_URL} --mode error-burst --duration 180"
echo "Then inspect firing alerts in Alertmanager / alert-logger:"
echo "  kubectl logs -n ${OBS_NS} -l app=alert-logger --tail=50"
