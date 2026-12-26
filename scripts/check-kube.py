"""Smoke test the lab through the TLS listener and from inside pods."""

import json
import os
import runpy
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def kubectl(namespace, *args):
    return subprocess.check_output(
        ["kubectl", "--context", "sentinel-lab", "-n", "sentinel-" + namespace, *args],
        text=True,
    ).strip()


def main():
    os.chdir(Path(__file__).resolve().parents[1])
    os.environ["SSL_CERT_FILE"] = str(Path(".secrets/lab.crt").resolve())
    base = "https://127.0.0.1:8443"
    with urlopen(base, timeout=10) as response:
        if b'id="root"' not in response.read():
            raise SystemExit("Missing console")
    api = base + "/api/v1/monitoring?scope=all"
    try:
        with urlopen(api, timeout=10):
            raise SystemExit("Anonymous access allowed")
    except HTTPError as error:
        if error.code != 401:
            raise
    token = runpy.run_path("scripts/test-login.py")["authenticate"](
        "sentinelops", "viewer", lab=True
    )
    headers = {"Authorization": "Bearer " + token}
    with urlopen(Request(api, headers=headers), timeout=10) as response:
        if not any(s["resource"] == "grafana" for s in json.load(response)["services"]):
            raise SystemExit("Missing Grafana source")
    with urlopen(Request(base + "/api/v1/events", headers=headers), timeout=15) as res:
        if b"revision" not in res.readline():
            raise SystemExit("Live updates unavailable")
    print("TLS, console, Keycloak, access control, dashboard and SSE passed")
    kubectl(
        "app",
        "exec",
        "deploy/endpoint-worker",
        "-c",
        "endpoint-worker",
        "--",
        "python",
        "-c",
        """
import urllib.request
for target in ('coffee-shop.sentinel-demo:3105/metrics.json','rca-service.sentinel-ml:8001/health'):
    urllib.request.urlopen('http://'+target, timeout=5).close()
""",
    )
    kubectl(
        "demo",
        "exec",
        "deploy/coffee-shop",
        "--",
        "python",
        "-c",
        """
import socket
ip = socket.gethostbyname('postgres.sentinel-data')
try:
    socket.create_connection((ip,5432),timeout=3)
except TimeoutError:
    pass
else:
    raise SystemExit('Shop reached the database')
""",
    )
    print("Worker reached shop and RCA. Shop could not reach PostgreSQL.")
    result = kubectl(
        "ml",
        "exec",
        "deploy/anomaly-detection",
        "--",
        "python",
        "-c",
        "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/health/ready',timeout=4).read().decode())",
    )
    if json.loads(result)["status"] != "ready":
        raise SystemExit("Detector is degraded")
    print("Model and Kafka consumer ready")


if __name__ == "__main__":
    main()
