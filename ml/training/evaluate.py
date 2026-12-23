"""Calibrate scores on validation data and report fixed-threshold performance."""

import numpy as np
from sklearn.metrics import (
    balanced_accuracy_score,
    precision_recall_fscore_support,
    roc_auc_score,
    roc_curve,
)


def calibrate(labels, scores) -> float:
    # Maximizing TPR - FPR maximizes balanced accuracy. Prefer fewer alarms on ties.
    fpr, tpr, thresholds = roc_curve(labels, scores, drop_intermediate=False)
    return float(thresholds[1:][np.argmax((tpr - fpr)[1:])])


def evaluate(labels, scores, threshold) -> dict[str, float]:
    alerts = scores >= threshold
    precision, recall, f1, _ = precision_recall_fscore_support(
        labels, alerts, average="binary", zero_division=0
    )
    return {
        "balanced_accuracy": balanced_accuracy_score(labels, alerts),
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "auc": roc_auc_score(labels, scores),
    }
