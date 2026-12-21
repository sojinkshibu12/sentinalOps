#!/usr/bin/env python3
"""Verify the running Compose stack without modifying application data."""

import base64
import json
import subprocess
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def compose(*args):
    return subprocess.check_output(
        ["docker", "compose", *args], cwd=ROOT, text=True
    ).strip()


def get_json(url, headers=None):
    with urlopen(Request(url, headers=headers or {}), timeout=10) as response:
        return json.load(response)


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def main():
    identity = "http://" + compose("port", "keycloak", "8080")
    for realm in ("sentinelops", "sentinelops-lab"):
        issuer = f"{identity}/realms/{realm}"
        metadata = get_json(issuer + "/.well-known/openid-configuration")
        require(metadata["issuer"] == issuer, "Unexpected Keycloak issuer")
        require(get_json(issuer + "/protocol/openid-connect/certs")["keys"], "Missing signing keys")
    print("Keycloak realms and public keys OK")

    schemas = compose(
        "exec", "-T", "postgres", "psql", "-U", "postgres", "-d", "sentinelops",
        "-Atc", "SELECT schema_name FROM information_schema.schemata"
    ).splitlines()
    require({"telemetry", "detection", "incident"} <= set(schemas), "Missing schemas")
    print("PostgreSQL schemas OK")

    topics = compose(
        "exec", "-T", "kafka", "/opt/kafka/bin/kafka-topics.sh",
        "--bootstrap-server", "kafka:29092", "--describe"
    ).splitlines()
    for topic in ("metrics.v1", "findings.v1", "metrics.v1.dlq", "findings.v1.dlq",
                  "telemetry.metrics.v1", "telemetry.window.v1", "ai.score.v1", "incident.changed.v1",
                  "rca.result.v1", "incident.dlq", "source.created.v1"):
        require(any(line.startswith(f"Topic: {topic}\t") and "PartitionCount: 3" in line
                    and "ReplicationFactor: 1" in line for line in topics),
                f"Unexpected Kafka topic configuration for {topic}")
    print("Kafka topics OK")

    prom = "http://" + compose("port", "prometheus", "9090")
    grafana = "http://" + compose("port", "grafana", "3000")
    password = (ROOT / ".secrets/grafana").read_text().strip()
    token = base64.b64encode(f"admin:{password}".encode()).decode()
    auth = {"Authorization": "Basic " + token}
    dashboard = get_json(grafana + "/api/dashboards/uid/sentinel-infra", auth)["dashboard"]
    source = get_json(grafana + "/api/datasources/uid/sentinel-prom/health", auth)
    require(source["status"] == "OK", "Grafana cannot reach Prometheus")
    print("Grafana dashboard and data source OK")

    # Allow service discovery and the first successful scrapes after startup.
    for attempt in range(13):
        targets = get_json(prom + "/api/v1/targets")["data"]["activeTargets"]
        jobs = {t["labels"]["job"] for t in targets if t["health"] == "up"}
        if {"prometheus", "grafana", "postgres", "kafka"} <= jobs:
            break
        if attempt == 12:
            raise SystemExit(f"Only these targets are up: {sorted(jobs)}")
        time.sleep(5)
    for panel in dashboard["panels"]:
        query = panel["targets"][0]["expr"]
        result = get_json(prom + "/api/v1/query?" + urlencode({"query": query}))
        values = result["data"]["result"]
        require(values, "No metrics for " + query)
        if query in {"pg_up", "kafka_brokers"}:
            require(float(values[0]["value"][1]) == 1, query + " is not 1")
    print("All four targets up and all dashboard queries returned data")


if __name__ == "__main__":
    main()
