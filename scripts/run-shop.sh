#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")/.."
source scripts/activate.sh
python -c 'import fastapi, httpx, psutil, uvicorn' || {
    echo 'Run .venv/bin/python -m pip install -r examples/coffee-shop/requirements.txt'
    exit 1
}
echo "Storefront  http://127.0.0.1:3105/"
echo "JSON metrics  http://127.0.0.1:3105/metrics.json"
if [[ -n $(ss -Hltn 'sport = :3105') ]]; then
    if curl -fsS --max-time 3 http://127.0.0.1:3105/ | grep -F '<title>Fieldwork Coffee' >/dev/null; then
        echo 'Fieldwork Coffee is already running. Use the JSON metrics URL above in Endpoint monitoring.'
        exit 0
    fi
    echo 'Port 3105 is occupied. Check the listener with ss -ltnp "sport = :3105".' >&2
    exit 1
fi
exec python -m uvicorn shop:app --app-dir examples/coffee-shop --host 127.0.0.1 --port 3105 --no-access-log
