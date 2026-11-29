#!/usr/bin/env bash
# Phases 3-9: Automated end-to-end deployment on Minikube
# Starts Minikube (if stopped), enables Ingress + Metrics Server, deploys ContainerOps
# microservices, Prometheus/Grafana, Loki, Fluent Bit, Tempo, OTel Collector, and SLO Alerts.

set -euo pipefail

CPUS="${MINIKUBE_CPUS:-4}"
MEMORY="${MINIKUBE_MEMORY:-6144}"

echo "=============================================="
echo " ContainerOps - Full Stack Deployment"
echo "=============================================="

echo "[1/8] Checking Minikube cluster..."
if ! minikube status >/dev/null 2>&1; then
  minikube start --driver=docker --cpus="$CPUS" --memory="$MEMORY" --disk-size=25g
fi

echo "[2/8] Enabling Minikube addons (ingress, metrics-server)..."
minikube addons enable ingress
minikube addons enable metrics-server

echo "[3/8] Creating namespaces, ConfigMaps, PV/PVC, and Redis..."
kubectl apply -f kubernetes/namespaces/namespaces.yaml
kubectl apply -f kubernetes/configmaps/app-config.yaml
kubectl apply -f kubernetes/storage/redis-storage.yaml
kubectl apply -f kubernetes/deployments/redis.yaml
kubectl rollout status deployment/redis -n containerops --timeout=120s

echo "[4/8] Deploying ContainerOps microservices, Services, Ingress, and HPA..."
kubectl apply -f kubernetes/deployments/inventory-service.yaml
kubectl apply -f kubernetes/deployments/order-service.yaml
kubectl apply -f kubernetes/deployments/api-gateway.yaml
kubectl apply -f kubernetes/services/services.yaml
kubectl apply -f kubernetes/ingress/containerops-ingress.yaml
kubectl apply -f kubernetes/autoscaling/hpa.yaml

for dep in inventory-service order-service api-gateway; do
  kubectl rollout status "deployment/${dep}" -n containerops --timeout=180s
done

echo "[5/8] Adding Helm repositories..."
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo add grafana https://grafana.github.io/helm-charts >/dev/null 2>&1 || true
helm repo add fluent https://fluent.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update

echo "[6/8] Deploying kube-prometheus-stack (Prometheus + Alertmanager + Grafana)..."
kubectl apply -f monitoring/alerts/alert-logger.yaml
helm upgrade --install kps prometheus-community/kube-prometheus-stack \
  -n observability \
  -f helm/prometheus/values.yaml \
  --wait --timeout 10m

echo "[7/8] Deploying Loki, Fluent Bit, Tempo, and OpenTelemetry Collector..."
helm upgrade --install loki grafana/loki \
  -n observability \
  -f helm/loki/values.yaml \
  --wait --timeout 8m

helm upgrade --install fluent-bit fluent/fluent-bit \
  -n observability \
  -f helm/fluent-bit/values.yaml \
  --wait --timeout 5m

helm upgrade --install tempo grafana/tempo \
  -n observability \
  -f helm/tempo/values.yaml \
  --wait --timeout 8m

kubectl apply -f tracing/otel-collector.yaml
kubectl rollout status deployment/otel-collector -n observability --timeout=120s

echo "[8/8] Applying ServiceMonitor, SLO recording rules, and Alerting rules..."
kubectl apply -f monitoring/servicemonitors/containerops-servicemonitor.yaml
kubectl apply -f monitoring/slo/slo-recording-rules.yaml
kubectl apply -f monitoring/alerts/prometheus-rules.yaml

MINIKUBE_IP=$(minikube ip)
echo ""
echo "=============================================="
echo " Deployment Complete!"
echo "=============================================="
echo " 1. Add Ingress host to /etc/hosts:"
echo "      echo '${MINIKUBE_IP} containerops.local' | sudo tee -a /etc/hosts"
echo " 2. API Gateway:  http://containerops.local/"
echo " 3. Grafana UI:   http://${MINIKUBE_IP}:30300  (admin / containerops-admin)"
echo " 4. Prometheus:   kubectl port-forward -n observability svc/kps-prometheus 9090:9090"
echo " 5. Alertmanager: kubectl port-forward -n observability svc/kps-alertmanager 9093:9093"
echo "=============================================="
