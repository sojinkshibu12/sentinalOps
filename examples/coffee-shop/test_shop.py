import httpx
import pytest
import shop


@pytest.fixture
def client():
    shop.samples.clear()
    shop.expires = 0
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=shop.app), base_url="http://127.0.0.1"
    )


@pytest.mark.asyncio
async def test_checkout_and_recovery(client):
    async with client:
        assert (await client.get("/api/products")).status_code == 200
        order = {"items": {"sun": 2, "moon": 1}}
        assert (await client.post("/api/checkout", json=order)).json()["total"] == 4900
        for invalid in [{}, {"sun": 0}, {"sun": 11}, {"unknown": 1}, {"moon": True}]:
            assert (
                await client.post("/api/checkout", json={"items": invalid})
            ).status_code == 422
        assert (await client.post("/scenario", json={"name": "outage"})).is_success
        assert (await client.get("/health")).status_code == 503
        assert (await client.post("/api/checkout", json=order)).status_code == 503
        metrics = (await client.get("/metrics.json")).json()
        assert metrics["error_rate"] >= 0.05
        assert 0 < metrics["remaining"] <= 120
        shop.expires = 0
        assert (await client.get("/health")).is_success
        assert (await client.post("/api/checkout", json=order)).is_success
        assert (
            await client.post("/scenario", json={"name": "invalid"})
        ).status_code == 422


@pytest.mark.asyncio
async def test_slow_requests(client):
    async with client:
        await client.post("/scenario", json={"name": "slow"})
        assert (await client.get("/api/products")).is_success
        assert (await client.get("/metrics.json")).json()["latency_ms"] >= 1000
        await client.post("/scenario", json={"name": "normal"})
