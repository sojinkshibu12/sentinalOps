"""Validate incident experiments and build backward-looking window features."""

from pathlib import Path

import numpy as np
import pandas as pd

from ml.datasets.fetch_rca import CASES, ROOT

ML = Path(__file__).resolve().parents[1]
LOCAL = ["cpu", "memory", "requests_per_second", "error_rate", "latency_ms"]
RCA = ["adservice_cpu", "adservice_mem", "frontend_cpu", "frontend_mem"]
SCENARIOS = {
    "normal",
    "high_traffic",
    "cpu",
    "memory",
    "slow_db",
    "http_errors",
    "failure",
}


def clean(frame, keys, signals):
    """Drop identical measurements, rejecting ambiguous keys and invalid values."""
    frame = frame.drop_duplicates()
    if frame[keys].isna().any().any() or frame.duplicated(keys).any():
        raise ValueError("Missing or conflicting observation key")
    for signal in signals:
        values = frame[signal].dropna()
        if not np.isfinite(values).all() or values.lt(0).any():
            raise ValueError(f"Invalid {signal}")
        if signal in ("cpu", "memory", "error_rate") and values.gt(1).any():
            raise ValueError(f"Invalid ratio for {signal}")
    return frame.sort_values(keys).reset_index(drop=True)


def local_recording(path: Path, runs: range) -> pd.DataFrame:
    frame = pd.read_csv(path, parse_dates=["observed_at"])
    frame["observed_at"] = pd.to_datetime(frame.observed_at, utc=True, errors="raise")
    frame = clean(frame, ["run_id", "observed_at"], LOCAL)
    if set(frame.run_id) != set(runs):
        raise ValueError(f"Expected runs {runs}")
    for _, run in frame.groupby("run_id"):
        if (
            run.scenario.value_counts().to_dict()
            != {s: 12 if s == "normal" else 6 for s in SCENARIOS}
            or not run.observed_at.is_monotonic_increasing
        ):
            raise ValueError("Missing scenario or out-of-order data")
    if not np.allclose(
        frame[LOCAL].isna().mean(axis=1) * 100, frame.missing_metric_percentage
    ):
        raise ValueError("Missing-signal percentage disagrees with measurements")
    return frame.assign(
        case=frame.run_id,
        label=frame.scenario.ne("normal").astype(int),
    )


def local_data() -> pd.DataFrame:
    """Original six-run notebook split."""
    frame = local_recording(ML / "datasets/local.csv", range(1, 7))
    return frame.assign(
        split=frame.run_id.map(
            {1: "train", 2: "train", 3: "train", 4: "train", 5: "validation", 6: "test"}
        ),
    )


def rca_data() -> pd.DataFrame:
    """Aggregate fixed signals into non-overlapping 30-second windows within each case."""
    index = pd.read_parquet(ROOT / "cases.parquet").set_index("case")
    if not index.index.is_unique:
        raise ValueError("Duplicate RCAEval case IDs")
    windows = []
    for case in CASES:
        row = index.loc[case]
        raw = clean(
            pd.read_parquet(ROOT / case / "metrics.parquet", columns=["time", *RCA]),
            ["time"],
            RCA,
        )
        if len(raw) != row.n_timesteps:
            raise ValueError(f"Unexpected timestamps in {case}")
        if not raw.time.min() < row.inject_time < raw.time.max():
            raise ValueError(f"Invalid injection time for {case}")
        # Windows use wall-clock boundaries independent of the fault schedule.
        groups = raw.groupby(raw.time // 30)
        bounds = groups.time.agg(["min", "max"])
        complete = (bounds.index * 30 >= raw.time.min()) & (
            bounds.index * 30 + 29 <= raw.time.max()
        )
        normal = bounds["max"] < row.inject_time
        faulty = bounds["min"] >= row.inject_time
        data = groups[RCA].mean().loc[complete & (normal | faulty)].copy()
        data["observed_at"] = pd.to_datetime(data.index * 30 + 29, unit="s", utc=True)
        data["case"] = case
        data["label"] = faulty.loc[data.index].astype(int)
        data["scenario"] = np.where(data.label.eq(0), "normal", row.fault)
        data["split"] = {
            1: "train",
            2: "train",
            3: "train",
            4: "validation",
            5: "test",
        }[row.repetition]
        windows.append(data)
    return pd.concat(windows, ignore_index=True)


def features(frame: pd.DataFrame, signals: list[str]) -> pd.DataFrame:
    """Keep only measurements, completeness and changes from the last window."""
    values = frame[signals].replace([np.inf, -np.inf], np.nan)
    deltas = values.groupby(frame.case, sort=False).diff().abs().add_suffix("_change")
    return pd.concat(
        [values, deltas, values.isna().mean(axis=1).rename("missing_fraction")], axis=1
    )
