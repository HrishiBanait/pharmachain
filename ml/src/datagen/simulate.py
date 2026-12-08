"""Simulate pharmaceutical custody transfers and inject suspicious scenarios.

All data produced here is SYNTHETIC. Labels are defined by the generator
(scenario ids), not by real counterfeit status. See PROVENANCE.md.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, asdict, field
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

BASE_SCENARIOS = ("S1", "S2", "S3", "S4")


@dataclass
class Config:
    seed: int = 42
    n_batches: int = 600
    n_mfr: int = 3
    n_whl: int = 8
    n_dist: int = 12
    n_pharm: int = 60
    start: str = "2026-01-05"
    span_days: int = 300
    inject_prob: float = 0.03          # chance that a planned transfer becomes a scenario event
    scenarios: tuple = BASE_SCENARIOS  # scenarios eligible for injection
    # relative selection weights, chosen so each scenario contributes a similar number of ROWS
    # (burst scenarios create several rows per event)
    scenario_weights: dict = field(default_factory=lambda: {"S1": 1.0, "S2": 0.2, "S3": 1.0, "S4": 0.25, "S5": 1.0})
    usual_partners: int = 3            # usual recipients per sender and next role
    off_partner_prob: float = 0.06     # normal transfers to a non-usual recipient
    normal_off_hours_prob: float = 0.03

    def to_dict(self):
        d = asdict(self)
        d["scenarios"] = list(self.scenarios)
        return d


def _orgs(cfg):
    return {
        "manufacturer": [f"M{i:02d}" for i in range(1, cfg.n_mfr + 1)],
        "wholesaler": [f"W{i:02d}" for i in range(1, cfg.n_whl + 1)],
        "distributor": [f"D{i:02d}" for i in range(1, cfg.n_dist + 1)],
        "pharmacy": [f"P{i:02d}" for i in range(1, cfg.n_pharm + 1)],
    }


def _role_of(org):
    return {"M": "manufacturer", "W": "wholesaler", "D": "distributor", "P": "pharmacy"}[org[0]]


# next role options and (low, high) fraction of current stock per transfer, by sender role
NEXT_ROLES = {"manufacturer": ["wholesaler", "distributor"], "wholesaler": ["distributor"], "distributor": ["pharmacy"]}
FRACTION = {"manufacturer": (0.15, 0.40), "wholesaler": (0.20, 0.50), "distributor": (0.03, 0.15)}
N_TRANSFERS = {"manufacturer": (2, 4), "wholesaler": (1, 3), "distributor": (3, 8)}


def _business_time(rng, t, cfg, force_off_hours=False):
    """Move t to a plausible business time (Mon-Fri 08-18), with rare normal off-hours noise."""
    if not force_off_hours and rng.random() < cfg.normal_off_hours_prob:
        return t.replace(hour=int(rng.integers(19, 24)), minute=int(rng.integers(0, 60)), second=int(rng.integers(0, 60)))
    t = t.replace(hour=int(rng.integers(8, 18)), minute=int(rng.integers(0, 60)), second=int(rng.integers(0, 60)))
    while t.weekday() >= 5:
        t += timedelta(days=1)
    return t


class _Sim:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg.seed)
        self.orgs = _orgs(cfg)
        self.rows = []
        # usual partners: (sender, next_role) -> list of orgs
        self.partners = {}
        for role, nexts in NEXT_ROLES.items():
            for s in self.orgs[role]:
                for nr in nexts:
                    pool = self.orgs[nr]
                    k = min(cfg.usual_partners, len(pool))
                    self.partners[(s, nr)] = list(self.rng.choice(pool, size=k, replace=False))

    def _pick_recipient(self, sender, next_role, force_unusual=False):
        usual = self.partners[(sender, next_role)]
        pool = self.orgs[next_role]
        unusual = [o for o in pool if o not in usual]
        if force_unusual and unusual:
            return str(self.rng.choice(unusual)), True
        if unusual and self.rng.random() < self.cfg.off_partner_prob:
            return str(self.rng.choice(unusual)), False
        return str(self.rng.choice(usual)), False

    def _add(self, batch, ts, sender, recipient, qty, avail, scenario):
        self.rows.append({
            "batch_id": batch["id"], "ts": ts, "from_org": sender, "to_org": recipient,
            "from_role": _role_of(sender), "to_role": _role_of(recipient), "qty": int(qty),
            "available_before": int(avail), "initial_qty": batch["initial_qty"],
            "mfg_date": batch["mfg"], "expiry_date": batch["expiry"],
            "scenario": scenario, "label": 0 if scenario == "N0" else 1,
        })

    def run_batch(self, idx):
        cfg, rng = self.cfg, self.rng
        mfr = str(rng.choice(self.orgs["manufacturer"]))
        start = datetime.fromisoformat(cfg.start) + timedelta(days=int(rng.integers(0, cfg.span_days)))
        initial = int(round(float(rng.lognormal(np.log(50000), 0.5)), -2)) or 1000
        reg_ts = _business_time(rng, start, cfg, force_off_hours=False)
        batch = {"id": f"B{idx:05d}", "initial_qty": initial,
                 "mfg": reg_ts.date().isoformat(),
                 "expiry": (reg_ts + timedelta(days=int(rng.integers(540, 1095)))).date().isoformat()}
        # heap of (ready_time, counter, org, available)
        heap, counter = [(reg_ts, 0, mfr, initial)], 1
        while heap:
            ready, _, org, avail = heapq.heappop(heap)
            role = _role_of(org)
            if role == "pharmacy" or avail <= 0:
                continue
            lo, hi = FRACTION[role]
            n_plan = int(rng.integers(N_TRANSFERS[role][0], N_TRANSFERS[role][1] + 1))
            t = ready
            done = 0
            while done < n_plan and avail > 0:
                next_role = str(rng.choice(NEXT_ROLES[role]))
                base_frac = float(rng.uniform(lo, hi))
                t = _business_time(rng, t + timedelta(hours=float(rng.uniform(2, 72))), cfg)
                scen = "N0"
                if rng.random() < cfg.inject_prob:
                    elig = [s for s in cfg.scenarios if not (s == "S2" and role == "manufacturer")]
                    if elig:
                        w = np.array([cfg.scenario_weights[x] for x in elig], dtype=float)
                        scen = str(rng.choice(elig, p=w / w.sum()))
                if scen in ("N0", "S1", "S3"):
                    frac = base_frac
                    force_unusual = scen == "S3"
                    if scen == "S1":
                        frac = min(0.95, base_frac * float(rng.uniform(4, 8)))
                    if scen == "S3":
                        frac = min(0.95, base_frac * float(rng.uniform(2, 3)))
                    rec, _ = self._pick_recipient(org, next_role, force_unusual)
                    qty = max(1, min(avail, int(avail * frac)))
                    self._add(batch, t, org, rec, qty, avail, scen)
                    avail -= qty
                    self._receive(heap, t, rec, qty, counter)
                    counter += 1
                    done += 1
                else:
                    # bursts: S2 split-and-rapid-forward, S4 off-hours burst, S5 slow-drip
                    avail, counter = self._burst(batch, heap, counter, org, role, next_role, t, avail, base_frac, scen)
                    done += 1
            # leftover stock stays with this holder (batch lifetime ends)
        return

    def _receive(self, heap, t, rec, qty, counter):
        if _role_of(rec) != "pharmacy":
            heapq.heappush(heap, (t + timedelta(hours=float(self.rng.uniform(4, 48))), counter, rec, qty))

    def _burst(self, batch, heap, counter, org, role, next_role, t, avail, base_frac, scen):
        rng = self.rng
        if scen == "S2":
            n, gap = int(rng.integers(4, 9)), (1, 6)            # minutes between transfers
            rec, _ = self._pick_recipient(org, next_role)
        elif scen == "S4":
            n, gap = int(rng.integers(3, 7)), (1, 6)
            rec, _ = self._pick_recipient(org, next_role)
            t = (t + timedelta(days=1)).replace(hour=int(rng.integers(0, 4)), minute=int(rng.integers(0, 60)))
        else:  # S5 slow-drip: many small transfers to a first-time recipient, 10-40 min apart in business hours
            n, gap = int(rng.integers(12, 26)), (10, 40)
            rec, _ = self._pick_recipient(org, next_role, force_unusual=True)
            t = _business_time(rng, t, self.cfg, force_off_hours=True)
        per_frac = base_frac * float(rng.uniform(0.5, 1.2)) if scen != "S5" else float(rng.uniform(0.002, 0.006))
        total = 0
        for _ in range(n):
            if avail <= 0:
                break
            qty = max(1, min(avail, int((avail if scen != "S5" else batch["initial_qty"]) * per_frac)))
            self._add(batch, t, org, rec, qty, avail, scen)
            avail -= qty
            total += qty
            t = t + timedelta(minutes=float(rng.uniform(*gap)), seconds=float(rng.uniform(0, 59)))
        self._receive(heap, t, rec, total, counter)
        return avail, counter + 1


def simulate(cfg: Config) -> pd.DataFrame:
    sim = _Sim(cfg)
    for i in range(1, cfg.n_batches + 1):
        sim.run_batch(i)
    df = pd.DataFrame(sim.rows)
    df = df.sort_values(["ts", "batch_id", "from_org"], kind="stable").reset_index(drop=True)
    df.insert(0, "transfer_id", [f"T{i:06d}" for i in range(1, len(df) + 1)])
    return df
