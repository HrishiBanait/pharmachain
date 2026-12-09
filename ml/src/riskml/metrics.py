"""Evaluation metrics and operating-threshold selection. Convention: predict 1 when score >= threshold."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import (average_precision_score, brier_score_loss, precision_recall_curve,
                             roc_auc_score, roc_curve)


def ranking_metrics(y, score) -> dict:
    y = np.asarray(y)
    if y.min() == y.max():
        return {"pr_auc": float("nan"), "roc_auc": float("nan")}
    return {"pr_auc": float(average_precision_score(y, score)), "roc_auc": float(roc_auc_score(y, score))}


def operating_metrics(y, score, thr: float) -> dict:
    y = np.asarray(y).astype(int)
    pred = (np.asarray(score) >= thr).astype(int)
    tp = int(((pred == 1) & (y == 1)).sum()); fp = int(((pred == 1) & (y == 0)).sum())
    fn = int(((pred == 0) & (y == 1)).sum()); tn = int(((pred == 0) & (y == 0)).sum())
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {"threshold": float(thr), "precision": prec, "recall": rec, "f1": f1,
            "fpr": fp / (fp + tn) if fp + tn else 0.0,
            "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp}}


def threshold_max_f1(y, score) -> float:
    """Threshold maximising F1 (choose on VALIDATION data only)."""
    prec, rec, thr = precision_recall_curve(np.asarray(y), np.asarray(score))
    f1 = 2 * prec[:-1] * rec[:-1] / np.clip(prec[:-1] + rec[:-1], 1e-12, None)
    return float(thr[int(np.argmax(f1))])


def threshold_at_fpr(y, score, max_fpr: float = 0.02) -> float:
    """Lowest threshold whose false-positive rate is <= max_fpr (highest recall under an alert budget)."""
    fpr, _, thr = roc_curve(np.asarray(y), np.asarray(score))
    ok = np.where(fpr <= max_fpr)[0]
    t = thr[ok[-1]]
    return float(np.nextafter(np.max(score), np.inf)) if np.isinf(t) else float(t)


def ece_and_bins(y, p, n_bins: int = 10):
    """Expected calibration error for probabilities p, equal-width bins."""
    y = np.asarray(y, dtype=float); p = np.asarray(p, dtype=float)
    edges = np.linspace(0, 1, n_bins + 1)
    idx = np.clip(np.digitize(p, edges[1:-1]), 0, n_bins - 1)
    ece, bins = 0.0, []
    for b in range(n_bins):
        m = idx == b
        if m.any():
            conf, acc, n = float(p[m].mean()), float(y[m].mean()), int(m.sum())
            ece += abs(acc - conf) * n / len(y)
            bins.append({"bin": b, "n": n, "mean_score": conf, "fraction_positive": acc})
    return float(ece), bins


def calibration_metrics(y, p) -> dict:
    ece, bins = ece_and_bins(y, p)
    return {"ece": ece, "brier": float(brier_score_loss(np.asarray(y), np.asarray(p))), "bins": bins}
