from unittest import TestCase, skipUnless

import numpy as np
import pandas as pd

from ml.predict import MODEL_DIR, predict
from ml.training.data import ML


class PredictionTests(TestCase):
    def test_reject_collector_cadence(self):
        records = pd.read_csv(ML / "datasets/local.csv", nrows=5)
        records["observed_at"] = pd.date_range("2026-01-01", periods=5, freq="30s")
        with self.assertRaisesRegex(ValueError, "0.5-second"):
            predict(records)

    @skipUnless((MODEL_DIR / "scores.parquet").exists(), "Train local model first")
    def test_replay_saved_scores_without_labels(self):
        records = pd.read_csv(ML / "datasets/local_extra.csv").drop(columns="scenario")
        actual = predict(records)
        expected = pd.read_parquet(MODEL_DIR / "scores.parquet")
        expected = expected[expected.case.isin(records.run_id)].sort_values(
            ["case", "observed_at"]
        )
        np.testing.assert_allclose(actual.anomaly_score, expected.anomaly_score)
        np.testing.assert_array_equal(actual.anomaly, expected.alert)
        self.assertEqual(actual.missing_data.sum(), 24)
