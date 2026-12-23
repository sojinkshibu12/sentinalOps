import analysis_api as api
from fastapi.testclient import TestClient

client = TestClient(api.app)


def observation(source, second):
    return {
        "source": source,
        "observed_at": f"2026-12-01T00:00:{second:02d}Z",
        "score": 0.82,
    }


def test_dependency_evidence():
    response = client.post(
        "/analyze",
        json={
            "source": "frontend",
            "anomalies": [
                observation("unrelated", 1),
                observation("frontend", 16),
                observation("order-service", 8),
                observation("postgresql", 11),
                observation("postgresql", 4),
            ],
        },
    )
    assert response.status_code == 200
    results = response.json()["ranking"]
    assert [r["source"] for r in results] == ["postgresql", "order-service", "frontend"]
    assert results[0]["path"] == [
        "frontend",
        "api-gateway",
        "order-service",
        "postgresql",
    ]
    assert results[0]["leadSeconds"] == 12


def test_no_unobserved_target():
    assert (
        client.post(
            "/analyze",
            json={
                "source": "order-service",
                "anomalies": [observation("postgresql", 1)],
            },
        ).status_code
        == 422
    )


def test_limit_and_health(monkeypatch):
    api.requests.clear()
    monkeypatch.setattr(api, "monotonic", lambda: 1)
    data = {"source": "grafana", "anomalies": [observation("grafana", 1)]}
    for _ in range(30):
        assert client.post("/analyze", json=data).status_code == 200
    assert client.post("/analyze", json=data).status_code == 429
    assert client.get("/health").status_code == 200
    api.requests.clear()
