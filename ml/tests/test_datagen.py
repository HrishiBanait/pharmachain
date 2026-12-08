import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from datagen.cli import generate
from datagen.features import FEATURES, build_features
from datagen.simulate import Config, simulate
from datagen.splits import assign_splits

ALLOWED = {("manufacturer", "wholesaler"), ("manufacturer", "distributor"),
           ("wholesaler", "distributor"), ("distributor", "pharmacy")}


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    out = tmp_path_factory.mktemp("gen")
    main, stress, meta = generate(Config(), out)
    return main, stress, meta, out


def test_deterministic_for_same_seed_and_different_otherwise():
    a = simulate(Config(n_batches=60))
    b = simulate(Config(n_batches=60))
    c = simulate(Config(n_batches=60, seed=43))
    pd.testing.assert_frame_equal(a, b)
    assert not a.equals(c)


def test_accounting_never_exceeds_available_or_received():
    df = simulate(Config())
    assert (df.qty > 0).all() and (df.qty <= df.available_before).all()
    shipped = df.groupby(["batch_id", "from_org"]).qty.sum()
    received = df.groupby(["batch_id", "to_org"]).qty.sum()
    initial = df.groupby("batch_id").initial_qty.first()
    for (batch, org), s in shipped.items():
        limit = received.get((batch, org), 0) + (initial[batch] if org.startswith("M") else 0)
        assert s <= limit, (batch, org, s, limit)


def test_only_allowed_routes():
    df = simulate(Config())
    assert set(zip(df.from_role, df.to_role)) <= ALLOWED


def test_label_matches_scenario():
    df = simulate(Config())
    assert ((df.scenario == "N0") == (df.label == 0)).all()


def test_features_have_no_label_columns_and_are_finite(generated):
    main, stress, _, _ = generated
    for banned in ("label", "scenario", "split", "batch_id", "transfer_id", "ts"):
        assert banned not in FEATURES
    for df in (main, stress):
        assert np.isfinite(df[FEATURES].to_numpy(dtype=float)).all()


def test_features_are_causal_truncation_test():
    raw = simulate(Config(n_batches=150)).sort_values("ts", kind="stable")
    full = build_features(raw)
    cut = 2500
    head = build_features(raw.iloc[:cut])
    np.testing.assert_allclose(head[FEATURES].to_numpy(dtype=float), full.iloc[:cut][FEATURES].to_numpy(dtype=float))


def test_splits_are_group_and_time_ordered(generated):
    main, _, _, _ = generated
    sets = {s: set(g.batch_id) for s, g in main.groupby("split")}
    assert sets["train"].isdisjoint(sets["val"]) and sets["train"].isdisjoint(sets["test"]) and sets["val"].isdisjoint(sets["test"])
    start = main.groupby("batch_id").ts.min()
    tr = start[list(sets["train"])]; va = start[list(sets["val"])]; te = start[list(sets["test"])]
    assert tr.max() <= va.min() and va.max() <= te.min()


def test_s5_only_in_stress_set(generated):
    main, stress, _, _ = generated
    assert "S5" not in set(main.scenario)
    assert set(stress.scenario) == {"N0", "S5"}
    assert (stress.split == "stress").all()


def test_class_balance_and_scenario_coverage(generated):
    main, _, meta, _ = generated
    frac = main.label.mean()
    assert 0.03 <= frac <= 0.07, frac
    counts = main[main.label == 1].scenario.value_counts()
    assert set(counts.index) == {"S1", "S2", "S3", "S4"} and counts.min() >= 100
    for s in ("train", "val", "test"):
        assert meta["splits"][s]["suspicious"] > 50


def test_output_files_and_hashes(generated):
    _, _, meta, out = generated
    for name in ("dataset.csv", "stress_s5.csv"):
        assert meta["files"][name] == hashlib.sha256((out / name).read_bytes()).hexdigest()
    for name in ("DATA_DICTIONARY.md", "PROVENANCE.md", "dataset_meta.json"):
        assert (out / name).exists()
    assert "SYNTHETIC" in (out / "PROVENANCE.md").read_text()
    assert json.loads((out / "dataset_meta.json").read_text())["config"]["seed"] == 42


def test_features_do_not_depend_on_label_or_scenario():
    raw = simulate(Config(n_batches=80))
    with_labels = build_features(raw)
    without = build_features(raw.drop(columns=["label", "scenario"]))
    np.testing.assert_array_equal(with_labels[FEATURES].to_numpy(dtype=float), without[FEATURES].to_numpy(dtype=float))


def test_sender_z_excludes_current_row_hand_computed():
    rows = []
    ratios = [0.10, 0.20, 0.30, 0.20, 0.10, 0.90]  # sixth transfer is the first with 5 earlier rows
    for i, r in enumerate(ratios):
        rows.append({"transfer_id": f"T{i:06d}", "batch_id": "B1", "ts": pd.Timestamp("2026-03-02 10:00") + pd.Timedelta(hours=i),
                     "from_org": "W01", "to_org": "D01", "from_role": "wholesaler", "to_role": "distributor",
                     "qty": int(1000 * r), "available_before": 1000, "initial_qty": 10000,
                     "mfg_date": "2026-01-01", "expiry_date": "2028-01-01", "scenario": "N0", "label": 0})
    f = build_features(pd.DataFrame(rows))
    prev = np.array(ratios[:5])
    expected = (0.90 - prev.mean()) / (prev.std() + 0.02)
    assert f.loc[5, "has_history"] == 1 and f.loc[4, "has_history"] == 0
    assert f.loc[4, "sender_qty_z"] == 0.0
    assert abs(f.loc[5, "sender_qty_z"] - expected) < 1e-9
