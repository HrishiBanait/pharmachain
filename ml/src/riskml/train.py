"""Train, select (validation only), evaluate (test + S5 stress) and report.

Selection uses TRAIN and VALIDATION only. TEST is evaluated once at the fixed operating threshold.
S5 never touches training or validation. ALL DATA IS SYNTHETIC: results are not evidence of
real-world counterfeit detection."""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
import xgboost
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.isotonic import IsotonicRegression
from sklearn.tree import DecisionTreeClassifier
from xgboost import XGBClassifier

from datagen.features import FEATURES

from . import metrics as M
from .rules import rule_flags, rule_predict_threshold, rule_score

MODEL_VERSION = "pc-risk-0.1.0"
PROB_MODELS = ("decision_tree", "random_forest", "xgboost")
FAMILIES = ("rules", "decision_tree", "random_forest", "xgboost", "isolation_forest")
CONT = ["qty", "qty_ratio", "qty_share_of_batch", "sender_qty_z", "days_to_expiry"]


def _grids(quick: bool):
    if quick:
        return {"decision_tree": [{"max_depth": d, "min_samples_leaf": 10} for d in (4, 8)],
                "random_forest": [{"n_estimators": 60, "max_depth": 10, "min_samples_leaf": 3}],
                "xgboost": [{"n_estimators": 80, "max_depth": 3, "learning_rate": 0.1}]}
    return {"decision_tree": [{"max_depth": d, "min_samples_leaf": l} for d, l in itertools.product((3, 5, 8, 12), (5, 20))],
            "random_forest": [{"n_estimators": 300, "max_depth": d, "min_samples_leaf": l} for d, l in itertools.product((8, None), (1, 5))],
            "xgboost": [{"n_estimators": 300, "max_depth": d, "learning_rate": lr} for d, lr in itertools.product((3, 5), (0.05, 0.1))]}


def make_model(family: str, params: dict, seed: int, pos_weight: float = 1.0):
    if family == "decision_tree":
        return DecisionTreeClassifier(class_weight="balanced", random_state=seed, **params)
    if family == "random_forest":
        return RandomForestClassifier(class_weight="balanced_subsample", n_jobs=-1, random_state=seed, **params)
    if family == "xgboost":
        return XGBClassifier(tree_method="hist", scale_pos_weight=pos_weight, eval_metric="aucpr",
                             random_state=seed, n_jobs=2, **params)
    if family == "isolation_forest":
        return IsolationForest(n_estimators=300, random_state=seed, n_jobs=-1)
    raise ValueError(family)


def fit(family, params, seed, train):
    X, y = train[FEATURES], train["label"].to_numpy()
    pw = float((y == 0).sum() / max(1, (y == 1).sum()))
    m = make_model(family, params, seed, pw)
    if family == "isolation_forest":
        m.fit(X)  # unsupervised: labels are NOT used
    else:
        m.fit(X, y)
    if family in ("random_forest", "isolation_forest"):
        m.set_params(n_jobs=1)  # threaded prediction sums in a varying order -> last-bit noise
    return m


def score(family, model, df: pd.DataFrame):
    if family == "rules":
        return rule_score(df)
    X = df[FEATURES]
    if family == "isolation_forest":
        return -model.decision_function(X)
    return model.predict_proba(X)[:, 1]


def _rank_op(y, s, thr):
    return {**M.ranking_metrics(y, s), **M.operating_metrics(y, s, thr)}


def _per_scenario_recall(df, s, thr):
    out = {}
    for sc, g in df[df.label == 1].groupby("scenario"):
        out[sc] = {"n": int(len(g)), "recall": float((s[g.index.to_numpy()] >= thr).mean())}
    return out


def _bootstrap_ci(df, s, thr, n_boot, seed):
    """95% CI from resampling whole BATCHES (groups) with replacement; thresholds stay fixed."""
    rng = np.random.default_rng(seed)
    groups = [g.to_numpy() for _, g in df.groupby("batch_id").groups.items()]
    y = df.label.to_numpy()
    out = {"pr_auc": [], "f1": [], "recall": [], "precision": []}
    for _ in range(n_boot):
        idx = np.concatenate([groups[i] for i in rng.integers(0, len(groups), len(groups))])
        yy, ss = y[idx], s[idx]
        if yy.min() == yy.max():
            continue
        r = _rank_op(yy, ss, thr)
        for k in out:
            out[k].append(r[k])
    return {k: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] for k, v in out.items()} | {"n_boot": n_boot}


def run_pipeline(main: pd.DataFrame, stress: pd.DataFrame, seed: int = 42, out_dir: Path | None = None,
                 quick: bool = False, n_seed_repeats: int = 5) -> dict:
    main = main.reset_index(drop=True); stress = stress.reset_index(drop=True)
    train = main[main.split == "train"].reset_index(drop=True)
    val = main[main.split == "val"].reset_index(drop=True)
    test = main[main.split == "test"].reset_index(drop=True)
    for name, part in (("train", train), ("val", val)):
        if (part.scenario == "S5").any():
            raise ValueError(f"S5 must never appear in {name}")
    yv = val.label.to_numpy()

    # ---- selection: TRAIN + VALIDATION only --------------------------------------------------
    selection, fitted = {}, {}
    selection["rules"] = {"params": {}, "val_pr_auc": M.ranking_metrics(yv, rule_score(val))["pr_auc"],
                          "threshold_any_rule": rule_predict_threshold(),
                          "threshold_max_f1": M.threshold_max_f1(yv, rule_score(val))}
    fitted["rules"] = None
    for fam, grid in _grids(quick).items():
        best = None
        for params in grid:
            m = fit(fam, params, seed, train)
            pr = M.ranking_metrics(yv, score(fam, m, val))["pr_auc"]
            if best is None or pr > best[0]:
                best = (pr, params, m)
        sv = score(fam, best[2], val)
        selection[fam] = {"params": best[1], "val_pr_auc": best[0],
                          "threshold_max_f1": M.threshold_max_f1(yv, sv),
                          "threshold_fpr_le_2pct": M.threshold_at_fpr(yv, sv, 0.02)}
        fitted[fam] = best[2]
    m = fit("isolation_forest", {}, seed, train)
    sv = score("isolation_forest", m, val)
    selection["isolation_forest"] = {"params": {}, "val_pr_auc": M.ranking_metrics(yv, sv)["pr_auc"],
                                     "threshold_max_f1": M.threshold_max_f1(yv, sv),
                                     "threshold_fpr_le_2pct": M.threshold_at_fpr(yv, sv, 0.02)}
    fitted["isolation_forest"] = m
    thr = {f: (selection[f]["threshold_any_rule"] if f == "rules" else selection[f]["threshold_max_f1"]) for f in FAMILIES}
    best_family = max(PROB_MODELS, key=lambda f: selection[f]["val_pr_auc"])

    # ---- evaluation ---------------------------------------------------------------------------
    results = {"selection": selection, "best_family": best_family, "val": {}, "test": {}, "stress_s5": {},
               "per_scenario_recall": {"test": {}, "stress_s5": {}}, "calibration": {}, "sensitivity": {},
               "seed_stability": {}, "timing_and_size": {}}
    scores = {}
    for fam in FAMILIES:
        for nm, df in (("val", val), ("test", test), ("stress_s5", stress)):
            s = score(fam, fitted[fam], df)
            scores[(fam, nm)] = s
            results[nm][fam] = _rank_op(df.label.to_numpy(), s, thr[fam])
        results["per_scenario_recall"]["test"][fam] = _per_scenario_recall(test, scores[(fam, "test")], thr[fam])
        results["per_scenario_recall"]["stress_s5"][fam] = _per_scenario_recall(stress, scores[(fam, "stress_s5")], thr[fam])

    results["test_ci_95_batch_bootstrap"] = {fam: _bootstrap_ci(test, scores[(fam, "test")], thr[fam], 50 if quick else 300, seed + 3)
                                             for fam in FAMILIES}

    # calibration (probability models only); isotonic calibrator fitted on VALIDATION
    yt = test.label.to_numpy()
    for fam in PROB_MODELS:
        raw = scores[(fam, "test")]
        iso = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(scores[(fam, "val")], yv)
        results["calibration"][fam] = {"raw": M.calibration_metrics(yt, raw),
                                       "isotonic_fit_on_val": M.calibration_metrics(yt, iso.predict(raw))}

    # sensitivity: fixed thresholds, perturbed TEST features
    rng = np.random.default_rng(seed + 7)
    imputer = SimpleImputer(strategy="median").fit(train[FEATURES])
    def perturb(kind):
        d = test.copy()
        if kind.startswith("noise_"):
            sig = float(kind.split("_")[1]) / 100
            for c in CONT:
                d[c] = d[c] * (1 + rng.normal(0, sig, len(d)))
        elif kind == "missing_10pct":
            X = d[FEATURES].astype(float).to_numpy().copy()
            X[rng.random(X.shape) < 0.10] = np.nan
            d[FEATURES] = imputer.transform(pd.DataFrame(X, columns=FEATURES))
        elif kind == "drift_qty_x1.3":
            for c in ("qty", "qty_ratio", "qty_share_of_batch"):
                d[c] = d[c] * 1.3
        return d
    for kind in ("noise_10", "noise_25", "missing_10pct", "drift_qty_x1.3"):
        d = perturb(kind)
        results["sensitivity"][kind] = {}
        for fam in FAMILIES:
            s = score(fam, fitted[fam], d)
            r = _rank_op(yt, s, thr[fam])
            results["sensitivity"][kind][fam] = {"pr_auc": r["pr_auc"], "f1": r["f1"], "recall": r["recall"], "fpr": r["fpr"]}

    # seed stability: refit with chosen hyper-parameters, validation-selected threshold per seed
    for fam in ("decision_tree", "random_forest", "xgboost", "isolation_forest"):
        runs = []
        for k in range(n_seed_repeats):
            mk = fit(fam, selection[fam]["params"], seed + 1 + k, train)
            t = M.threshold_max_f1(yv, score(fam, mk, val))
            r = _rank_op(yt, score(fam, mk, test), t)
            runs.append((r["pr_auc"], r["f1"]))
        a = np.array(runs)
        results["seed_stability"][fam] = {"n": n_seed_repeats, "pr_auc_mean": float(a[:, 0].mean()), "pr_auc_std": float(a[:, 0].std()),
                                          "f1_mean": float(a[:, 1].mean()), "f1_std": float(a[:, 1].std())}

    # inference time and size
    Xs = test[FEATURES]
    for fam in FAMILIES:
        row = test.iloc[[0]]
        for _ in range(5):
            score(fam, fitted[fam], row)
        lat = []
        for i in range(min(200, len(test))):
            t0 = time.perf_counter(); score(fam, fitted[fam], test.iloc[[i]]); lat.append((time.perf_counter() - t0) * 1000)
        c0, w0 = time.process_time(), time.perf_counter()
        score(fam, fitted[fam], test)
        cpu, wall = time.process_time() - c0, time.perf_counter() - w0
        results["timing_and_size"][fam] = {"single_row_ms_median": float(np.median(lat)), "single_row_ms_p95": float(np.percentile(lat, 95)),
                                           "batch_rows": int(len(test)), "batch_wall_s": wall, "batch_cpu_s": cpu}

    # ---- persist ------------------------------------------------------------------------------
    if out_dir is not None:
        out_dir = Path(out_dir); (out_dir / "models").mkdir(parents=True, exist_ok=True)
        for fam in FAMILIES[1:]:
            p = out_dir / "models" / f"{fam}.joblib"
            joblib.dump(fitted[fam], p)
            results["timing_and_size"][fam]["model_bytes"] = p.stat().st_size
        results["timing_and_size"]["rules"]["model_bytes"] = 0
        bp = out_dir / "models" / "best_model.joblib"
        joblib.dump(fitted[best_family], bp)
        card = {"model_version": MODEL_VERSION, "family": best_family, "trained_utc": datetime.now(timezone.utc).isoformat(),
                "seed": seed, "features": FEATURES, "threshold": thr[best_family], "threshold_rule": "max F1 on validation",
                "hyperparameters": selection[best_family]["params"],
                "training_data": "SYNTHETIC (datagen); labels are generator scenarios, not real counterfeit status",
                "train_rows": int(len(train)), "val_rows": int(len(val)), "test_rows": int(len(test)),
                "metrics_test": {k: v for k, v in results["test"][best_family].items() if k != "confusion_matrix"},
                "model_sha256": hashlib.sha256(bp.read_bytes()).hexdigest(),
                "libraries": {"python": platform.python_version(), "scikit-learn": sklearn.__version__, "xgboost": xgboost.__version__,
                              "numpy": np.__version__, "pandas": pd.__version__},
                "intended_use": "Advisory suspicious-transaction screening for human review. Never an authority: chaincode rules decide validity.",
                "limitations": ["Trained and evaluated on synthetic data only", "Not validated against real counterfeit medicines",
                                "Scores are not guaranteed to be calibrated probabilities"]}
        (out_dir / "models" / "model_card.json").write_text(json.dumps(card, indent=2))
        (out_dir / "metrics.json").write_text(json.dumps(results, indent=2, default=float))
        _plots(out_dir, scores, test, stress)
        (out_dir / "results.md").write_text(_report_md(results))
    return results


def _plots(out_dir, scores, test, stress):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.metrics import precision_recall_curve
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for k, (nm, df) in enumerate((("test", test), ("stress_s5", stress))):
        for fam in FAMILIES:
            p, r, _ = precision_recall_curve(df.label, scores[(fam, nm)])
            ax[k].plot(r, p, label=fam)
        ax[k].set_title(f"Precision-recall ({nm}, synthetic)"); ax[k].set_xlabel("recall"); ax[k].set_ylabel("precision"); ax[k].legend(fontsize=7)
    fig.tight_layout(); fig.savefig(out_dir / "pr_curves.png", dpi=120); plt.close(fig)


def _fmt(x):
    return "n/a" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.3f}"


def _report_md(r) -> str:
    L = ["# Risk-screening results (SYNTHETIC data; not evidence of real counterfeit detection)\n",
         f"Best probabilistic family by validation PR-AUC: **{r['best_family']}**. Thresholds: max-F1 on validation (rules: any rule fires).\n"]
    for nm, title in (("test", "Test set (untouched until final evaluation)"), ("stress_s5", "S5 stress set (unseen slow-drip scenario)")):
        L += [f"\n## {title}\n", "| Model | Precision | Recall | F1 | PR-AUC | ROC-AUC | FPR | TP | FP | FN | TN |", "|---|---|---|---|---|---|---|---|---|---|---|"]
        for f in FAMILIES:
            x = r[nm][f]; c = x["confusion_matrix"]
            L.append(f"| {f} | {_fmt(x['precision'])} | {_fmt(x['recall'])} | {_fmt(x['f1'])} | {_fmt(x['pr_auc'])} | {_fmt(x['roc_auc'])} | {_fmt(x['fpr'])} | {c['tp']} | {c['fp']} | {c['fn']} | {c['tn']} |")
    L += ["\n## Test-set 95% confidence intervals (batch-level bootstrap, fixed thresholds)\n", "| Model | PR-AUC | F1 | Recall | Precision |", "|---|---|---|---|---|"]
    for f in FAMILIES:
        c = r["test_ci_95_batch_bootstrap"][f]
        L.append(f"| {f} | " + " | ".join(f"[{c[k][0]:.3f}, {c[k][1]:.3f}]" for k in ("pr_auc", "f1", "recall", "precision")) + " |")
    L += ["\n## Recall per scenario (fixed thresholds)\n", "| Model | Set | Scenario: recall (n) |", "|---|---|---|"]
    for st in ("test", "stress_s5"):
        for f in FAMILIES:
            L.append(f"| {f} | {st} | " + ", ".join(f"{s}: {_fmt(v['recall'])} ({v['n']})" for s, v in sorted(r['per_scenario_recall'][st][f].items())) + " |")
    L += ["\n## Calibration on test (probability models)\n", "| Model | ECE raw | ECE isotonic (fit on val) | Brier raw |", "|---|---|---|---|"]
    for f, v in r["calibration"].items():
        L.append(f"| {f} | {_fmt(v['raw']['ece'])} | {_fmt(v['isotonic_fit_on_val']['ece'])} | {_fmt(v['raw']['brier'])} |")
    L += ["\n## Sensitivity (test set, fixed thresholds): PR-AUC / F1\n", "| Perturbation | " + " | ".join(FAMILIES) + " |", "|---|" + "---|" * len(FAMILIES)]
    for k, v in r["sensitivity"].items():
        L.append(f"| {k} | " + " | ".join(f"{_fmt(v[f]['pr_auc'])} / {_fmt(v[f]['f1'])}" for f in FAMILIES) + " |")
    L += ["\n## Seed stability (test; mean +/- std over seeds)\n", "Decision tree and XGBoost (no subsampling) are essentially deterministic, so zero spread there is not evidence of robustness.\n", "| Model | PR-AUC | F1 |", "|---|---|---|"]
    for f, v in r["seed_stability"].items():
        L.append(f"| {f} | {v['pr_auc_mean']:.3f} +/- {v['pr_auc_std']:.3f} | {v['f1_mean']:.3f} +/- {v['f1_std']:.3f} |")
    L += ["\n## Inference time and model size\n", "| Model | Single-row median ms | p95 ms | Batch CPU s | Size bytes |", "|---|---|---|---|---|"]
    for f in FAMILIES:
        t = r["timing_and_size"][f]
        L.append(f"| {f} | {t['single_row_ms_median']:.3f} | {t['single_row_ms_p95']:.3f} | {t['batch_cpu_s']:.3f} | {t.get('model_bytes', 'n/a')} |")
    L.append("\nCaveats: labels are generator-defined; the rule baseline's thresholds were fixed a priori (not tuned) by someone who knows the scenarios; early rows of a burst cannot be flagged from earlier history alone; timings come from one machine.")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="ml/data/generated"); ap.add_argument("--out", default="ml/reports"); ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    d = Path(a.data)
    r = run_pipeline(pd.read_csv(d / "dataset.csv"), pd.read_csv(d / "stress_s5.csv"), seed=a.seed, out_dir=Path(a.out), quick=a.quick)
    print((Path(a.out) / "results.md").read_text())


if __name__ == "__main__":
    main()
