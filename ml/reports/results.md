# Risk-screening results (SYNTHETIC data; not evidence of real counterfeit detection)

Best probabilistic family by validation PR-AUC: **random_forest**. Thresholds: max-F1 on validation (rules: any rule fires).


## Test set (untouched until final evaluation)

| Model | Precision | Recall | F1 | PR-AUC | ROC-AUC | FPR | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|---|---|---|
| rules | 0.615 | 0.590 | 0.602 | 0.445 | 0.786 | 0.020 | 115 | 72 | 80 | 3487 |
| decision_tree | 0.956 | 0.897 | 0.926 | 0.886 | 0.949 | 0.002 | 175 | 8 | 20 | 3551 |
| random_forest | 0.961 | 0.877 | 0.917 | 0.936 | 0.973 | 0.002 | 171 | 7 | 24 | 3552 |
| xgboost | 0.946 | 0.897 | 0.921 | 0.923 | 0.971 | 0.003 | 175 | 10 | 20 | 3549 |
| isolation_forest | 0.500 | 0.508 | 0.504 | 0.510 | 0.909 | 0.028 | 99 | 99 | 96 | 3460 |

## S5 stress set (unseen slow-drip scenario)

| Model | Precision | Recall | F1 | PR-AUC | ROC-AUC | FPR | TP | FP | FN | TN |
|---|---|---|---|---|---|---|---|---|---|---|
| rules | 0.720 | 0.466 | 0.566 | 0.431 | 0.720 | 0.028 | 1314 | 512 | 1507 | 17562 |
| decision_tree | 0.806 | 0.715 | 0.758 | 0.787 | 0.900 | 0.027 | 2018 | 487 | 803 | 17587 |
| random_forest | 0.973 | 0.677 | 0.798 | 0.916 | 0.974 | 0.003 | 1910 | 54 | 911 | 18020 |
| xgboost | 0.938 | 0.468 | 0.624 | 0.771 | 0.886 | 0.005 | 1320 | 88 | 1501 | 17986 |
| isolation_forest | 0.676 | 0.411 | 0.511 | 0.579 | 0.891 | 0.031 | 1159 | 555 | 1662 | 17519 |

## Test-set 95% confidence intervals (batch-level bootstrap, fixed thresholds)

| Model | PR-AUC | F1 | Recall | Precision |
|---|---|---|---|---|
| rules | [0.381, 0.511] | [0.540, 0.658] | [0.528, 0.656] | [0.523, 0.692] |
| decision_tree | [0.828, 0.937] | [0.887, 0.955] | [0.843, 0.946] | [0.927, 0.982] |
| random_forest | [0.892, 0.967] | [0.871, 0.951] | [0.812, 0.933] | [0.935, 0.984] |
| xgboost | [0.870, 0.962] | [0.883, 0.951] | [0.844, 0.944] | [0.912, 0.972] |
| isolation_forest | [0.420, 0.615] | [0.430, 0.588] | [0.420, 0.598] | [0.409, 0.602] |

## Recall per scenario (fixed thresholds)

| Model | Set | Scenario: recall (n) |
|---|---|---|
| rules | test | S1: 0.932 (44), S2: 0.588 (34), S3: 0.275 (40), S4: 0.558 (77) |
| decision_tree | test | S1: 1.000 (44), S2: 0.647 (34), S3: 0.800 (40), S4: 1.000 (77) |
| random_forest | test | S1: 1.000 (44), S2: 0.559 (34), S3: 0.775 (40), S4: 1.000 (77) |
| xgboost | test | S1: 1.000 (44), S2: 0.618 (34), S3: 0.825 (40), S4: 1.000 (77) |
| isolation_forest | test | S1: 0.568 (44), S2: 0.294 (34), S3: 0.250 (40), S4: 0.701 (77) |
| rules | stress_s5 | S5: 0.466 (2821) |
| decision_tree | stress_s5 | S5: 0.715 (2821) |
| random_forest | stress_s5 | S5: 0.677 (2821) |
| xgboost | stress_s5 | S5: 0.468 (2821) |
| isolation_forest | stress_s5 | S5: 0.411 (2821) |

## Calibration on test (probability models)

| Model | ECE raw | ECE isotonic (fit on val) | Brier raw |
|---|---|---|---|
| decision_tree | 0.065 | 0.004 | 0.027 |
| random_forest | 0.026 | 0.005 | 0.010 |
| xgboost | 0.058 | 0.004 | 0.017 |

## Sensitivity (test set, fixed thresholds): PR-AUC / F1

| Perturbation | rules | decision_tree | random_forest | xgboost | isolation_forest |
|---|---|---|---|---|---|
| noise_10 | 0.448 / 0.604 | 0.880 / 0.921 | 0.925 / 0.916 | 0.906 / 0.908 | 0.501 / 0.502 |
| noise_25 | 0.416 / 0.566 | 0.854 / 0.880 | 0.897 / 0.878 | 0.886 / 0.869 | 0.480 / 0.482 |
| missing_10pct | 0.442 / 0.608 | 0.816 / 0.865 | 0.899 / 0.859 | 0.862 / 0.863 | 0.476 / 0.459 |
| drift_qty_x1.3 | 0.392 / 0.540 | 0.883 / 0.926 | 0.911 / 0.915 | 0.909 / 0.858 | 0.434 / 0.460 |

## Seed stability (test; mean +/- std over seeds)

Decision tree and XGBoost (no subsampling) are essentially deterministic, so zero spread there is not evidence of robustness.

| Model | PR-AUC | F1 |
|---|---|---|
| decision_tree | 0.885 +/- 0.000 | 0.926 +/- 0.000 |
| random_forest | 0.937 +/- 0.001 | 0.915 +/- 0.001 |
| xgboost | 0.923 +/- 0.000 | 0.921 +/- 0.000 |
| isolation_forest | 0.548 +/- 0.007 | 0.530 +/- 0.007 |

## Inference time and model size

| Model | Single-row median ms | p95 ms | Batch CPU s | Size bytes |
|---|---|---|---|---|
| rules | 1.216 | 1.694 | 0.001 | 0 |
| decision_tree | 1.023 | 1.566 | 0.002 | 6953 |
| random_forest | 12.109 | 13.978 | 0.055 | 6188009 |
| xgboost | 1.679 | 2.453 | 0.008 | 332184 |
| isolation_forest | 12.973 | 14.790 | 0.043 | 2818301 |

Caveats: labels are generator-defined; the rule baseline's thresholds were fixed a priori (not tuned) by someone who knows the scenarios; early rows of a burst cannot be flagged from earlier history alone; timings come from one machine.
