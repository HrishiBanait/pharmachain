"""Advisory scoring used by the backend. The output never overrides chaincode rules."""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import pandas as pd

from datagen.features import FEATURES

from .rules import REASON_CODES, rule_flags


class RiskScorer:
    def __init__(self, model_dir):
        d = Path(model_dir)
        self.model = joblib.load(d / "best_model.joblib")
        self.card = json.loads((d / "model_card.json").read_text())
        self.threshold = float(self.card["threshold"])
        self.version = self.card["model_version"]

    def score(self, feats: dict) -> dict:
        missing = [f for f in FEATURES if f not in feats]
        if missing:
            raise ValueError(f"missing features: {missing}")
        X = pd.DataFrame([[feats[f] for f in FEATURES]], columns=FEATURES)
        p = float(self.model.predict_proba(X)[0, 1])
        flags = rule_flags(X).iloc[0]
        return {"risk_score": p, "predicted_class": "SUSPICIOUS" if p >= self.threshold else "NORMAL",
                "reason_codes": [c for c in REASON_CODES if bool(flags[c])], "model_version": self.version,
                "threshold": self.threshold, "advisory": True}
