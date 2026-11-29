# Portfolio Evidence, Resume Bullets & Interview Preparation

## 1. Screenshots & Evidence Checklist (Save in `screenshots/`)
Capture these 10 artifacts to prove hands-on execution in your GitHub README:
- [ ] `01-docker-build-push.png` — `docker images` and Docker Hub repository showing custom `1.0.0` images.
- [ ] `02-k8s-cluster-healthy.png` — `kubectl get all,ingress,pvc,hpa -n containerops` showing all pods `Running`.
- [ ] `03-self-healing-pod-kill.png` — Terminal showing `kubectl delete pod --grace-period=0 --force` and immediate ReplicaSet recreation.
- [ ] `04-rolling-update-rollback.png` — `kubectl rollout history` and `kubectl rollout undo` output.
- [ ] `05-prometheus-targets.png` — Prometheus UI `/targets` showing all 3 ContainerOps services `UP`.
- [ ] `06-grafana-red-slo-dashboard.png` — Live RED metrics, p50/p95/p99 latency, and SLO error budget gauge.
- [ ] `07-grafana-k8s-resources.png` — Pod CPU/Memory consumption and replica count under load.
- [ ] `08-alert-firing-5xx.png` — Prometheus & Alertmanager showing `High5xxErrorRate` in **FIRING** state + `alert-logger` JSON webhook output.
- [ ] `09-loki-error-logs.png` — Grafana Explore (Loki) showing structured JSON error logs with extracted `trace_id`.
- [ ] `10-tempo-distributed-trace.png` — Grafana Explore (Tempo) waterfall trace spanning `api-gateway -> order-service -> inventory-service` with **Logs for this span** open.

---

## 2. Resume-Ready Project Description

**ContainerOps — Docker-Driven Kubernetes & Cloud-Native Observability Platform** *(GitHub Link)*
*Tech Stack: Docker, Kubernetes (Minikube), Helm, FastAPI, Redis, Prometheus, Grafana, Loki, Fluent Bit, OpenTelemetry, Tempo, Alertmanager, Linux (CentOS)*

* Architected and containerized a 3-tier microservices order platform (`api-gateway`, `order-service`, `inventory-service`, Redis) using hardened multi-stage non-root Dockerfiles with health checks, publishing versioned OCI images to Docker Hub and deploying on Kubernetes with zero-downtime rolling updates (`maxUnavailable: 0`), PVCs, NGINX Ingress, and CPU-based HPA.
* Engineered an end-to-end observability pipeline via Helm (`kube-prometheus-stack`, Loki, Fluent Bit DaemonSet, OpenTelemetry Collector, Grafana Tempo), embedding W3C `trace_id` into structured JSON logs to enable one-click Log-to-Trace root-cause correlation.
* Implemented verified RED metrics (`http_requests_total`, custom latency histogram buckets), 99.5% Availability / 500ms p99 Latency SLO recording rules, Alertmanager severity routing/inhibition, and automated HTTP 5xx (>1% for 2m) alerting validated through fault injection and `gracePeriod: 0` pod-kill chaos experiments.

---

## 3. High-Impact DevOps / SRE Interview Q&A

**Q1: Why did you set `maxUnavailable: 0` and `maxSurge: 1` in your Kubernetes Deployments?**
> On a 2-replica service, `maxUnavailable: 1` immediately removes 50% of serving capacity during a rollout. Setting `maxUnavailable: 0` with `maxSurge: 1` guarantees Kubernetes starts a 3rd pod and waits for its `/readyz` probe to succeed before terminating an existing pod, achieving true zero-downtime deploys.

**Q2: How did you verify your Prometheus alerting query instead of guessing metric names?**
> We instrumented all services explicitly in `services/shared/metrics.py` with route-template labels (`endpoint="/orders/{order_id}"`) to avoid high-cardinality explosions, verified live output on `/metrics` and Prometheus `/api/v1/query`, and added a minimum traffic guard (`> 0.05 rps`) so low-traffic edge cases don't trigger false pages.

**Q3: Why use `BatchSpanProcessor` instead of `SimpleSpanProcessor` in OpenTelemetry?**
> `SimpleSpanProcessor` exports every span synchronously on the request thread, adding network RTT directly to user-facing tail latency (p99). `BatchSpanProcessor` queues spans in memory and flushes asynchronously in batches, keeping telemetry off the hot request path.

**Q4: How does Log-to-Trace correlation actually work under the hood in your stack?**
> Every request creates or propagates a W3C `traceparent` header via OpenTelemetry. Our custom `OTelJsonFormatter` in `json_logger.py` reads `trace.get_current_span().get_span_context()` and injects `trace_id` into every stdout JSON log line. Fluent Bit ships those logs to Loki, and Grafana's Loki datasource uses a regex `derivedFields` rule on `"trace_id"` to render a direct hyperlink into Tempo—while Tempo's `tracesToLogsV2` queries Loki back by `traceId`.

**Q5: Explain Alertmanager `group_wait` and inhibition rules in your setup.**
> Critical alerts use `group_wait: 10s` for rapid escalation, while default/warning alerts use `30s` to batch related symptoms into one notification. Our `inhibit_rules` suppress `severity="warning"` alerts (like `HighLatencyP99`) when a `severity="critical"` alert (like `ServiceDown` or `High5xxErrorRate`) is already firing for the same `service` and `namespace`, reducing alert fatigue.

**Q6: Why test pod self-healing with `gracePeriod: 0`?**
> Normal `kubectl delete pod` sends `SIGTERM` and lets the app finish in-flight requests cleanly. Real crashes (OOMKill, kernel panic, VM freeze) terminate processes instantaneously. Using `--grace-period=0 --force` proves that readiness probes, kube-proxy endpoint updates, and ReplicaSet reconciliation recover cleanly under sudden failure.

**Q7: Explain the difference between SLI, SLO, Error Budget, and Burn Rate.**
> - **SLI (Indicator):** The measured metric, e.g., ratio of non-5xx requests (`99.7%`).
> - **SLO (Objective):** The reliability target over a window, e.g., `99.5%` over 30 days.
> - **Error Budget:** `100% - SLO = 0.5%` allowable unreliability.
> - **Burn Rate:** How fast you consume that budget. At a `14.4x` burn rate (`7.2%` error rate against a `0.5%` budget), you burn 2% of your entire monthly budget in just 1 hour and exhaust it completely in ~2 days—warranting an immediate critical page.
