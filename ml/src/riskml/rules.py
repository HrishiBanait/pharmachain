"""Hand-written rule baseline. Thresholds are FIXED a priori and are not tuned on any split.
Caveat: the author knows the synthetic scenarios, so this baseline is probably optimistic.
The same flags provide human-readable reason codes at inference time (heuristic explanations,
NOT attributions of the ML model)."""
from __future__ import annotations

import pandas as pd

RULES = {
    "QTY_DEVIATION": lambda d: (d["qty_ratio"] > 0.60) | ((d["has_history"] == 1) & (d["sender_qty_z"] > 3.0)),
    "RAPID_REPEAT": lambda d: (d["partial_count_60m"] >= 3) | (d["sender_tx_60m"] >= 4),
    "OFF_HOURS": lambda d: (d["is_off_hours"] == 1) & (d["sender_tx_60m"] >= 2),
    "NEW_COUNTERPARTY": lambda d: (d["pair_novel"] == 1) & (d["has_history"] == 1) & (d["sender_qty_z"] > 2.0),
}
REASON_CODES = list(RULES)


def rule_flags(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({name: fn(df).astype(bool) for name, fn in RULES.items()}, index=df.index)


def rule_score(df: pd.DataFrame):
    """Fraction of rules fired (0..1). Not a probability."""
    return rule_flags(df).mean(axis=1).to_numpy()


def rule_predict_threshold() -> float:
    """'Any rule fired' policy."""
    return 1.0 / len(RULES)
