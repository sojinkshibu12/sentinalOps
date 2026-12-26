"""Read-only checks for the local full-stack profile, including the Nginx proxy."""

import json
import os
import runpy
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def compose(*args):
    return subprocess.check_output(["docker", "compose", *args], text=True).strip()


def main():
    os.chdir(ROOT)
    os.environ["COMPOSE_PROFILES"] = "stack"
    for service in (
        "incident-service",
        "frontend",
        "metrics-collector",
        "endpoint-worker",
        "anomaly-detection",
        "rca-service",
    ):
        status = compose("ps", "--format", "{{.Health}}", service)
        if status != "healthy":
            raise SystemExit(f"{service} health is {status or 'unknown'}")
    print("All six application services are healthy")
    web = "http://" + compose("port", "frontend", "8080")
    with urlopen(web, timeout=10) as response:
        if b'id="root"' not in response.read():
            raise SystemExit("Frontend HTML missing")
    url = web + "/api/v1/monitoring?scope=all"
    try:
        with urlopen(url, timeout=10):
            raise SystemExit("Anonymous request unexpectedly authorized")
    except HTTPError as err:
        if err.code != 401:
            raise
    authenticate = runpy.run_path("scripts/test-login.py")["authenticate"]
    token = authenticate("sentinelops", "viewer")
    headers = {"Authorization": "Bearer " + token}
    with urlopen(Request(url, headers=headers), timeout=10) as response:
        services = json.load(response)["services"]
        if not any(s["resource"] == "grafana" for s in services):
            raise SystemExit("Missing initial source")
    with urlopen(
        Request(web + "/api/v1/events", headers=headers), timeout=12
    ) as response:
        first = response.readline()
        if b"revision" not in first:
            raise SystemExit("Expected the first SSE revision")
    print("Frontend, access control, authenticated dashboard and live updates passed")


if __name__ == "__main__":
    main()
