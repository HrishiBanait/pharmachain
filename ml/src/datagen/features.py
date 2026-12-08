"""Feature engineering. Every feature uses only information available at the
time of the transfer (rows strictly earlier in the chronological order, plus
the transfer's own request fields). No label, scenario or future row is used.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

WINDOW = pd.Timedelta(minutes=60)
MIN_HISTORY = 5
ROLE_CODE = {"manufacturer": 0, "wholesaler": 1, "distributor": 2, "pharmacy": 3}

FEATURES = [
    "qty", "qty_ratio", "qty_share_of_batch", "sender_qty_z", "has_history",
    "partial_count_60m", "sender_tx_60m", "pair_novel", "hour", "is_off_hours",
    "days_to_expiry", "from_role_code", "to_role_code",
]
ID_AND_META_COLUMNS = ["transfer_id", "batch_id", "ts", "from_org", "to_org", "scenario", "label", "split"]


def _prev_count_in_window(ts: np.ndarray) -> np.ndarray:
    """For sorted timestamps, count earlier rows within WINDOW before each row."""
    left = np.searchsorted(ts, ts - WINDOW.to_timedelta64(), side="left")
    return np.arange(len(ts)) - left


def build_features(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.sort_values(["ts", "transfer_id"], kind="stable").reset_index(drop=True).copy()
    df["ts"] = pd.to_datetime(df["ts"])
    df["qty_ratio"] = df["qty"] / df["available_before"]
    df["qty_share_of_batch"] = df["qty"] / df["initial_qty"]

    # sender history of qty_ratio, strictly before the current row
    g = df.groupby("from_org")["qty_ratio"]
    prev_n = g.cumcount()
    cs = g.cumsum() - df["qty_ratio"]
    cs2 = df["qty_ratio"].pow(2).groupby(df["from_org"]).cumsum() - df["qty_ratio"] ** 2
    mean = cs / prev_n.replace(0, np.nan)
    var = (cs2 / prev_n.replace(0, np.nan) - mean**2).clip(lower=0)
    std = np.sqrt(var)
    ok = prev_n >= MIN_HISTORY
    df["has_history"] = ok.astype(int)
    df["sender_qty_z"] = np.where(ok, (df["qty_ratio"] - mean) / (std + 0.02), 0.0)

    # causal window counts
    df["sender_tx_60m"] = 0
    df["partial_count_60m"] = 0
    for _, idx in df.groupby("from_org").groups.items():
        idx = np.asarray(idx)
        df.loc[idx, "sender_tx_60m"] = _prev_count_in_window(df.loc[idx, "ts"].to_numpy())
    for _, idx in df.groupby(["from_org", "batch_id"]).groups.items():
        idx = np.asarray(idx)
        df.loc[idx, "partial_count_60m"] = _prev_count_in_window(df.loc[idx, "ts"].to_numpy())

    df["pair_novel"] = (df.groupby(["from_org", "to_org"]).cumcount() == 0).astype(int)
    df["hour"] = df["ts"].dt.hour
    df["is_off_hours"] = ((df["hour"] < 8) | (df["hour"] >= 18) | (df["ts"].dt.weekday >= 5)).astype(int)
    df["days_to_expiry"] = (pd.to_datetime(df["expiry_date"]) - df["ts"].dt.normalize()).dt.days
    df["from_role_code"] = df["from_role"].map(ROLE_CODE)
    df["to_role_code"] = df["to_role"].map(ROLE_CODE)
    return df
