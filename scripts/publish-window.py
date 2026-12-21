#!/usr/bin/env python3
"""Send a local three-minute CPU fixture for a registered source, optionally twice."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import subprocess
from uuid import UUID, uuid4

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("source_id", type=UUID, help="sourceId returned by POST /api/v1/sources")
parser.add_argument("--duplicate", action="store_true", help="Send identical bytes twice")
args = parser.parse_args()

row = subprocess.check_output([
    "docker", "compose", "exec", "-T", "postgres", "psql", "-U", "postgres", "-d", "sentinelops",
    "-Atc", f"SELECT tenant_id, resource_id FROM incident.sources WHERE id='{args.source_id}'"
], cwd=ROOT, text=True).strip()
if not row:
    parser.error("No such local source. Register it in the source API first.")
tenant, resource = row.split("|")
now = datetime.now(timezone.utc).replace(microsecond=0)


def timestamp(minutes):
    return (now - timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")


event = {
    "eventId": str(uuid4()), "tenantId": tenant, "aggregateId": str(args.source_id),
    "type": "telemetry.window.v1", "occurredAt": timestamp(0),
    "payload": {"samples": [
        {"sampleId": str(uuid4()), "resourceId": resource, "observedAt": timestamp(2 - index),
         "metric": "cpu_percent", "value": value}
        for index, value in enumerate((92, 94, 96))
    ]}
}
trace = uuid4()
line = f"traceId:{trace}\t{tenant}:{args.source_id}\t{json.dumps(event)}\n"
subprocess.run([
    "docker", "compose", "exec", "-T", "kafka", "/opt/kafka/bin/kafka-console-producer.sh",
    "--bootstrap-server", "kafka:29092", "--topic", event["type"], "--sync",
    "--property", "parse.headers=true", "--property", "parse.key=true"
], cwd=ROOT, text=True, input=line * (2 if args.duplicate else 1), check=True)
print(f"eventId={event['eventId']} traceId={trace} resourceId={resource}")
