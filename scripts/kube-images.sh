#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export IMAGE_PREFIX=sentinel-local IMAGE_VERSION=0.1.0
docker compose --profile stack build --build-arg VITE_KEYCLOAK_URL=https://127.0.0.1:8443
docker build -t sentinel-local/coffee-shop:0.1.0 examples/coffee-shop
# Keep the trained bundle in a local-only derivative, outside release builds.
docker build -t sentinel-local/detector:0.1.0 -f - ml/models/isolation/local <<'DOCKER'
FROM sentinel-local/anomaly-detection:0.1.0
COPY anomaly_model.pkl preprocessing.json /app/ml/models/isolation/local/
DOCKER
images=(postgres:17-alpine apache/kafka:4.1.1 quay.io/keycloak/keycloak:26.5.5
    grafana/grafana:12.3.1 prom/prometheus:v3.5.1 traefik:v3.6.7
    prometheuscommunity/postgres-exporter:v0.18.1 danielqsj/kafka-exporter:v1.9.0)
for image in "${images[@]}"; do
    docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image"
done
docker save sentinel-local/{frontend,incident-service,endpoint-worker,metrics-collector,detector,rca-service,coffee-shop}:0.1.0 \
    "${images[@]}" | minikube -p sentinel-lab image load -
