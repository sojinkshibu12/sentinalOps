#!/usr/bin/env bash
# Inspect runtime image configuration without running or pushing images.
set -euo pipefail
cd "$(dirname "$0")/.."
services=(incident-service frontend anomaly-detection rca-service metrics-collector endpoint-worker)
for service in "${services[@]}"; do
    image=$(docker compose --profile stack config --images "$service" | grep -E "/$service:[^/]+$")
    read -r user check bytes < <(docker image inspect "$image" --format '{{.Config.User}} {{if .Config.Healthcheck}}yes{{else}}no{{end}} {{.Size}}')
    if [[ ! "$user" =~ ^[1-9][0-9]*(:[1-9][0-9]*)?$ || "$check" != yes ]]; then
        echo "Missing numeric non-root user or health check on $image" >&2
        exit 1
    fi
    printf '%s  user=%s  size=%s MiB\n' "$image" "$user" "$((bytes/1048576))"
done
