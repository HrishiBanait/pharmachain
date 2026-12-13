"""Train/serve skew check: replaying a whole dataset through the online state must reproduce the batch features."""
import numpy as np
import pandas as pd

from datagen.features import FEATURES, build_features
from datagen.simulate import Config, simulate
from pharmaback.features import OnlineFeatureState


def test_online_features_match_batch_features_row_by_row():
    raw = simulate(Config(n_batches=120))
    batch = build_features(raw)
    state = OnlineFeatureState()
    got = []
    for r in batch.itertuples(index=False):
        row = {"ts": r.ts.to_pydatetime(), "from_org": r.from_org, "to_org": r.to_org, "batch_id": r.batch_id, "qty": int(r.qty),
               "available_before": int(r.available_before), "initial_qty": int(r.initial_qty), "expiry_date": r.expiry_date,
               "from_role": r.from_role, "to_role": r.to_role}
        got.append(state.features(row))
        state.update(row)
    online = pd.DataFrame(got)[FEATURES].to_numpy(dtype=float)
    np.testing.assert_allclose(online, batch[FEATURES].to_numpy(dtype=float), rtol=1e-9, atol=1e-9)


def test_features_does_not_mutate_state_and_history_restores_it():
    raw = simulate(Config(n_batches=40))
    b = build_features(raw)
    rows = [{"ts": r.ts.to_pydatetime(), "from_org": r.from_org, "to_org": r.to_org, "batch_id": r.batch_id, "qty": int(r.qty),
             "available_before": int(r.available_before), "initial_qty": int(r.initial_qty), "expiry_date": r.expiry_date,
             "from_role": r.from_role, "to_role": r.to_role} for r in b.itertuples(index=False)]
    s1 = OnlineFeatureState()
    for r in rows[:-1]:
        s1.update(r)
    a = s1.features(rows[-1])
    assert a == s1.features(rows[-1])                       # no mutation
    s2 = OnlineFeatureState.from_history(rows[:-1])         # rebuilt after a restart
    assert s2.features(rows[-1]) == a
