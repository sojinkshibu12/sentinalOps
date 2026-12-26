#!/usr/bin/env bash
# Reconcile the dedicated lab. Never target the user's current kubectl context.
set -euo pipefail
cd "$(dirname "$0")/.."
chart=infrastructure/helm/sentinelops
helm lint "$chart" -f "$chart/values-minikube.yaml"
if ! minikube -p sentinel-lab status >/dev/null 2>&1; then
    minikube start -p sentinel-lab --driver=docker --cpus=4 --memory=5400 \
        --cni=calico --addons=metrics-server --keep-context
fi
kubectl --context sentinel-lab -n kube-system rollout status daemonset/calico-node --timeout=4m
./scripts/kube-images.sh
./scripts/kube-config.sh
helm --kube-context sentinel-lab upgrade --install sentinel "$chart" -n sentinel-app \
    -f "$chart/values-minikube.yaml" --wait --wait-for-jobs --timeout 12m
echo 'Use ./scripts/kube-console.sh to open the TLS listener.'
