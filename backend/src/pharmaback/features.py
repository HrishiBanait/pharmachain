"""Live (online) feature computation. It MUST produce the same values as datagen.features.build_features
for the same history; a test replays a whole dataset and compares (train/serve skew check).

Assumption: rows are processed in non-decreasing timestamp order (the service uses its own clock
under a lock). Timestamps are naive UTC datetimes, as in the training data."""
from __future__ import annotations

import math
from bisect import bisect_left, insort
from datetime import date, datetime

from datagen.features import FEATURES, MIN_HISTORY, ROLE_CODE, WINDOW

_WINDOW = WINDOW.to_pytimedelta()


class OnlineFeatureState:
    def __init__(self):
        self._sender: dict[str, list[float]] = {}          # org -> [n, sum, sum of squares] of qty_ratio
        self._sender_times: dict[str, list[datetime]] = {}
        self._sb_times: dict[tuple[str, str], list[datetime]] = {}
        self._pairs: set[tuple[str, str]] = set()

    @staticmethod
    def _ratio(row) -> float:
        if row["available_before"] <= 0 or row["qty"] <= 0:
            raise ValueError("qty and available_before must be positive to compute features")
        return row["qty"] / row["available_before"]

    def features(self, row: dict) -> dict:
        """Features for a NEW transfer, from state built only from earlier transfers. Does not mutate state."""
        ts, org = row["ts"], row["from_org"]
        ratio = self._ratio(row)
        n, s1, s2 = self._sender.get(org, (0, 0.0, 0.0))
        has = n >= MIN_HISTORY
        z = 0.0
        if has:
            mean = s1 / n
            std = math.sqrt(max(s2 / n - mean * mean, 0.0))
            z = (ratio - mean) / (std + 0.02)

        def recent(times):
            return len(times) - bisect_left(times, ts - _WINDOW)

        return {
            "qty": row["qty"], "qty_ratio": ratio, "qty_share_of_batch": row["qty"] / row["initial_qty"],
            "sender_qty_z": z, "has_history": int(has),
            "partial_count_60m": recent(self._sb_times.get((org, row["batch_id"]), [])),
            "sender_tx_60m": recent(self._sender_times.get(org, [])),
            "pair_novel": int((org, row["to_org"]) not in self._pairs),
            "hour": ts.hour, "is_off_hours": int(ts.hour < 8 or ts.hour >= 18 or ts.weekday() >= 5),
            "days_to_expiry": (date.fromisoformat(row["expiry_date"]) - ts.date()).days,
            "from_role_code": ROLE_CODE[row["from_role"]], "to_role_code": ROLE_CODE[row["to_role"]],
        }

    def update(self, row: dict) -> None:
        """Record a COMMITTED transfer. Call after features() for the same row."""
        ts, org = row["ts"], row["from_org"]
        ratio = self._ratio(row)
        st = self._sender.setdefault(org, [0, 0.0, 0.0])
        st[0] += 1; st[1] += ratio; st[2] += ratio * ratio
        for times in (self._sender_times.setdefault(org, []), self._sb_times.setdefault((org, row["batch_id"]), [])):
            insort(times, ts)  # concurrent commits may finish out of order; keep the list sorted
            del times[:bisect_left(times, times[-1] - _WINDOW)]  # keep only what future windows can need
        self._pairs.add((org, row["to_org"]))

    @classmethod
    def from_history(cls, rows) -> "OnlineFeatureState":
        s = cls()
        for r in sorted(rows, key=lambda r: r["ts"]):
            s.update(r)
        return s


assert len(FEATURES) == 13
