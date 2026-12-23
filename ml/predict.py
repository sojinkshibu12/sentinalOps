"""Score recorded lab runs using the selected local Isolation Forest."""

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ml.training.data import LOCAL, ML, clean
from ml.training.prepare import engineer

MODEL_DIR = ML / "models/isolation/local"


def load_detector():
    config_path = MODEL_DIR / "preprocessing.json"
    model_path = MODEL_DIR / "anomaly_model.pkl"
    if not config_path.exists() or not model_path.exists():
        raise FileNotFoundError(
            "Run python -m ml.training.prepare and python -m ml.training.train first"
        )
    config = json.loads(config_path.read_text())
    if (
        config["dataset"] != "local"
        or config["signals"] != LOCAL
        or config["version"] != 1
    ):
        raise ValueError("Expected the local v1 preprocessing configuration")
    model = joblib.load(model_path)
    return model, config


def transform(data, config):
    features = engineer(
        data.astype(dict.fromkeys(LOCAL, float)), LOCAL, config["rolling_windows"]
    )
    features = features[config["columns"]].fillna(config["healthy_medians"])
    if not np.isfinite(features).all().all():
        raise ValueError("Invalid model input")
    return features


def predict(records: pd.DataFrame) -> pd.DataFrame:
    """Replay independent runs, without using labels or fitting on incoming data."""
    keys = ["run_id", "observed_at"]
    data = records[keys + LOCAL].copy()
    data["observed_at"] = pd.to_datetime(data.observed_at, utc=True)
    data = clean(data, keys, LOCAL).rename(columns={"run_id": "case"})
    intervals = data.groupby("case").observed_at.diff().dt.total_seconds()
    cadence = intervals.groupby(data.case).median()
    if data.empty or not cadence.between(0.4, 0.75).all() or intervals.gt(1).any():
        raise ValueError(
            "Expected consecutive 0.5-second lab samples, at least two per run"
        )

    model, config = load_detector()
    features = transform(data, config)
    scores = -model.score_samples(features)
    return data.rename(columns={"case": "run_id"})[keys].assign(
        anomaly_score=scores,
        anomaly=scores >= config["threshold"],
        missing_data=features.missing_fraction >= config["rules"]["missing_fraction"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "csv", nargs="?", type=Path, default=ML / "datasets/local_extra.csv"
    )
    args = parser.parse_args()
    results = predict(pd.read_csv(args.csv))
    print(results.to_csv(index=False), end="")


if __name__ == "__main__":
    main()
