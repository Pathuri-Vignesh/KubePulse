# ContainerOps: Complete 12-Phase CentOS & Minikube Walkthrough

Follow these 12 phases sequentially on your CentOS VMware Workstation VM.

---

## Phase 1: Environment Verification & Prerequisites
**Objective:** Audit OS, kernel, hardware, and install core Linux/DevOps utilities.
```bash
./scripts/01-verify-env.sh
```
**Expected Output:** Shows CentOS release, >= 4 vCPUs, >= 8 GB RAM, HTTP 200 for GitHub & Docker Hub.
**Common Error:** CentOS 7 `yum` mirrorlist 404 (CentOS 7 EOL).
**Fix:** Point `/etc/yum.repos.d/CentOS-Base.repo` `baseurl` to `https://vault.centos.org/7.9.2009/...`.

---

## Phase 2: Docker Setup & Verification (Pure Docker Stack)
**Objective:** Install Docker Engine, verify non-root access, and test our 3 custom Dockerfiles + Redis using custom bridge networks and named volumes.
```bash
./scripts/02-install-prereqs-centos.sh
newgrp docker
docker --version
docker compose up --build -d
docker ps
docker network inspect containerops_containerops-net
docker volume ls | grep redis_data
curl -s http://localhost:8000/api/catalog | jq .
curl -s -X POST http://localhost:8000/api/orders -H "Content-Type: application/json" -d '{"item_id":"SKU-K8S-01","quantity":2}' | jq .
docker compose down -v
```
**Verify:** All 4 containers show `(healthy)` in `docker ps`, and `POST /api/orders` returns HTTP 201 with `"status": "CONFIRMED"`.

---

## Phase 3: Kubernetes & Minikube Setup
**Objective:** Launch Minikube using the Docker driver with Ingress and Metrics Server enabled.
```bash
minikube start --driver=docker --cpus=4 --memory=6144 --disk-size=25g
minikube addons enable ingress
minikube addons enable metrics-server
kubectl get nodes
kubectl get pods -n ingress-nginx
```
**Common Error:** `minikube start` fails with permission denied on `/var/run/docker.sock`.
**Fix:** Run `sudo usermod -aG docker $USER && newgrp docker`.

---

## Phase 4 & 5: Custom Docker Hub Publish & Kubernetes Application Deployment
**Objective:** Build versioned images (`1.0.0`), publish to Docker Hub, and deploy all Kubernetes resources (`Namespace`, `ConfigMap`, `PV/PVC`, `Deployments`, `Services`, `Ingress`, `HPA`).
```bash
docker login
DOCKERHUB_USER=<your-dockerhub-username> TAG=1.0.0 ./scripts/03-build-and-push.sh

kubectl apply -f kubernetes/namespaces/namespaces.yaml
kubectl apply -f kubernetes/configmaps/app-config.yaml
kubectl apply -f kubernetes/storage/redis-storage.yaml
kubectl apply -f kubernetes/deployments/redis.yaml
kubectl apply -f kubernetes/deployments/
kubectl apply -f kubernetes/services/services.yaml
kubectl apply -f kubernetes/ingress/containerops-ingress.yaml
kubectl apply -f kubernetes/autoscaling/hpa.yaml

echo "$(minikube ip) containerops.local" | sudo tee -a /etc/hosts
kubectl get pods,svc,pvc,ingress,hpa -n containerops
curl -s http://containerops.local/api/catalog | jq .
```
**Common Error:** `ImagePullBackOff` on pods.
**Fix:** Ensure your Docker Hub repositories are set to **Public** (or create an `imagePullSecret`) and verify `DOCKERHUB_USER` was replaced in `kubernetes/deployments/*.yaml`.

---

## Phase 6: Prometheus & Grafana Installation (Helm)
**Objective:** Install `kube-prometheus-stack` with pre-wired Alertmanager routing and Grafana Loki/Tempo datasources.
```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
kubectl apply -f monitoring/alerts/alert-logger.yaml
helm upgrade --install kps prometheus-community/kube-prometheus-stack \
  -n observability -f helm/prometheus/values.yaml --wait --timeout 10m
kubectl apply -f monitoring/servicemonitors/containerops-servicemonitor.yaml
```
**Verify Scraped Metric Names (Before Alerting):**
```bash
kubectl port-forward -n observability svc/kps-prometheus 9090:9090 &
curl -s 'http://localhost:9090/api/v1/query?query=http_requests_total' | jq '.data.result[0].metric'
```
You will see exact labels: `service`, `method`, `endpoint`, `status`, `namespace="containerops"`.

---

## Phase 7: Centralized Logging (Loki + Fluent Bit)
**Objective:** Ship structured JSON container logs from all `containerops` pods to Grafana Loki.
```bash
helm repo add grafana https://grafana.github.io/helm-charts
helm repo add fluent https://fluent.github.io/helm-charts
helm repo update

helm upgrade --install loki grafana/loki -n observability -f helm/loki/values.yaml --wait
helm upgrade --install fluent-bit fluent/fluent-bit -n observability -f helm/fluent-bit/values.yaml --wait
kubectl get pods -n observability -l "app.kubernetes.io/name in (loki,fluent-bit)"
```
**Verify in Grafana Explore (Loki):**
```logql
{namespace="containerops"} | json | level="ERROR"
```

---

## Phase 8: Distributed Tracing (OpenTelemetry Collector + Tempo)
**Objective:** Collect OTLP spans from all 3 microservices and enable Trace <-> Log correlation in Grafana.
```bash
helm upgrade --install tempo grafana/tempo -n observability -f helm/tempo/values.yaml --wait
kubectl apply -f tracing/otel-collector.yaml
kubectl rollout status deployment/otel-collector -n observability
```
**Verify:** Generate traffic (`curl http://containerops.local/api/orders ...`), open Grafana -> **Explore** -> **Tempo** -> **Search** -> select `api-gateway`. Click any span to inspect `api-gateway -> order-service -> inventory-service`, then click **Logs for this span** to pivot into Loki.

---

## Phase 9: SLO Alerting & Alertmanager Configuration
**Objective:** Apply SLO recording rules and the verified `High5xxErrorRate (> 1% for 2m)` PrometheusRule.
```bash
kubectl apply -f monitoring/slo/slo-recording-rules.yaml
kubectl apply -f monitoring/alerts/prometheus-rules.yaml
kubectl get prometheusrule -n observability
```
**Test the Alert:**
```bash
python3 scripts/05-traffic-generator.py --url http://containerops.local --mode error-burst --duration 180
```
Watch the alert transition `Inactive -> Pending (0–2m) -> Firing (>2m)` in Prometheus UI (`http://localhost:9090/alerts`) and confirm webhook delivery:
```bash
kubectl logs -n observability -l app=alert-logger -f
```

---

## Phase 10: Grafana Dashboard Creation
1. Open Grafana at `http://$(minikube ip):30300` (`admin` / `containerops-admin`).
2. Go to **Dashboards -> New -> Import -> Upload dashboard JSON file**.
3. Import both:
   - `monitoring/dashboards/containerops-red-slo-dashboard.json`
   - `monitoring/dashboards/kubernetes-resources-dashboard.json`

---

## Phase 11: Failure Simulation & Verification (All 12 Test Scenarios)
Run the automated verification suite and chaos drills:
```bash
./scripts/06-verify-all-tests.sh
./chaos/native-chaos.sh pod-kill
./chaos/native-chaos.sh latency
./chaos/native-chaos.sh reset
```
*(Optional: If you have >= 12 GB RAM, install Chaos Mesh and apply `chaos/pod-kill.yaml`, `chaos/network-latency.yaml`, and `chaos/cpu-stress.yaml`.)*

---

## Phase 12: GitHub Publishing
```bash
git init -b main
git add .
git commit -m "feat: complete ContainerOps Docker-driven Kubernetes observability platform"
git remote add origin https://github.com/<your-username>/ContainerOps.git
git push -u origin main
```
