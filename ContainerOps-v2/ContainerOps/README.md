# ContainerOps: Docker-Driven Kubernetes & Cloud-Native Observability Platform

> **Built to understand, not just to run.** Every config file has a reason. Every number has a why.

A complete, local, zero-cloud-cost Kubernetes & SRE Observability Platform built for **CentOS (VMware Workstation) + Docker + Minikube + Helm + Docker Hub**. Three custom-instrumented FastAPI microservices (`api-gateway`, `order-service`, `inventory-service`) backed by Redis run on Kubernetes with full **Metrics (Prometheus)**, **Centralized Logging (Fluent Bit + Loki)**, **Distributed Tracing (OpenTelemetry + Tempo)**, **SLO & Multi-Window Burn-Rate Alerting (Alertmanager + Sloth)**, **Chaos Engineering**, and **SRE Runbooks**.

---

## System Architecture

```text
====================================================================================
                     1. CONTAINER DELIVERY & APPLICATION PLANE
====================================================================================

  [GitHub Repo] ──► [CentOS VM: docker build] ──► [Docker Hub] ──► [Minikube Kubelet]
                                                                          │
  ┌───────────────────────── Minikube Kubernetes Cluster ─────────────────┴───────┐
  │                                                                               │
  │  Traffic / LoadGen ──(HTTP:80)──► [NGINX Ingress: containerops.local]         │
  │                                            │                                  │
  │  ┌─────────────────────── Namespace: containerops ─────────────────────────┐  │
  │  │                                                                         │  │
  │  │  [api-gateway :8000] ──(HTTP + W3C TraceContext)──► [order-service:8001]│  │
  │  │          │                                               │        │     │  │
  │  │          └────────────► [inventory-service :8002] ◄──────┘        │     │  │
  │  │                                   │                               │     │  │
  │  │                                   └──────────► [redis :6379 + PVC]◄┘    │  │
  │  └─────────────────────────────────────────────────────────────────────────┘  │
  └───────────────────────────────────────────────────────────────────────────────┘

====================================================================================
                      2. OBSERVABILITY & ALERTING PLANE
                         (Namespace: observability)
====================================================================================

  [Microservices]
     │  GET /metrics        │  /var/log/containers/*.log   │  OTLP gRPC :4317
     │  (Pull / 15s)        │  (JSON logs + trace_id)      │  (BatchSpanProcessor)
     ▼                      ▼                              ▼
 [Prometheus]          [Fluent Bit]                 [OpenTelemetry Collector]
  (Metrics &           (DaemonSet)                   (memory_limiter + batch)
   SLO Rules)               │                              │
     │                      ▼                              ▼
     │                   [Loki]                         [Tempo]
     │               (Log Storage)                  (Trace Storage)
     ├──(Firing Alerts)──► [Alertmanager] ──► [alert-logger webhook]
     │                      │                              │
     ▼                      ▼                              ▼
  ┌──────────────────────────────────────────────────────────┐
  │                       [Grafana]                          │
  │  PromQL (RED/SLOs) • LogQL (JSON Logs) • TraceQL (Spans) │
  │          One-click Log ◄── trace_id ──► Trace            │
  └──────────────────────────────────────────────────────────┘
```

---

## Why Every Config & Number Exists (Engineering Decisions)

| Decision | Value Used | Why It Matters in Production |
| :--- | :--- | :--- |
| **Rolling Update Strategy** | `maxUnavailable: 0`, `maxSurge: 1` | Zero-downtime deployments. On a 2-replica Deployment, `maxUnavailable: 1` drops capacity by 50% mid-rollout. `maxSurge: 1` waits for a new pod to pass `/readyz` before terminating an old pod. |
| **OTel Span Processor** | `BatchSpanProcessor` | `SimpleSpanProcessor` exports synchronously per request, inflating tail latency (p99). `BatchSpanProcessor` buffers spans asynchronously in batches (`512` spans / `2s`). |
| **Structured JSON Logs** | `services/shared/json_logger.py` | Embeds `trace_id` and `span_id` into every JSON log line so Fluent Bit parses without brittle regex and Grafana links Loki logs straight to Tempo traces. |
| **Histogram Buckets** | `5ms` to `5s` (`le="0.5"` included) | Default Prometheus buckets lose accuracy near latency SLO cutoffs. Explicit buckets around `0.1s`, `0.25s`, and `0.5s` give accurate p95/p99 `histogram_quantile` results. |
| **Alertmanager `group_wait`** | `10s` (critical) vs `30s` (default) | Critical incidents page fast (`10s`); warnings wait `30s` to batch related events and avoid alert fatigue. |
| **Alertmanager Inhibition** | `critical` suppresses `warning` | When a service is already firing a critical alert (`ServiceDown` / `High5xxErrorRate`), suppress noisy warning alerts for the same `service` + `namespace`. |
| **Pod Kill Chaos** | `gracePeriod: 0` | Simulates an OOMKill or hard node crash without graceful SIGTERM connection draining — proving readiness probes and ReplicaSet self-healing actually work. |
| **Non-Root Multi-Stage Images** | `UID 10001`, slim runtime | Separates build tooling from runtime, shrinks image size, and drops all Linux capabilities (`allowPrivilegeEscalation: false`). |

---

## Verified Application Metrics & SLOs

Every microservice imports `services/shared/metrics.py` and exposes verified Prometheus metrics at `GET /metrics`:

* `http_requests_total{service, method, endpoint, status}` — Counter for RPS and 5xx error ratio
* `http_request_duration_seconds_bucket{service, method, endpoint, le}` — Histogram for p50, p95, p99 latency
* `http_requests_in_progress{service, method, endpoint}` — Active in-flight concurrency
* `orders_created_total{status}` — Order business telemetry
* `inventory_stock_level{item_id}` — Current SKU stock gauge

### Configured Alerts (`monitoring/alerts/prometheus-rules.yaml`)
| Alert | Condition | Duration (`for`) | Severity | Runbook |
| :--- | :--- | :---: | :---: | :--- |
| **`High5xxErrorRate`** | HTTP 5xx ratio `> 1%` (with traffic `> 0.05 rps`) | `2m` | `critical` | [`runbooks/high-error-rate.md`](runbooks/high-error-rate.md) |
| **`ServiceDown`** | `up{namespace="containerops"} == 0` | `1m` | `critical` | [`runbooks/service-down.md`](runbooks/service-down.md) |
| **`FastErrorBudgetBurn`** | `5m` AND `1h` burn rate `> 14.4x` (99.5% SLO) | `2m` | `critical` | [`runbooks/slo-budget-burn.md`](runbooks/slo-budget-burn.md) |
| **`HighLatencyP99`** | p99 latency `> 500ms` | `2m` | `warning` | [`runbooks/high-error-rate.md`](runbooks/high-error-rate.md) |
| **`PodCrashLooping`** | `> 2` restarts in `10m` | `1m` | `warning` | [`runbooks/service-down.md`](runbooks/service-down.md) |

---

## Quick Start (CentOS + VMware + Minikube)

**Minimum VM Requirements:** 4 vCPUs · 8 GB RAM (12 GB recommended) · 30 GB free disk · Docker 24+ · Minikube · Helm 3

```bash
# 1. Audit CentOS VM and install Docker, kubectl, Minikube, Helm
./scripts/01-verify-env.sh
./scripts/02-install-prereqs-centos.sh
newgrp docker

# 2. Test locally with pure Docker (custom bridge network + named volume + healthchecks)
docker compose up --build -d
curl -s http://localhost:8000/api/catalog | jq .
docker compose down -v

# 3. Build custom images & push to Docker Hub
docker login
DOCKERHUB_USER=<your-dockerhub-username> TAG=1.0.0 ./scripts/03-build-and-push.sh

# 4. Deploy Minikube + App + Prometheus/Grafana + Loki/Fluent Bit + Tempo/OTel + Alerts
./scripts/04-deploy-stack.sh
echo "$(minikube ip) containerops.local" | sudo tee -a /etc/hosts

# 5. Run the automated verification suite (scaling, self-healing, metrics, rollback)
./scripts/06-verify-all-tests.sh

# 6. Trigger the HTTP 5xx > 1% for 2m Alert & watch Alertmanager fire
python3 scripts/05-traffic-generator.py --url http://containerops.local --mode error-burst --duration 180
kubectl logs -n observability -l app=alert-logger -f
```

### Dashboards & UIs
* **Grafana:** `http://$(minikube ip):30300` (Login: `admin` / `containerops-admin`)
  * Import `monitoring/dashboards/containerops-red-slo-dashboard.json`
  * Import `monitoring/dashboards/kubernetes-resources-dashboard.json`
* **Prometheus:** `kubectl port-forward -n observability svc/kps-prometheus 9090:9090`
* **Alertmanager:** `kubectl port-forward -n observability svc/kps-alertmanager 9093:9093`

---

## Repository Layout

```text
ContainerOps/
├── services/                 # 3 instrumented FastAPI microservices + shared OTel/Prometheus/JSON logging library + Dockerfiles
├── docker-compose.yml        # Standalone Docker network & volume verification stack
├── kubernetes/               # Namespaces, ConfigMaps, Secret template, PV/PVC, Deployments, Services, Ingress, HPA
├── helm/                     # Tuned Helm values for kube-prometheus-stack, Loki, Fluent Bit, Tempo
├── tracing/                  # OpenTelemetry Collector ConfigMap, Deployment & Service
├── monitoring/               # ServiceMonitor, Sloth SLOs, PrometheusRule recording/alerting rules, Grafana JSON dashboards
├── chaos/                    # Chaos Mesh experiments (pod-kill, network-latency, cpu-stress) + native-chaos.sh
├── runbooks/                 # Incident response runbooks (service-down, high-error-rate, slo-budget-burn, template)
├── scripts/                  # End-to-end CentOS setup, Docker build/push, deploy, traffic/fault generator, verification suite
└── docs/                     # Deep-dive Architecture, 12-Phase Walkthrough, Resume & Interview Guide
```

---

## Documentation Index
* **[`docs/STEP_BY_STEP_GUIDE.md`](docs/STEP_BY_STEP_GUIDE.md)** — Complete 12-phase CentOS + Minikube implementation guide with exact commands, expected outputs, and troubleshooting fixes.
* **[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)** — Telemetry pipelines, metric verification proof, SLO math, and design tradeoffs.
* **[`docs/INTERVIEW_AND_RESUME.md`](docs/INTERVIEW_AND_RESUME.md)** — Portfolio screenshots checklist, resume bullet points, and DevOps/SRE interview Q&As.
