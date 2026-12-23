from unittest import TestCase

import pandas as pd

from ml.evaluate import classification, delay_summary
from ml.lab.persistent import FAULTS
from ml.predict import transform
from ml.training.data import LOCAL


class EvaluationTests(TestCase):
    def test_confusion_and_rates(self):
        metrics = classification([0, 0, 0, 1, 1, 1], [0, 0.4, 0.5, 0.1, 0.5, 0.9], 0.5)
        self.assertEqual(metrics["true_positive"], 2)
        self.assertEqual(metrics["false_positive"], 1)
        self.assertEqual(metrics["false_negative"], 1)
        self.assertEqual(metrics["true_negative"], 2)
        self.assertAlmostEqual(metrics["false_alarm_rate"], 1 / 3)
        self.assertAlmostEqual(metrics["f1"], 2 / 3)
        self.assertEqual(classification([0, 1], [0.2, 0.9], 0.5)["pr_auc"], 1)

    def test_delay_boundary_miss_and_late_alert(self):
        frames = []
        for fault, alerts in zip(
            FAULTS, [[True, False], [False, True], [False, False]], strict=True
        ):
            frames.append(
                pd.DataFrame(
                    {
                        "case": fault,
                        "scenario": ["normal", fault, fault],
                        "alert": [False, *alerts],
                        "delay_s": [None, 90, 92],
                        "threshold": 0.5,
                    }
                )
            )
        data = pd.concat(frames, ignore_index=True)
        delays = delay_summary(data, 0.5)
        self.assertTrue(delays[FAULTS[0]]["meets_deadline"])
        self.assertFalse(delays[FAULTS[1]]["meets_deadline"])
        self.assertIsNone(delays[FAULTS[2]]["first_alert_s"])
        carried = data.copy()
        carried.loc[carried.scenario.eq("normal"), "alert"] = True
        self.assertIsNone(delay_summary(carried, 0.5)[FAULTS[0]]["first_alert_s"])
        with self.assertRaises(ValueError):
            delay_summary(data, 0.6)
        with self.assertRaises(ValueError):
            delay_summary(data.assign(delay_s=data.delay_s / 2), 0.5)

    def test_all_missing_history(self):
        data = pd.DataFrame({k: [None] * 5 for k in LOCAL})
        data["case"] = 1
        data["observed_at"] = pd.date_range("2026-01-01", periods=5, freq="500ms")
        config = {
            "columns": ["cpu", "missing_fraction"],
            "rolling_windows": 5,
            "healthy_medians": {"cpu": 0.25},
        }
        result = transform(data, config)
        self.assertTrue(result.cpu.eq(0.25).all())
        self.assertTrue(result.missing_fraction.eq(1).all())
