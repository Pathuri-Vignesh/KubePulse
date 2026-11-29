#!/usr/bin/env bash
# Phase 5: Build all 3 custom multi-stage Docker images, push to Docker Hub,
# and update Kubernetes Deployment manifests with your Docker Hub username & tag.
#
# Usage:
#   DOCKERHUB_USER=youruser TAG=1.0.0 ./scripts/03-build-and-push.sh
#   DOCKERHUB_USER=youruser TAG=1.1.0 PUSH=true ./scripts/03-build-and-push.sh

set -euo pipefail

DOCKERHUB_USER="${DOCKERHUB_USER:-}"
TAG="${TAG:-1.0.0}"
PUSH="${PUSH:-true}"

if [[ -z "$DOCKERHUB_USER" ]]; then
  echo "ERROR: Please set DOCKERHUB_USER."
  echo "Example: DOCKERHUB_USER=yourusername TAG=1.0.0 ./scripts/03-build-and-push.sh"
  exit 1
fi

SERVICES=("api-gateway" "order-service" "inventory-service")

echo "=============================================="
echo " Building ContainerOps Images (Tag: ${TAG})"
echo " Registry User: ${DOCKERHUB_USER}"
echo "=============================================="

for svc in "${SERVICES[@]}"; do
  IMAGE="${DOCKERHUB_USER}/containerops-${svc}:${TAG}"
  echo -e "\n[*] Building ${IMAGE}..."
  docker build \
    --build-arg APP_VERSION="${TAG}" \
    -f "services/${svc}/Dockerfile" \
    -t "${IMAGE}" \
    -t "${DOCKERHUB_USER}/containerops-${svc}:latest" \
    ./services

  if [[ "$PUSH" == "true" ]]; then
    echo "[*] Pushing ${IMAGE} to Docker Hub..."
    docker push "${IMAGE}"
    docker push "${DOCKERHUB_USER}/containerops-${svc}:latest"
  fi
done

echo -e "\n[*] Updating Kubernetes deployment manifests to use ${DOCKERHUB_USER}..."
for svc in "${SERVICES[@]}"; do
  sed -i -E "s|image: .*/containerops-${svc}:.*|image: ${DOCKERHUB_USER}/containerops-${svc}:${TAG}|g" \
    "kubernetes/deployments/${svc}.yaml"
done

echo -e "\n[OK] All images built, pushed=${PUSH}, and manifests updated!"
docker images | grep "containerops-" || true
