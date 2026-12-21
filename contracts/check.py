"""Check the Day 1 interface contracts without a running cluster."""

import json
from datetime import datetime
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator as Validator
from openapi_spec_validator import validate
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parent


def load(name):
    return json.loads((ROOT / f"{name}.json").read_text())


def check():
    api_path = ROOT / "openapi.yaml"
    api = yaml.safe_load(api_path.read_text())
    validate(api, base_uri=api_path.as_uri())

    registry = Registry()
    for path in ROOT.glob("*.json"):
        schema = load(path.stem)
        Validator.check_schema(schema)
        registry = registry.with_resource(path.name, Resource.from_contents(schema))

    def validator(schema):
        return Validator(schema, registry=registry, format_checker=Validator.FORMAT_CHECKER)

    metrics = load("examples/metrics")
    snapshots = validator(load("metrics"))
    snapshots.validate(metrics)
    snapshots.validate(dict(metrics, latency_ms=None, missing_metric_percentage=20))
    assert not snapshots.is_valid(dict(metrics, cpu=85))

    metric = load("examples/metric")
    finding = load("examples/finding")
    validator(load("metric")).validate(metric)
    breach = validator(load("finding"))
    breach.validate(finding)
    window = load("examples/window")
    validator(load("window")).validate(window)
    samples = finding["samples"]
    assert window["payload"]["samples"] == samples
    assert not validator(load("window")).is_valid(dict(window, payload={"samples": samples[:2]}))
    assert samples[-1] == metric["sample"]
    assert metric["eventId"] == metric["sample"]["sampleId"]
    assert len({s["sampleId"] for s in samples}) == 3
    assert all(s["resourceId"] == finding["resourceId"] for s in samples)
    times = [datetime.fromisoformat(s["observedAt"].replace("Z", "+00:00")) for s in samples]
    assert all(45 <= (b - a).total_seconds() <= 75 for a, b in zip(times, times[1:]))
    assert not breach.is_valid(dict(finding, samples=samples[:2]))
    assert not breach.is_valid(dict(finding, samples=[dict(samples[0], value=89), *samples[1:]]))
    assert not validator(load("sample")).is_valid(dict(metric["sample"], value=101))

    schemas = api["components"]["schemas"]
    validator(schemas["Acknowledge"]).validate({"expectedVersion": 1})
    transition = validator({"components": api["components"], **schemas["Resolve"]})
    resolve = {"expectedVersion": 2}
    transition.validate(dict(resolve, note="CPU and latency recovered."))
    assert not transition.is_valid(resolve)
    assert not transition.is_valid(dict(resolve, note="  "))
    assert not transition.is_valid(dict(resolve, note="OK", actor="spoofed"))
    print("OpenAPI, event schemas, example consistency and transition checks passed.")


if __name__ == "__main__":
    check()
