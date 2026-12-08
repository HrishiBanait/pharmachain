"""Group + time split. Whole batches stay in one partition, and partitions are
ordered by each batch's first transfer time (train earliest, test latest)."""
from __future__ import annotations

import pandas as pd


def assign_splits(df: pd.DataFrame, train_frac=0.6, val_frac=0.2) -> pd.DataFrame:
    out = df.copy()
    start = out.groupby("batch_id")["ts"].min().sort_values(kind="stable")
    n = len(start)
    n_tr, n_va = int(n * train_frac), int(n * val_frac)
    split = {}
    for i, b in enumerate(start.index):
        split[b] = "train" if i < n_tr else ("val" if i < n_tr + n_va else "test")
    out["split"] = out["batch_id"].map(split)
    return out
