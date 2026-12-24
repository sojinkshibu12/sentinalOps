#!/usr/bin/env bash
# Ubuntu 24.04 x86-64, native or WSL2. Use the host's Docker daemon.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(uname -m) == x86_64 ]] || { echo 'These binaries require x86-64.' >&2; exit 1; }

sudo apt-get update
sudo apt-get install -y ca-certificates curl git gh maven openjdk-21-jdk-headless \
    python3-venv xz-utils

base="$HOME/.local/share/sentinelops"
mkdir -p "$base/bin"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

fetch() {
    curl --retry 3 --fail --location --silent --show-error "$1" -o "$work/$2"
    printf '%s  %s\n' "$3" "$work/$2" | sha256sum --check
}

version=$(<.nvmrc)
if [[ ! -x $base/node-v$version/bin/node && ! -x ${NVM_DIR:-$HOME/.nvm}/versions/node/v$version/bin/node ]]; then
    fetch "https://nodejs.org/dist/v$version/node-v$version-linux-x64.tar.xz" node.tar.xz \
        1805bcd35e6815559bd2eb97db438d3fdb0eb3a5e6a977b7c1badca76337e9ce
    mkdir -p "$base/node-v$version"
    tar -xJf "$work/node.tar.xz" -C "$base/node-v$version" --strip-components=1
fi
fetch https://storage.googleapis.com/minikube/releases/v1.39.0/minikube-linux-amd64 minikube \
    b738496da01be06bbaf80c688f57ce25acd3849fbb518155f3a88e03ef555aa4
fetch https://dl.k8s.io/release/v1.37.2/bin/linux/amd64/kubectl kubectl \
    c04487523e7aa7d1493f7808174c899db93d7a9cf57531420cd76b9bd415f8f4
fetch https://get.helm.sh/helm-v4.3.3-linux-amd64.tar.gz helm.tar.gz \
    6cdf79e68da335e67f615c89c9ff090ff4733dbfef5ee8fd5f93ffbdd7460656
tar -xzf "$work/helm.tar.gz" -C "$work" linux-amd64/helm
install -m 755 "$work/minikube" "$work/kubectl" "$work/linux-amd64/helm" "$base/bin/"

python3 -m venv .venv
.venv/bin/python -m pip install -r contracts/requirements.txt -r services/metrics-collector/requirements-endpoints.txt
echo 'Run source scripts/activate.sh and then scripts/check-env.sh'
