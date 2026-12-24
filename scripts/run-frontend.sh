#!/usr/bin/env bash
# Run from any directory after starting the local Keycloak and Spring services.
set -eo pipefail
cd "$(dirname "$0")/.."
source scripts/activate.sh
set -u
python3 scripts/configure-console.py
if ! curl -fsS --max-time 4 http://127.0.0.1:8080/actuator/health >/dev/null; then
  echo "Start ./scripts/run-incidents.sh in another terminal and wait for Spring Boot."
  exit 1
fi
echo 'Live dashboard login: http://127.0.0.1:5173/#login'
cd frontend
if [[ ! -x node_modules/.bin/vite ]]; then npm ci; fi
exec npm run dev
