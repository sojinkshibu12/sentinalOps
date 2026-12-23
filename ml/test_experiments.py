from unittest import TestCase, skipUnless

import numpy as np
import pandas as pd

from ml.datasets.fetch_rca import CASES, ROOT
from ml.training.data import LOCAL, features, local_data, rca_data
from ml.training.evaluate import calibrate, evaluate


class ExperimentTests(TestCase):
    def test_recording(self):
        data = local_data()
        self.assertEqual(len(data), 288)
        self.assertEqual(data.groupby("case").split.nunique().max(), 1)
        offline = data.scenario.eq("failure")
        self.assertTrue(data.loc[offline, "responses"].eq(0).all())
        self.assertTrue(data.loc[offline, "missing_metric_percentage"].eq(80).all())
        self.assertTrue(data.loc[~offline, LOCAL].notna().all().all())

    def test_history_is_causal_and_resets(self):
        frame = pd.DataFrame({"case": [1, 1, 2], "cpu": [1, 4, 8], "label": [0, 1, 0]})
        result = features(frame, ["cpu"])
        self.assertEqual(list(result), ["cpu", "cpu_change", "missing_fraction"])
        np.testing.assert_allclose(result.cpu_change, [np.nan, 3, np.nan])
        pd.testing.assert_frame_equal(
            features(frame.iloc[:2], ["cpu"]), result.iloc[:2]
        )

    def test_cutoff_includes_equal_scores(self):
        y = np.array([0, 0, 1, 1])
        scores = np.array([0.1, 0.3, 0.4, 0.5])
        cutoff = calibrate(y, scores)
        self.assertEqual(cutoff, 0.4)
        self.assertEqual(evaluate(y, scores, cutoff)["balanced_accuracy"], 1)

    @skipUnless((ROOT / "cases.parquet").exists(), "Download RCAEval first")
    def test_rca_repetitions(self):
        data = rca_data()
        self.assertEqual(set(data.case), set(CASES))
        self.assertEqual(data.groupby("case").split.nunique().max(), 1)
        self.assertEqual(data.groupby("observed_at").split.nunique().max(), 1)
        self.assertEqual(data.groupby("case").label.nunique().min(), 2)
