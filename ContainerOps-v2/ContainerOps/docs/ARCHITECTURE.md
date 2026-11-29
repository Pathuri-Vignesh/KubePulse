# ContainerOps Architecture & Telemetry Deep Dive

## 1. Service-to-Service Communication Flow
When a client calls `POST http://containerops.local/api/orders`:
1. **NGINX Ingress Controller** routes `containerops.local` to the `api-gateway` ClusterIP Service (`:8000`).
2. **`api-gateway`** starts an OpenTelemetry root span (`trace_id`), logs the request as JSON with `trace_id`, increments `http_requests_total`, and forwards the order over HTTP to `order-service:8001` with `traceparent` W3C headers injected automatically by `HTTPXClientInstrumentor`.
3. **`order-service`** extracts the parent span, creates a child span, calls `inventory-service:8002/reserve`, and persists the confirmed order into **Redis (`:6379`)** backed by a PersistentVolumeClaim (`redis-pvc`).
4. **`inventory-service`** atomically decrements SKU stock in Redis (`HINCRBY`), updates the `inventory_stock_level` Prometheus gauge, and returns unit price + remaining stock.
5. Every span from all 3 services flows asynchronously via `BatchSpanProcessor` to **OpenTelemetry Collector (`:4317`)**, which batches and forwards traces to **Grafana Tempo**.

---

## 2. Three Pillars + Alerting Data Flows

### Pillar 1: Metrics (Pull Model)
- **Instrumentation:** `services/shared/metrics.py` exposes `/metrics` using `prometheus-client`.
- **Route Normalization:** Endpoints are labeled using FastAPI route templates (`/orders/{order_id}`) instead of raw UUID URLs (`/orders/ORD-1A2B3C4D`) to prevent Prometheus high-cardinality memory exhaustion.
- **Discovery:** `monitoring/servicemonitors/containerops-servicemonitor.yaml` instructs Prometheus Operator to scrape all Services in namespace `containerops` carrying label `metrics: enabled` every `15s`.

### Pillar 2: Centralized Logging (Push Model)
- **Emission:** Every service logs single-line JSON to `stdout` via `services/shared/json_logger.py`.
- **Collection:** Fluent Bit runs as a `DaemonSet`, tails `/var/log/containers/*containerops*.log`, enriches entries with Kubernetes pod/namespace/app metadata via the K8s API filter, and pushes to Loki (`http://loki.observability.svc.cluster.local:3100`).
- **Correlation:** Because every log line includes `"trace_id": "<32-hex>"`, Grafana's Loki datasource `derivedFields` regex extracts `trace_id` and creates a one-click link to open that exact trace in Tempo.

### Pillar 3: Distributed Tracing (Push Model)
- **SDK:** `services/shared/tracer.py` configures `TracerProvider` + `BatchSpanProcessor` + `OTLPSpanExporter`.
- **Collector:** `tracing/otel-collector.yaml` protects cluster memory with `memory_limiter` (`256 MiB`) and batches spans before exporting to Tempo (`tempo.observability.svc.cluster.local:4317`).
- **Reverse Correlation:** Grafana's Tempo datasource `tracesToLogsV2` executes `{namespace="containerops"} |= "$${__span.traceId}"` against Loki directly from any span.

### Pillar 4: SLOs & Alerting
- **Primary Alert (`High5xxErrorRate`):**
  ```promql
  (
    sum by (service, namespace) (rate(http_requests_total{namespace="containerops", status=~"5.."}[5m]))
    /
    sum by (service, namespace) (rate(http_requests_total{namespace="containerops"}[5m]))
  ) > 0.01
  and
  sum by (service, namespace) (rate(http_requests_total{namespace="containerops"}[5m])) > 0.05
  ```
  - **Why the second `and ... > 0.05` guard?** Without a minimum traffic guard, 1 single failed curl request during an idle night equals a 100% error rate and causes false-positive paging.
  - **Evaluation window (`[5m]`):** Smooths out scrape jitter across `15s` intervals.
  - **Alert duration (`for: 2m`):** Condition must stay true continuously for 2 full minutes before transitioning from `Pending` to `Firing`.
- **Why Loki + Tempo instead of ELK on a local VM?**
  Loki indexes only labels (not full-text inverted indexes like Elasticsearch), cutting local RAM usage from ~4–6 GB down to ~350 MB while offering native Grafana Trace-to-Log correlation.
