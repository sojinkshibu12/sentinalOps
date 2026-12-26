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
if [[ ",${COMPOSE_PROFILES:-}," == *,stack,* ]]; then
    if [[ ! -s .secrets/incident-db ]]; then openssl rand -hex 32 >.secrets/incident-db; fi
    # Keep the host login private. Non-root services read only the mounted copy.
    install -m 0444 .secrets/incident-db .secrets/incident-container
fi
docker compose up -d --wait --wait-timeout 300 "$@"
