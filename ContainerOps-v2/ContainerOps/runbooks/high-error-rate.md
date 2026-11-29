# Runbook: High5xxErrorRate (> 1% for 2m)

- **Alert Name:** `High5xxErrorRate`
- **Severity:** `critical`
- **PromQL:** `sum by (service, namespace) (rate(http_requests_total{namespace="containerops", status=~"5.."}[5m])) / sum by (service, namespace) (rate(http_requests_total{namespace="containerops"}[5m])) > 0.01`
- **Evaluation:** `for: 2m` (prevents paging on transient 1-second glitches)

---

## 1. Confirm 5xx vs 4xx & Isolate the Failing Service
Run in Prometheus or Grafana Explore to identify which service originated the 5xx errors (downstream failures cascade upward to `api-gateway`):

```promql
sum by (service, endpoint, status) (
  rate(http_requests_total{namespace="containerops", status=~"5.."}[5m])
)
```

> **Key Rule:** Always check the *deepest* failing service first (`inventory-service` -> `order-service` -> `api-gateway`). Fixing the leaf service resolves upstream 502/503 responses.

## 2. Correlate Errors with Loki Logs & Tempo Traces
Query Loki for error records and grab a `trace_id`:

```logql
{namespace="containerops"} | json | status_code >= 500
```

Click the **TraceID** derived field button in Grafana Explore to jump straight into **Grafana Tempo** and inspect the failing span waterfall (check which hop returned `http.status_code=500` or timed out).

## 3. Check for Active Chaos / Fault Injection
In non-production or Chaos testing environments, verify if runtime chaos toggles are active:

```bash
./chaos/native-chaos.sh reset
kubectl get podchaos,networkchaos,stresschaos -A 2>/dev/null || true
```

## 4. Check Redis & Pod Health
```bash
kubectl get pods -n containerops
kubectl exec -n containerops deploy/redis -- redis-cli ping
```

## 5. Rollback if Caused by Recent Deployment
```bash
kubectl rollout undo deployment/<failing-service> -n containerops
```

## 6. Post-Incident Verification
Confirm 5xx error ratio drops below `0.01` (1%) in Prometheus and stays clean for 5 consecutive minutes.
