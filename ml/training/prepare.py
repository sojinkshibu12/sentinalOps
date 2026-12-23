"""Build chronological datasets without crossing experiment boundaries."""

import hashlib
import json

import numpy as np
import pandas as pd

from ml.datasets.fetch_rca import REVISION
from ml.training.data import LOCAL, ML, RCA, local_data, local_recording, rca_data

SPLITS = ("train", "validation", "test")
WINDOW = 5
PROCESSED = ML / "datasets/processed"
SIGNALS = {"local": LOCAL, "rcaeval": RCA}


def chronological(frame):
    bounds = frame.groupby("case").observed_at.agg(["min", "max"]).sort_values("min")
    if len(bounds) < 5 or len(bounds) % 5:
        raise ValueError("Exact 60/20/20 requires a multiple of five cases")
    if bounds["min"].le(bounds["max"].shift().cummax()).any():
        raise ValueError("Overlapping experiments")
    fifth = len(bounds) // 5
    bounds["split"] = np.repeat(SPLITS, [3 * fifth, fifth, fifth])
    data = frame.sort_values("observed_at").reset_index(drop=True)
    data["split"] = data.case.map(bounds.split)
    if (
        not data.label.isin([0, 1]).all()
        or data.groupby("split").label.nunique().min() != 2
    ):
        raise ValueError(
            "Both baseline and intervention windows required in each split"
        )
    return data


def engineer(data, signals, window=WINDOW):
    """Transform ordered observations with current and prior measurements only."""
    values = data[signals]
    history = values.groupby(data.case, sort=False)
    elapsed = data.observed_at.groupby(data.case).diff().dt.total_seconds()
    if elapsed.le(0).any():
        raise ValueError("Expected strictly increasing timestamps within cases")
    rolling = history.rolling(window, min_periods=1)
    mean = rolling.mean().droplevel(0)
    std = rolling.std(ddof=0).droplevel(0)
    rate = history.diff().div(elapsed, axis=0)
    return pd.concat(
        [
            values,
            mean.add_suffix("_mean"),
            std.add_suffix("_std"),
            rate.add_suffix("_per_second"),
            values.isna().mean(axis=1).rename("missing_fraction"),
        ],
        axis=1,
    )


def prepare(name, frame, destination=PROCESSED):
    data = chronological(frame)
    signals = SIGNALS[name]
    x = engineer(data, signals)
    healthy = data.split.eq("train") & data.label.eq(0)
    medians = x.loc[healthy].median()
    if not np.isfinite(medians).all():
        raise ValueError("A feature lacks healthy training measurements")
    x = x.fillna(medians)
    if not np.isfinite(x).all().all():
        raise ValueError("Nonfinite features")
    table = pd.concat(
        [data[["case", "observed_at", "scenario", "label", "split"]], x], axis=1
    )
    directory = destination / name
    directory.mkdir(parents=True, exist_ok=True)
    config = {
        "version": 1,
        "dataset": name,
        "signals": signals,
        "columns": x.columns.tolist(),
        "rolling_windows": WINDOW,
        "std_ddof": 0,
        "rate_unit": "second",
        "healthy_medians": medians.to_dict(),
        "source_revision": REVISION if name == "rcaeval" else "local",
        "splits": {},
    }
    for split in SPLITS:
        part = table[table.split.eq(split)]
        path = directory / f"{split}.parquet"
        part.to_parquet(path, index=False)
        config["splits"][split] = {
            "cases": part.case.unique().tolist(),
            "windows": len(part),
            "healthy": int(part.label.eq(0).sum()),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
        print(name, split, part.case.nunique(), "experiments,", len(part), "windows")
    (directory / "preprocessing.json").write_text(json.dumps(config, indent=2) + "\n")


def main():
    extra = local_recording(ML / "datasets/local_extra.csv", range(7, 11))
    prepare("local", pd.concat([local_data(), extra], ignore_index=True))
    prepare("rcaeval", rca_data())


if __name__ == "__main__":
    main()
