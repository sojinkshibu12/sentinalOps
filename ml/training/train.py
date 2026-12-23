"""Select an Isolation Forest with validation labels, then score the held-out set."""

import hashlib
import json
import os

import joblib
import pandas as pd
from sklearn.ensemble import IsolationForest

from ml.training.data import ML
from ml.training.evaluate import calibrate, evaluate
from ml.training.prepare import PROCESSED, SIGNALS, SPLITS

GRID = [(200, 256), (200, 64), (100, 32), (300, 128)]
RULES = {
    "local": {
        "cpu": 0.85,
        "memory": 0.85,
        "latency_ms": 100,
        "error_rate": 0.05,
        "missing_fraction": 0.5,
    },
    "rcaeval": {
        "adservice_cpu": 85,
        "frontend_cpu": 85,
        "adservice_mem": 512 * 1024**2,
        "frontend_mem": 512 * 1024**2,
        "missing_fraction": 0.5,
    },
}


def load_split(directory, config, split):
    path = directory / f"{split}.parquet"
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != config["splits"][split]["sha256"]
    ):
        raise ValueError(f"Changed {split} dataset. Run python -m ml.training.prepare")
    return pd.read_parquet(path)


def select(train, valid, columns):
    healthy = train.loc[train.label.eq(0), columns]
    candidates = []
    for trees, samples in GRID:
        model = IsolationForest(
            n_estimators=trees,
            max_samples=min(samples, len(healthy)),
            random_state=42,
            n_jobs=1,
        )
        model.fit(healthy)
        scores = -model.score_samples(valid[columns])
        threshold = calibrate(valid.label, scores)
        metrics = evaluate(valid.label, scores, threshold)
        candidates.append(
            (
                model,
                dict(
                    trees=trees,
                    requested_samples=samples,
                    effective_samples=model.max_samples_,
                    threshold=threshold,
                    **metrics,
                ),
            )
        )
    # Stable ties favour the initial configuration.
    winner = max(candidates, key=lambda pair: pair[1]["balanced_accuracy"])
    return *winner, pd.DataFrame([params for _, params in candidates])


def static_alerts(data, rules):
    return (
        data[list(rules)].ge(pd.Series(rules), axis="columns").any(axis=1).astype(int)
    )


def train_dataset(name, mlflow):
    directory = PROCESSED / name
    config = json.loads((directory / "preprocessing.json").read_text())
    columns = config["columns"]
    train, valid = (load_split(directory, config, s) for s in SPLITS[:2])
    model, selected, trials = select(train, valid, columns)
    cutoff = selected["threshold"]
    out = ML / "models/isolation" / name
    out.mkdir(exist_ok=True, parents=True)
    report = ML / "evaluation" / f"{name}-isolation.csv"
    trials.to_csv(
        ML / "evaluation" / f"{name}-tuning.csv", index=False, float_format="%.10f"
    )
    rows = []
    predictions = []
    for split, part in zip(
        SPLITS, [train, valid, load_split(directory, config, "test")], strict=True
    ):
        scores = -model.score_samples(part[columns])
        rules = static_alerts(part, RULES[name])
        predictions.append(
            part[["case", "observed_at", "scenario", "split", "label"]].assign(
                anomaly_score=scores, alert=scores >= cutoff, static_alert=rules
            )
        )
        for detector, values, limit in [
            ("isolation", scores, cutoff),
            ("static", rules, 1),
        ]:
            metrics = evaluate(part.label, values, limit)
            rows.append(dict(split=split, detector=detector, **metrics))
            mlflow.log_metrics(
                {f"{detector}_{split}_{key}": value for key, value in metrics.items()}
            )
    pd.DataFrame(rows).to_csv(report, index=False, float_format="%.6f")
    pd.concat(predictions).to_parquet(out / "scores.parquet", index=False)
    config.update(
        threshold=cutoff,
        score="-score_samples",
        rules=RULES[name],
        seed=42,
        n_estimators=model.n_estimators,
        max_samples=model.max_samples_,
    )
    (out / "preprocessing.json").write_text(json.dumps(config, indent=2) + "\n")
    joblib.dump(model, out / "anomaly_model.pkl")
    mlflow.log_params(
        {
            **model.get_params(),
            "dataset": name,
            "threshold": cutoff,
            "rolling_windows": config["rolling_windows"],
            "version": config["version"],
        }
    )
    mlflow.log_artifacts(str(out))
    mlflow.log_artifact(str(report))
    mlflow.log_artifact(str(ML / "evaluation" / f"{name}-tuning.csv"))
    print(
        name,
        "selected",
        model.n_estimators,
        "trees,",
        model.max_samples_,
        "samples, cutoff",
        cutoff,
    )
    print(pd.DataFrame(rows).tail(2).to_string(index=False))


def main():
    os.environ.update(MLFLOW_DISABLE_TELEMETRY="true", MLFLOW_DISABLE_AGENT_HINT="1")
    import mlflow

    mlflow.set_tracking_uri("sqlite:///" + str(ML / "mlflow.db"))
    experiment = "chronological-isolation"
    if not mlflow.get_experiment_by_name(experiment):
        mlflow.create_experiment(
            experiment, artifact_location=(ML / "mlruns" / experiment).as_uri()
        )
    mlflow.set_experiment(experiment)
    for name in SIGNALS:
        with mlflow.start_run(run_name=name):
            train_dataset(name, mlflow)


if __name__ == "__main__":
    main()
