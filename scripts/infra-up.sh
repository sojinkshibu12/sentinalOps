#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
if [[ ! -e .env ]]; then cp .env.example .env; fi
mkdir -p .secrets
chmod 700 .secrets
for name in postgres monitor grafana keycloak-root sentinelops{,-lab}-{admin,engineer,viewer}; do
    file=".secrets/$name"
    if [[ ! -e $file ]]; then
        openssl rand -hex 24 > "$file"
        # Compose bind mounts the files under different container UIDs.
        chmod 444 "$file"
    fi
    test -s "$file" || { echo "Empty secret: $file" >&2; exit 1; }
done
docker compose up -d --wait --wait-timeout 180 "$@"
