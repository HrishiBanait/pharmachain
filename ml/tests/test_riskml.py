import json
import hashlib

import numpy as np
import pandas as pd
import pytest

from datagen.cli import generate
from datagen.features import FEATURES
from datagen.simulate import Config
from riskml import metrics as M
from riskml.infer import RiskScorer
from riskml.rules import REASON_CODES, rule_flags, rule_predict_threshold, rule_score
from riskml.train import FAMILIES, fit, run_pipeline, score


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    main, stress, _ = generate(Config(n_batches=250), tmp_path_factory.mktemp("d"))
    return main, stress


@pytest.fixture(scope="module")
def pipeline(data, tmp_path_factory):
    out = tmp_path_factory.mktemp("rep")
    res = run_pipeline(data[0], data[1], seed=42, out_dir=out, quick=True, n_seed_repeats=2)
    return res, out


# ---------- metrics ----------
def test_operating_metrics_known_values():
    y = [1, 1, 1, 0, 0, 0, 0, 0]
    s = [0.9, 0.8, 0.2, 0.7, 0.1, 0.1, 0.1, 0.1]
    m = M.operating_metrics(y, s, 0.5)
    assert m["confusion_matrix"] == {"tp": 2, "fp": 1, "fn": 1, "tn": 4}
    assert m["precision"] == pytest.approx(2 / 3) and m["recall"] == pytest.approx(2 / 3)
    assert m["f1"] == pytest.approx(2 / 3) and m["fpr"] == pytest.approx(1 / 5)


def test_ranking_metrics_perfect_and_degenerate():
    assert M.ranking_metrics([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9]) == {"pr_auc": 1.0, "roc_auc": 1.0}
    assert np.isnan(M.ranking_metrics([0, 0], [0.1, 0.2])["pr_auc"])


def test_threshold_max_f1_and_fpr_budget():
    y = np.array([1, 1, 1, 0, 0, 0, 0, 0, 0, 0])
    s = np.array([0.95, 0.9, 0.4, 0.5, 0.3, 0.2, 0.1, 0.1, 0.05, 0.0])
    t = M.threshold_max_f1(y, s)
    f1_best = M.operating_metrics(y, s, t)["f1"]
    assert all(M.operating_metrics(y, s, c)["f1"] <= f1_best + 1e-12 for c in np.unique(s))
    t2 = M.threshold_at_fpr(y, s, 0.0)
    assert M.operating_metrics(y, s, t2)["fpr"] == 0.0
    assert M.operating_metrics(y, s, t2)["recall"] == pytest.approx(2 / 3)


def test_ece_perfect_and_overconfident():
    rng = np.random.default_rng(0)
    p = rng.uniform(0, 1, 20000)
    y = (rng.uniform(0, 1, 20000) < p).astype(int)
    assert M.ece_and_bins(y, p)[0] < 0.02
    assert M.ece_and_bins(np.zeros(100), np.full(100, 0.9))[0] == pytest.approx(0.9)


# ---------- rules ----------
def _row(**kw):
    base = dict(qty_ratio=0.1, sender_qty_z=0.0, has_history=1, partial_count_60m=0, sender_tx_60m=0, is_off_hours=0, pair_novel=0)
    base.update(kw)
    return pd.DataFrame([base])


def test_rules_fire_as_designed_and_benign_is_clean():
    assert not rule_flags(_row()).iloc[0].any()
    assert rule_flags(_row(qty_ratio=0.7)).iloc[0]["QTY_DEVIATION"]
    assert rule_flags(_row(partial_count_60m=3)).iloc[0]["RAPID_REPEAT"]
    assert rule_flags(_row(is_off_hours=1, sender_tx_60m=2)).iloc[0]["OFF_HOURS"]
    assert not rule_flags(_row(is_off_hours=1, sender_tx_60m=0)).iloc[0]["OFF_HOURS"]
    assert rule_flags(_row(pair_novel=1, sender_qty_z=2.5)).iloc[0]["NEW_COUNTERPARTY"]
    assert rule_score(_row(qty_ratio=0.7))[0] == pytest.approx(rule_predict_threshold())


# ---------- pipeline integrity ----------
def test_selection_is_independent_of_test_labels(data, pipeline):
    main, stress = data
    base, _ = pipeline
    shuffled = main.copy()
    idx = shuffled.index[shuffled.split == "test"]
    shuffled.loc[idx, "label"] = np.random.default_rng(1).permutation(shuffled.loc[idx, "label"].to_numpy())
    alt = run_pipeline(shuffled, stress, seed=42, quick=True, n_seed_repeats=2)
    assert alt["selection"] == base["selection"]
    assert alt["val"] == base["val"] and alt["best_family"] == base["best_family"]
    for fam in FAMILIES:  # operating thresholds must not move when only TEST labels change
        assert alt["test"][fam]["threshold"] == base["test"][fam]["threshold"], fam
        assert alt["stress_s5"][fam]["threshold"] == base["stress_s5"][fam]["threshold"], fam
    assert alt["test"]["xgboost"]["pr_auc"] != base["test"]["xgboost"]["pr_auc"]


def test_s5_in_training_or_validation_is_rejected(data):
    main, stress = data
    bad = main.copy()
    bad.loc[bad.index[bad.split == "train"][0], "scenario"] = "S5"
    with pytest.raises(ValueError):
        run_pipeline(bad, stress, quick=True, n_seed_repeats=1)


def test_isolation_forest_does_not_use_labels(data):
    train = data[0][data[0].split == "train"].reset_index(drop=True)
    val = data[0][data[0].split == "val"].reset_index(drop=True)
    shuffled = train.copy()
    shuffled["label"] = np.random.default_rng(2).permutation(shuffled["label"].to_numpy())
    a = score("isolation_forest", fit("isolation_forest", {}, 42, train), val)
    b = score("isolation_forest", fit("isolation_forest", {}, 42, shuffled), val)
    np.testing.assert_array_equal(a, b)


def test_deterministic_given_seed(data, pipeline):
    again = run_pipeline(data[0], data[1], seed=42, quick=True, n_seed_repeats=2)
    for part in ("selection", "val", "test", "stress_s5", "per_scenario_recall", "calibration", "sensitivity", "test_ci_95_batch_bootstrap"):
        assert again[part] == pipeline[0][part], part


def test_all_required_metrics_present(pipeline):
    res, _ = pipeline
    need = {"precision", "recall", "f1", "pr_auc", "roc_auc", "fpr", "confusion_matrix"}
    for part in ("val", "test", "stress_s5"):
        for fam in FAMILIES:
            assert need <= set(res[part][fam]), (part, fam)
    for fam in ("decision_tree", "random_forest", "xgboost"):
        assert {"ece", "brier"} <= set(res["calibration"][fam]["raw"])
    for fam in FAMILIES:
        assert res["timing_and_size"][fam]["single_row_ms_median"] > 0


def test_scenario_recall_reported_for_each_scenario(pipeline):
    res, _ = pipeline
    assert set(res["per_scenario_recall"]["test"]["xgboost"]) == {"S1", "S2", "S3", "S4"}
    assert set(res["per_scenario_recall"]["stress_s5"]["xgboost"]) == {"S5"}


# ---------- artifacts and inference ----------
def test_model_card_and_scorer(data, pipeline):
    res, out = pipeline
    card = json.loads((out / "models" / "model_card.json").read_text())
    for k in ("model_version", "features", "threshold", "training_data", "model_sha256", "libraries", "intended_use", "limitations"):
        assert k in card
    assert "SYNTHETIC" in card["training_data"] and card["features"] == FEATURES
    assert card["model_sha256"] == hashlib.sha256((out / "models" / "best_model.joblib").read_bytes()).hexdigest()
    assert (out / "results.md").exists() and (out / "pr_curves.png").exists() and (out / "metrics.json").exists()

    scorer = RiskScorer(out / "models")
    test = data[0][data[0].split == "test"]
    sus = test[test.label == 1].iloc[0][FEATURES].to_dict()
    r = scorer.score(sus)
    assert 0.0 <= r["risk_score"] <= 1.0 and r["advisory"] is True
    assert r["model_version"] == card["model_version"] and r["predicted_class"] in ("NORMAL", "SUSPICIOUS")
    assert set(r["reason_codes"]) <= set(REASON_CODES)
    with pytest.raises(ValueError):
        scorer.score({"qty": 1})


def test_random_forest_predictions_are_bitwise_repeatable(data):
    train = data[0][data[0].split == "train"].reset_index(drop=True)
    test = data[0][data[0].split == "test"].reset_index(drop=True)
    m = fit("random_forest", {"n_estimators": 100, "max_depth": 8, "min_samples_leaf": 3}, 42, train)
    assert len({score("random_forest", m, test).tobytes() for _ in range(15)}) == 1
