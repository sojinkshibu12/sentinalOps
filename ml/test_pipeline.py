import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import numpy as np
import pandas as pd

from ml.training.data import LOCAL, ML, clean, local_data, local_recording
from ml.training.prepare import SPLITS, chronological, engineer, prepare
from ml.training.train import RULES, load_split, select, static_alerts


def recording():
    return pd.concat(
        [local_data(), local_recording(ML / "datasets/local_extra.csv", range(7, 11))],
        ignore_index=True,
    )


class PipelineTests(TestCase):
    def test_clean(self):
        frame = pd.DataFrame({"time": [1, 1], "cpu": [0.5, 0.5]})
        self.assertEqual(len(clean(frame, ["time"], ["cpu"])), 1)
        for invalid in [0.6, -1, np.inf, 1.2]:
            with self.assertRaises(ValueError):
                clean(frame.assign(cpu=[0.5, invalid]), ["time"], ["cpu"])
        with self.assertRaises(ValueError):
            clean(frame.assign(time=[1, 2], cpu=[1.1, np.nan]), ["time"], ["cpu"])

    def test_split_by_time(self):
        data = chronological(recording().sample(frac=1, random_state=5))
        self.assertEqual(data.groupby("case").split.nunique().max(), 1)
        self.assertEqual(
            data.groupby("split").size().loc[list(SPLITS)].tolist(), [288, 96, 96]
        )
        self.assertTrue(data.observed_at.is_monotonic_increasing)
        self.assertEqual(data.split.unique().tolist(), list(SPLITS))
        data.loc[0, "observed_at"] = data.observed_at.max()
        with self.assertRaises(ValueError):
            chronological(data)

    def test_rolling_and_rates(self):
        data = pd.DataFrame(
            {
                "case": [1, 1, 1, 2],
                "cpu": [2, 4, 8, 1],
                "observed_at": pd.to_datetime([1, 3, 4, 6], unit="s", utc=True),
            }
        )
        result = engineer(data, ["cpu"], 2)
        np.testing.assert_allclose(result.cpu_mean, [2, 3, 6, 1])
        np.testing.assert_allclose(result.cpu_std, [0, 1, 2, 0])
        np.testing.assert_allclose(result.cpu_per_second, [np.nan, 1, 4, np.nan])
        pd.testing.assert_frame_equal(
            result.iloc[:2], engineer(data.iloc[:2], ["cpu"], 2)
        )

    def test_imputation_and_integrity(self):
        data = chronological(recording())
        data.loc[data.split.ne("train"), "latency_ms"] = 10000
        with TemporaryDirectory() as tmp:
            prepare("local", data, Path(tmp))
            folder = Path(tmp) / "local"
            config = json.loads((folder / "preprocessing.json").read_text())
            healthy = data.split.eq("train") & data.label.eq(0)
            self.assertEqual(
                config["healthy_medians"]["latency_ms"],
                data.loc[healthy, "latency_ms"].median(),
            )
            self.assertTrue(set(LOCAL).issubset(config["columns"]))
            self.assertFalse(
                {"case", "scenario", "observed_at", "label", "split"}.intersection(
                    config["columns"]
                )
            )
            train = load_split(folder, config, "train")
            self.assertTrue(np.isfinite(train[config["columns"]]).all().all())
            offline = train[train.scenario.eq("failure")]
            self.assertTrue(static_alerts(offline, RULES["local"]).eq(1).all())
            (folder / "train.parquet").write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                load_split(folder, config, "train")

    def test_training_excludes_faults(self):
        train = pd.DataFrame({"cpu": [0.1, 0.2, 0.3, 1.0], "label": [0, 0, 0, 1]})
        model, best, trials = select(train, train, ["cpu"])
        self.assertEqual(model.max_samples_, 3)
        self.assertEqual(len(trials), 4)
        self.assertEqual(best["balanced_accuracy"], trials.balanced_accuracy.max())
