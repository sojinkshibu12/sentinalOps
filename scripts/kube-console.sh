#!/usr/bin/env bash
set -euo pipefail
echo 'Open https://127.0.0.1:8443/#login and leave this terminal running.'
exec kubectl --context sentinel-lab -n sentinel-app port-forward --address 127.0.0.1 svc/traefik 8443:8443
