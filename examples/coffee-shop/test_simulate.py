import random
from collections import Counter
from types import SimpleNamespace

import httpx
import pytest
import shop
import simulate


@pytest.mark.parametrize("mode", ["normal", "rush", "incident"])
def test_schedule(mode):
    for duration in [161, 180, 3600]:
        phases = simulate.plan(mode, duration)
        assert sum(p[1] for p in phases) == duration
        assert max(p[2] for p in phases) <= 7
        assert phases[-1][3] == "normal"
        assert (any(p[3] == "slow" for p in phases)) == (mode == "incident")


@pytest.mark.asyncio
async def test_shopping_journey(monkeypatch):
    elapsed = 0

    async def advance(seconds):
        nonlocal elapsed
        elapsed += seconds

    monkeypatch.setattr(simulate, "time", SimpleNamespace(monotonic=lambda: elapsed))
    monkeypatch.setattr(simulate, "asyncio", SimpleNamespace(sleep=advance))
    counts = Counter()
    shop.expires = 0
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=shop.app), base_url=simulate.STORE
    ) as client:
        await simulate.shop(client, random.Random(42), counts, 180)
    assert counts["abandoned"] > 0
    assert (
        counts["carts"] == counts["orders"] + counts["abandoned"] + counts["unfinished"]
    )
    assert counts["units"] >= counts["orders"] > 0
    assert 1600 * counts["units"] <= counts["sales_cents"] <= 1800 * counts["units"]
    assert counts["failed_requests"] == 0


@pytest.mark.asyncio
async def test_recovery_on_failure(monkeypatch):
    async def fail(*args):
        raise RuntimeError("test interruption")

    monkeypatch.setattr(simulate, "plan", lambda *_: [("Slow store", 80, 1, "slow")])
    monkeypatch.setattr(simulate, "shop", fail)
    shop.expires = 0
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=shop.app), base_url=simulate.STORE
    ) as client:
        await client.get("/api/products")
        original_get = client.get

        async def get(path):
            if path == "/":
                return httpx.Response(200, text="<title>Fieldwork Coffee</title>")
            return await original_get(path)

        monkeypatch.setattr(client, "get", get)
        with pytest.raises(ExceptionGroup):
            await simulate.run(client, "incident", 180, 42)
        assert shop.scenario() == "normal"


@pytest.mark.asyncio
@pytest.mark.parametrize("users_target", [1000, 5000])
async def test_ramp_visitors(monkeypatch, tmp_path, users_target):
    import json

    import ramp

    users = set()

    async def instant(traffic, user, seed, delay, finish):
        users.add(user)
        traffic.current["visits"] += 1

    monkeypatch.setattr(ramp, "visitor", instant)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=shop.app), base_url=simulate.STORE
    ) as client:
        await client.get("/api/products")
        path = tmp_path / "live.json"
        report = await ramp.ramp(client, 0.1, 42, path, users_target)
    assert users == set(range(1, users_target + 1))
    assert report["totals"]["visits"] == users_target
    assert (
        tuple(p["counts"]["visits"] for p in report["phases"])
        == ramp.GROUPS[users_target]
    )
    assert json.loads(path.read_text())["status"] == "complete"


@pytest.mark.asyncio
async def test_busy_visitors_make_more_catalog_requests(monkeypatch):
    import ramp

    async def no_wait(_):
        pass

    monkeypatch.setattr(ramp.asyncio, "sleep", no_wait)
    counts = []
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=shop.app), base_url=simulate.STORE
    ) as client:
        # Simulate the page load separately so the test never touches disk.
        original = client.get

        async def get(path, **kwargs):
            if path == "/":
                return httpx.Response(200, request=httpx.Request("GET", simulate.STORE))
            return await original(path, **kwargs)

        monkeypatch.setattr(client, "get", get)
        for users in (1000, 5000):
            traffic = ramp.Traffic(client, users)
            for user in range(1, 21):
                await ramp.visitor(traffic, user, 42, 0, 0)
            counts.append(traffic.current)
    light, busy = counts
    assert busy["requests"] > light["requests"]
    assert busy["comparisons"] > light["comparisons"]
    assert busy["price_checks"] == busy["carts"] > 0
    assert busy["failed_requests"] == 0
