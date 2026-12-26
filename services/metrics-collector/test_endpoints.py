import json
import os
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.rows import dict_row

import endpoints as ep

METRICS = {
    "cpu": 0.3,
    "memory": 0.4,
    "error_rate": 0,
    "requests_per_second": 12,
    "latency_ms": 42,
}


@pytest.mark.parametrize(
    "field,bad",
    [
        ("cpu", 2),
        ("memory", -1),
        ("latency_ms", True),
        ("requests_per_second", float("inf")),
        ("error_rate", None),
    ],
)
def test_invalid_metrics(field, bad):
    with pytest.raises(ValueError):
        ep.parse_metrics(json.dumps({**METRICS, field: bad}))


async def test_probe(monkeypatch):
    origin = "http://localhost:8001"
    monkeypatch.setenv("MONITOR_ORIGINS", origin)

    def reply(request):
        assert request.url.host == "localhost"
        if request.url.path == "/redirect":
            return httpx.Response(302, headers={"location": "http://unapproved/"})
        if request.url.path == "/bad":
            return httpx.Response(200, stream=httpx.ByteStream(b"x" * 65537))
        return httpx.Response(
            200, stream=httpx.ByteStream(json.dumps(METRICS).encode())
        )

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: client(transport=httpx.MockTransport(reply), **kwargs),
    )

    async def check(path, kind="json"):
        return await ep.probe({"kind": kind, "url": origin + path})

    assert (await check("/metrics"))[1] == METRICS
    assert (await check("/bad"))[1] == {}
    assert (await check("/redirect"))[1]["error_rate"] == 1
    assert (await check("/health", "http"))[1].keys() == {"latency_ms", "error_rate"}
    assert (await ep.probe({"url": "http://unapproved/"}))[0] == "Origin disabled"


def test_model_and_rules():
    matrix = [[10 + i % 5] for i in range(60)]
    model, cutoff = ep.fit(matrix)
    row = {"kind": "http", "tenant_id": uuid4(), "resource_id": "app"}
    trained = (1, model, cutoff)
    assert ep.predict(row, {}, trained)["missing_data"]
    assert ep.predict(row, {"error_rate": 1}, trained)["anomaly"]
    assert (
        ep.predict(row, {"latency_ms": 12}, trained)["model_version"] == "endpoint-v1"
    )
    assert ep.predict(row, {"latency_ms": 2000}, trained)["problems"] == ["latency"]


@pytest.mark.skipif(
    "ENDPOINT_TEST_DSN" not in os.environ, reason="requires PostgreSQL temporary tables"
)
def test_training_and_reload():
    with psycopg.connect(os.environ["ENDPOINT_TEST_DSN"], row_factory=dict_row) as db:
        for table in ["endpoint_samples", "endpoint_models", "endpoint_monitors"]:
            db.execute(
                f"CREATE TEMP TABLE {table} (LIKE incident.{table} INCLUDING ALL)"
            )
        tenant, other, source = uuid4(), uuid4(), uuid4()
        row = {"tenant_id": tenant, "source_id": source, "kind": "http", "version": 0}
        db.execute(
            "INSERT INTO endpoint_monitors(tenant_id,source_id,kind,url) VALUES(%s,%s,'http','http://localhost')",
            (tenant, source),
        )

        def add(owner, count, healthy=True):
            db.execute(
                """INSERT INTO endpoint_samples(tenant_id,source_id,observed_at,outcome,healthy,payload)
            SELECT %s,%s,now(),'ok',%s,jsonb_build_object('latency_ms',10+i) FROM generate_series(1,%s) i""",
                (owner, source, healthy, count),
            )

        add(tenant, 59)
        add(tenant, 5, False)
        add(other, 60)
        cache = {}
        assert ep.baseline(db, row, cache) is None
        add(tenant, 1)
        assert ep.baseline(db, row, cache)[0] == 1
        row.update(
            version=1,
            train_requested=True,
            last_seq=db.execute("SELECT last_seq FROM endpoint_models").fetchone()[
                "last_seq"
            ],
        )
        add(tenant, 9)
        assert ep.baseline(db, row, cache)[0] == 1
        add(tenant, 1)
        assert ep.baseline(db, row, cache)[0] == 2
        row.update(version=2, train_requested=False)
        assert ep.baseline(db, row, {})[1].max_samples_ == 70


@pytest.mark.parametrize(
    "address",
    [
        "10.0.0.8",
        "127.0.0.1",
        "169.254.169.254",
        "168.63.129.16",
        "224.0.0.1",
        "100.64.0.1",
    ],
)
async def test_public_site_cannot_resolve_to_local(monkeypatch, address):
    monkeypatch.setenv("MONITOR_PUBLIC_HTTPS", "true")

    async def resolve(*args, **kwargs):
        return [(None, None, None, None, (ip, 443)) for ip in ["8.8.8.8", address]]

    monkeypatch.setattr(ep.asyncio.get_running_loop(), "getaddrinfo", resolve)
    assert await ep.destination("https://shop.example.org/") is None


async def test_public_site_pins_ip_and_preserves_tls_name(monkeypatch):
    monkeypatch.setenv("MONITOR_PUBLIC_HTTPS", "true")

    async def resolve(*args, **kwargs):
        return [(None, None, None, None, ("8.8.8.8", 443))]

    monkeypatch.setattr(ep.asyncio.get_running_loop(), "getaddrinfo", resolve)
    url, headers, extensions = await ep.destination("https://shop.example.org/products")
    assert str(url) == "https://8.8.8.8/products"
    assert headers["Host"] == extensions["sni_hostname"] == "shop.example.org"
    assert await ep.destination("https://shop.example.org:9000/") is None
    assert await ep.destination("http://shop.example.org/") is None
    monkeypatch.setenv("MONITOR_PUBLIC_HTTPS", "false")
    assert await ep.destination("https://shop.example.org/") is None


async def test_container_skips_host_process_discovery(monkeypatch):
    class Database:
        def execute(self, sql):
            return self

        def fetchall(self):
            return [{"kind": "resources", "resource_id": "frontend"}]

    def forbidden():
        raise AssertionError("Standalone worker should not inspect the host")

    monkeypatch.setattr(ep, "resources", forbidden)
    await ep.collect(Database(), {}, standalone=True)
