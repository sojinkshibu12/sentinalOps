#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")/.."
source scripts/activate.sh
set -u

javac -version
[[ $(javac -version) == "javac 21"* ]]
maven=$(mvn --version)
echo "$maven"
[[ $maven == *"Java version: 21"* ]]
python --version
python -m pip check
python contracts/check.py
node --version
[[ $(node -v) == "v$(<.nvmrc)" ]]
npm --version
git --version
gh --version
git remote get-url origin >/dev/null || echo 'No origin configured'
docker compose version
docker info --format 'Docker server {{.ServerVersion}}'
minikube version
kubectl version --client
helm version --short
if command -v postman || command -v bru; then
    echo 'API client found'
else
    echo 'Check for a desktop Postman or Bruno installation on the host.'
fi
if [[ ${1:-} == --cluster ]]; then
    kubectl --context sentinelops wait --for=condition=Ready nodes --all --timeout=120s
    helm --kube-context sentinelops list
fi
