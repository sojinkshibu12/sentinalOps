"""Advisory inference for the local Isolation Forest. No incident writes."""

import asyncio
import json
import logging
import os
from collections import OrderedDict
from contextlib import asynccontextmanager, suppress
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID

import pandas as pd
from aiokafka import AIOKafkaConsumer, AIOKafkaProducer, TopicPartition
from fastapi import FastAPI, HTTPException
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from ml.predict import load_detector, transform
from ml.training.data import LOCAL

INPUT = "telemetry.metrics.v1"
OUTPUT = "ai.prediction.v1"
DLQ = "ai.prediction.dlq"
LOG = logging.getLogger("uvicorn.error")
Ratio = Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]
Measurement = Annotated[float, Field(strict=True, ge=0, le=1e15, allow_inf_nan=False)]


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID
    tenant_id: UUID
    source_id: str = Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,127}$")
    observed_at: AwareDatetime
    cpu: Ratio | None
    memory: Ratio | None
    latency_ms: Measurement | None
    requests_per_second: Measurement | None
    error_rate: Ratio | None
    kafka_consumer_lag: int | None = Field(default=None, ge=0, strict=True)
    pod_restarts: int | None = Field(default=None, ge=0, strict=True)
    database_latency_ms: Measurement | None = None
    missing_metric_percentage: float = Field(
        strict=True, ge=0, le=100, allow_inf_nan=False
    )

    @field_validator("observed_at", mode="before")
    @classmethod
    def utc(cls, value):
        if not isinstance(value, str) or not value.endswith("Z"):
            raise ValueError("Expected a UTC timestamp ending in Z")
        return value

    @model_validator(mode="after")
    def validate_missing(self):
        if (
            sum(getattr(self, k) is None for k in LOCAL) * 20
            != self.missing_metric_percentage
        ):
            raise ValueError("Missing percentage must match null metrics")
        return self


class Prediction(BaseModel):
    source: str
    anomaly: bool
    score: Ratio
    threshold: Ratio
    model_version: str
    mode: Literal["shadow"] = "shadow"
    history_size: int
    missing_data: bool


class Detector:
    def __init__(self):
        self.model, self.config = load_detector()
        if self.config["columns"] != list(self.model.feature_names_in_):
            raise ValueError("Model and feature order differ")
        self.window = self.config["rolling_windows"]

    def predict(self, samples: list[Snapshot]) -> Prediction:
        latest = samples[-1]
        data = pd.DataFrame(
            [sample.model_dump(include={*LOCAL, "observed_at"}) for sample in samples]
        )
        features = transform(data.assign(case=0), self.config).tail(1)
        score = float(-self.model.score_samples(features)[0])
        threshold = self.config["threshold"]
        return Prediction(
            source=latest.source_id,
            score=score,
            threshold=threshold,
            anomaly=score >= threshold,
            model_version=f"v{self.config['version']}",
            history_size=len(samples),
            missing_data=latest.missing_metric_percentage / 100
            >= self.config["rules"]["missing_fraction"],
        )


def problems(sample):
    checks = {
        "high-error-rate": (sample.error_rate or 0) >= 0.05,
        "database-latency": (sample.database_latency_ms or 0) >= 500
        or (sample.source_id == "postgresql" and (sample.latency_ms or 0) >= 500),
        "pod-restarts": (sample.pod_restarts or 0) > 0,
        "kafka-consumer-lag": (sample.kafka_consumer_lag or 0) >= 1000,
        "high-cpu": (sample.cpu or 0) >= 0.85,
        "high-memory": (sample.memory or 0) >= 0.85,
        "latency": (sample.latency_ms or 0) >= 500,
    }
    return [key for key, value in checks.items() if value]


class Stream:
    def __init__(self, detector):
        self.detector = detector
        self.history = OrderedDict()
        self.failures = 0
        self.retry_at = 0
        self.mode = os.getenv("PREDICTION_MODE", "shadow")
        if self.mode not in ("active", "shadow"):
            raise ValueError("Unknown PREDICTION_MODE")

    async def score(self, samples, signals):
        if self.detector and monotonic() >= self.retry_at:
            try:
                async with asyncio.timeout(2):
                    result = await asyncio.to_thread(self.detector.predict, samples)
                self.failures = 0
                return result
            except Exception:
                LOG.exception("Inference unavailable, applying static rules")
                self.failures += 1
                if self.failures >= 3:
                    self.retry_at = monotonic() + 30
        sample = samples[-1]
        return Prediction(
            source=sample.source_id,
            anomaly=bool(signals),
            score=float(bool(signals)),
            threshold=0.5,
            model_version="rules-v1",
            history_size=len(samples),
            missing_data=sample.missing_metric_percentage >= 50,
        )

    async def publish(self, record, producer):
        try:
            sample = Snapshot.model_validate_json(record.value or b"")
        except ValidationError:
            body = {
                "topic": record.topic,
                "partition": record.partition,
                "offset": record.offset,
                "reason": "invalid telemetry",
            }
            await producer.send_and_wait(DLQ, json.dumps(body).encode(), key=record.key)
            return
        key = (sample.tenant_id, sample.source_id)
        history = self.history.get(key, [])
        if any(item.event_id == sample.event_id for item in history):
            return
        if history:
            gap = (sample.observed_at - history[-1].observed_at).total_seconds()
            if gap <= 0:
                LOG.warning(
                    "Skipping stale observation partition=%s offset=%s",
                    record.partition,
                    record.offset,
                )
                return
            if gap > 45:
                history = []
        samples = [*history, sample][-(self.detector.window if self.detector else 5) :]
        signals = problems(sample)
        result = await self.score(samples, signals)
        body = sample.model_dump(
            mode="json", include={"event_id", "tenant_id", "observed_at"}
        )
        body.update(result.model_dump())
        body.update(
            mode=self.mode,
            problems=signals,
            error_rate=sample.error_rate,
            cpu=sample.cpu,
            memory=sample.memory,
            requests_per_second=sample.requests_per_second,
            latency_ms=sample.latency_ms,
        )
        await producer.send_and_wait(
            OUTPUT,
            json.dumps(body, allow_nan=False).encode(),
            key=record.key,
            headers=list(record.headers or ()),
        )
        self.history[key] = samples
        self.history.move_to_end(key)
        if len(self.history) > 4096:
            self.history.popitem(last=False)
        LOG.info(
            "Published %s event=%s score=%.4f", OUTPUT, sample.event_id, result.score
        )

    async def handle(self, record, producer, consumer):
        await self.publish(record, producer)
        await consumer.commit(
            {TopicPartition(record.topic, record.partition): record.offset + 1}
        )


async def consume(app, brokers):
    backoff = 1
    while True:
        try:
            async with (
                AIOKafkaProducer(
                    bootstrap_servers=brokers, enable_idempotence=True
                ) as producer,
                AIOKafkaConsumer(
                    INPUT,
                    bootstrap_servers=brokers,
                    group_id="sentinelops-local-isolation-v1",
                    auto_offset_reset="latest",
                    enable_auto_commit=False,
                ) as consumer,
            ):
                stream = Stream(app.state.detector)
                while True:
                    batches = await consumer.getmany(timeout_ms=1000, max_records=10)
                    app.state.ready = bool(consumer.assignment())
                    for records in batches.values():
                        for record in records:
                            async with asyncio.timeout(30):
                                await stream.handle(record, producer, consumer)
                                backoff = 1
        except Exception:
            app.state.ready = False
            LOG.exception("Kafka processing failed. Retrying in %s seconds", backoff)
            await asyncio.sleep(backoff)
            backoff = min(30, backoff * 2)


@asynccontextmanager
async def lifespan(app):
    try:
        app.state.detector = await asyncio.to_thread(Detector)
    except (OSError, ValueError, ImportError, EOFError):
        LOG.exception("Model unavailable. Kafka will use static rules until restart")
        app.state.detector = None
    brokers = os.getenv("KAFKA_BOOTSTRAP_SERVERS")
    app.state.ready = not brokers
    task = asyncio.create_task(consume(app, brokers)) if brokers else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


app = FastAPI(title="SentinelOps anomaly inference", lifespan=lifespan)


@app.get("/health/live")
async def live():
    return {"status": "up"}


@app.get("/health/ready")
async def ready():
    if not app.state.ready:
        raise HTTPException(503, "Waiting for Kafka assignment")
    return {
        "status": "ready" if app.state.detector else "degraded",
        "mode": os.getenv("PREDICTION_MODE", "shadow"),
    }


@app.post("/predict")
def predict(snapshot: Snapshot) -> Prediction:
    """Score one independent snapshot without changing Kafka history."""
    if not app.state.detector:
        raise HTTPException(503, "Model unavailable")
    return app.state.detector.predict([snapshot])
