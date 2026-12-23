"""Stateless, bounded dependency analysis over one tenant's observations."""

from collections import deque
from time import monotonic
from typing import Annotated

from fastapi import FastAPI, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

GRAPH = {
    "frontend": ("api-gateway",),
    "api-gateway": ("order-service",),
    "order-service": ("payment-service", "inventory-service", "postgresql"),
}
Name = Annotated[str, Field(pattern="^[a-z0-9][a-z0-9._-]{0,127}$")]
app = FastAPI(title="SentinelOps dependency analysis")
requests = deque()


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Name
    observed_at: AwareDatetime
    score: float = Field(ge=0, le=1, allow_inf_nan=False)


class Analysis(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Name
    anomalies: list[Observation] = Field(min_length=1, max_length=500)


def paths(root):
    found = {root: [root]}
    for node in walk(root):
        for child in GRAPH.get(node, ()):
            if child not in found:
                found[child] = [*found[node], child]
    return found


def walk(root):
    queue = deque([root])
    seen = set()
    while queue:
        node = queue.popleft()
        if node not in seen:
            seen.add(node)
            yield node
            queue.extend(GRAPH.get(node, ()))


def rank(request):
    graph = paths(request.source)
    first = {}
    for item in request.anomalies:
        if item.source in graph and (
            item.source not in first
            or item.observed_at < first[item.source].observed_at
        ):
            first[item.source] = item
    if request.source not in first:
        raise HTTPException(422, "No anomaly for affected source")
    target = first[request.source].observed_at
    # Earliest onset first. Prefer the deeper dependency on exact timestamp ties.
    ordered = sorted(
        first.values(), key=lambda a: (a.observed_at, -len(graph[a.source]), a.source)
    )
    evidence = [
        {
            "source": item.source,
            "path": graph[item.source],
            "firstObserved": item.observed_at,
            "leadSeconds": (target - item.observed_at).total_seconds(),
            "score": item.score,
        }
        for item in ordered
    ]
    return {
        "hypothesis": f"{ordered[0].source} was abnormal first among observed dependencies and the affected source. Verify timing and logs before attributing cause.",
        "ranking": evidence,
    }


@app.get("/health")
async def health():
    return {"status": "up"}


@app.post("/analyze")
async def analyze(request: Analysis):
    now = monotonic()
    while requests and requests[0] <= now - 1:
        requests.popleft()
    if len(requests) >= 30:
        raise HTTPException(
            429, "Analysis capacity reached", headers={"Retry-After": "1"}
        )
    requests.append(now)
    return rank(request)
