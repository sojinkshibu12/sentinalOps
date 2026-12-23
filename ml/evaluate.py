"""Evaluate the frozen local detector without refitting or changing its cutoff."""

import json
import os
from hashlib import sha256
from time import perf_counter_ns

import numpy as np
import pandas as pd
from sklearn.metrics import (
    auc,
    average_precision_score,
    confusion_matrix,
    precision_recall_curve,
    precision_recall_fscore_support,
)

from ml.lab.persistent import FAULTS, TRACE
from ml.predict import MODEL_DIR, load_detector, transform
from ml.training.data import ML
from ml.training.prepare import PROCESSED
from ml.training.train import load_split

REPORT = ML / "evaluation/day13.json"
TARGETS = {"precision": 0.75, "recall": 0.80, "f1": 0.77}
DEADLINE = 90


def classification(labels, scores, threshold):
    alerts = np.asarray(scores) >= threshold
    tn, fp, fn, tp = confusion_matrix(labels, alerts, labels=[0, 1]).ravel().tolist()
    if not (tn + fp and tp + fn):
        raise ValueError("Test data must include healthy and fault windows")
    precision, recall, f1, _ = precision_recall_fscore_support(
        labels, alerts, average="binary", zero_division=0
    )
    p, r, _ = precision_recall_curve(labels, scores)
    return {
        "precision": float(precision),
        "recall": float(recall),
        "f1": float(f1),
        "true_negative": tn,
        "false_positive": fp,
        "false_negative": fn,
        "true_positive": tp,
        "false_alarm_rate": fp / (fp + tn),
        "pr_auc": float(auc(r, p)),
        "average_precision": float(average_precision_score(labels, scores)),
    }


def benchmark(model, features):
    """Measure one already-prepared feature vector per call after warm-up."""
    model.score_samples(features.iloc[:1])
    scores, timings = [], []
    for i in range(len(features)):
        row = features.iloc[i : i + 1]
        start = perf_counter_ns()
        score = -model.score_samples(row)[0]
        timings.append((perf_counter_ns() - start) / 1e6)
        scores.append(score)
    return np.array(scores), {
        "latency_p50_ms": float(np.median(timings)),
        "latency_p95_ms": float(np.percentile(timings, 95)),
        "latency_max_ms": max(timings),
        "latency_mean_ms": float(np.mean(timings)),
    }


def delay_summary(trace, threshold):
    if set(trace.case) != set(FAULTS) or not np.allclose(
        trace.threshold, threshold, rtol=0, atol=1e-12
    ):
        raise ValueError(
            "Missing trials or stale cutoff. Run python -m ml.lab.persistent"
        )
    summary = {}
    for fault, group in trace.groupby("case"):
        active = group.loc[group.scenario.eq(fault)]
        times = active.delay_s
        if (
            times.empty
            or not np.isfinite(times).all()
            or times.min() < 0
            or times.max() < DEADLINE
            or not times.is_monotonic_increasing
        ):
            raise ValueError(f"Incomplete trial for {fault}")
        # An alarm already active before injection cannot detect a new fault.
        rising = group.alert & ~group.alert.shift(fill_value=False)
        hits = times[rising.loc[active.index]]
        summary[fault] = {
            "duration_s": float(times.max()),
            "first_alert_s": float(hits.iloc[0]) if len(hits) else None,
            "meets_deadline": bool(len(hits) and hits.iloc[0] <= DEADLINE),
            "alert_windows": int(active.alert.sum()),
            "fault_windows": len(times),
            "baseline_alerts": int(
                group.loc[group.scenario.eq("normal"), "alert"].sum()
            ),
        }
    return summary


def main():
    model, config = load_detector()
    threshold = config["threshold"]
    test = load_split(PROCESSED / "local", config, "test")
    scores, latency = benchmark(model, test[config["columns"]])
    metrics = classification(test.label, scores, threshold) | latency
    trace = pd.read_csv(TRACE)
    trace["observed_at"] = pd.to_datetime(trace.elapsed, unit="s", utc=True)
    replay = -model.score_samples(transform(trace, config))
    if not np.allclose(replay, trace.score) or not np.array_equal(
        trace.alert, trace.score >= threshold
    ):
        raise ValueError(
            "Trial scores differ from model. Run python -m ml.lab.persistent"
        )
    delays = delay_summary(trace, threshold)
    passed = {key: metrics[key] >= target for key, target in TARGETS.items()}
    passed["latency_p95_ms"] = latency["latency_p95_ms"] < 100
    passed["detection_delay_s"] = all(d["meets_deadline"] for d in delays.values())
    report = {
        "model_sha256": sha256(
            (MODEL_DIR / "anomaly_model.pkl").read_bytes()
        ).hexdigest(),
        "test": config["splits"]["test"],
        "threshold": threshold,
        "metrics": metrics,
        "sustained_trials": delays,
        "targets": {
            **TARGETS,
            "latency_p95_ms": "<100",
            "detection_delay_s": "<=90 per fault",
        },
        "passed": passed,
    }
    REPORT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(REPORT.read_text(), flush=True)
    os.environ.update(MLFLOW_DISABLE_TELEMETRY="true", MLFLOW_DISABLE_AGENT_HINT="1")
    import mlflow

    mlflow.set_tracking_uri("sqlite:///" + str(ML / "mlflow.db"))
    name = "local-model-evaluation"
    if not mlflow.get_experiment_by_name(name):
        mlflow.create_experiment(
            name, artifact_location=(ML / "mlruns" / name).as_uri()
        )
    mlflow.set_experiment(name)
    with mlflow.start_run(run_name="day13-isolation"):
        mlflow.log_params(
            {
                "threshold": threshold,
                "model_sha256": report["model_sha256"],
                "test_sha256": report["test"]["sha256"],
            }
        )
        mlflow.log_metrics(metrics)
        for fault, trial in delays.items():
            mlflow.log_metric(f"{fault}_within_90s", int(trial["meets_deadline"]))
            if trial["first_alert_s"] is not None:
                mlflow.log_metric(f"{fault}_delay_s", trial["first_alert_s"])
        mlflow.log_artifact(str(REPORT))
        mlflow.log_artifact(str(TRACE))


if __name__ == "__main__":
    main()
