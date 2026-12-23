#!/usr/bin/env bash
# Read-only checks of the active local AI stack. Sample HTTP calls don't publish.
set -euo pipefail
cd "$(dirname "$0")/.."
export COMPOSE_PROFILES=ai
python3 scripts/check-infra.py
python3 - <<'PY'
import json
import os
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def compose(*args):
    return subprocess.check_output(["docker", "compose", *args], text=True).strip()


def check(condition, message):
    if not condition:
        raise SystemExit(message)


def request(url, payload=None):
    body = json.dumps(payload).encode() if payload is not None else None
    req = Request(url, data=body, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=8) as response:
        return json.load(response)


incident = "http://127.0.0.1:" + os.getenv("SERVER_PORT", "8080")
ai = "http://" + compose("port", "anomaly-detection", "8000")
rca = "http://" + compose("port", "rca-service", "8001")
check(request(incident + "/actuator/health")["status"] == "UP", "Spring Boot unhealthy")
try:
    request(incident + "/api/v1/incidents")
except HTTPError as error:
    if error.code != 401:
        raise
else:
    raise SystemExit("Anonymous access unexpectedly allowed")
print("Spring Boot up, unauthenticated incident request rejected")

health = request(ai + "/health/ready")
check(health == {"status": "ready", "mode": "active"}, f"Expected active inference, got {health}")
sample = json.loads(Path("contracts/examples/metrics.json").read_text())
prediction = request(ai + "/predict", sample)
check(prediction["source"] == sample["source_id"] and
      prediction["anomaly"] == (prediction["score"] >= prediction["threshold"]),
      "Inconsistent prediction")
print("Active Kafka inference ready. HTTP sample score", round(prediction["score"], 4))

check(request(rca + "/health")["status"] == "up", "RCA unhealthy")
result = request(rca + "/analyze", {"source": "frontend", "anomalies": [
    {"source": "postgresql", "observed_at": "2026-01-01T00:00:00Z", "score": 0.9},
    {"source": "frontend", "observed_at": "2026-01-01T00:01:00Z", "score": 0.8},
]})
first = result["ranking"][0]
check(first["source"] == "postgresql" and first["leadSeconds"] == 60, "Unexpected ranking")
print("RCA sample ranked PostgreSQL first, 60 seconds before frontend")


def query(sql):
    return compose("exec", "-T", "postgres", "psql", "-U", "postgres", "-d",
                   "sentinelops", "-Atc", sql)


fresh = query("""
    SELECT count(*) FROM incident.prediction_windows
    WHERE observed_at BETWEEN now() - interval '120 seconds' AND now()
""")
check(int(fresh) > 0, "No recent valid windows. Check registration, collector and Kafka logs.")
print("Valid prediction windows stored in the last two minutes:", fresh)
print("Open prediction incidents:", query("""
    SELECT count(*) FROM incident.incidents
    WHERE rule_id='persistent-anomaly' AND status='OPEN'
"""))
print("Live pipeline checks passed")
PY
