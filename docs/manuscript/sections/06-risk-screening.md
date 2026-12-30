## 5. Risk screening

**Data.** No public data set with labelled suspicious custody transfers was found, so training and evaluation use a seeded synthetic generator. Batches pass through
permitted routes with role-dependent quantities and business-hours timing; four suspicious scenarios are injected into the main data (a quantity spike, many partial
forwards in minutes, a first-time counterparty with a large quantity, a night-time burst) and a fifth, a slow drip of small transfers, only into a separate stress set
that no training or selection step sees. The splits contain {{v.data.train_rows}} training rows ({{v.data.train_pos}} suspicious), {{v.data.val_rows}} validation rows,
{{v.data.test_rows}} test rows ({{v.data.test_pos}} suspicious) and a stress set of {{v.data.stress_rows}} rows ({{v.data.stress_pos}} suspicious). Whole batches stay
in one split and splits are ordered in time. **Labels are defined by the generator, not by real counterfeit status.**

**Features and models.** Thirteen features describe a transfer relative to history available at that moment (quantity ratios and a per-sender z-score, transfer
counts in the preceding hour, counterparty novelty, hour and off-hours flag, days to expiry, sender and recipient role); tests confirm they are causal and independent of
the labels. We compare four fixed hand-written rules, a decision tree, a random forest, gradient-boosted trees and an unsupervised isolation forest. Hyperparameters
are chosen by validation PR-AUC (selected family: {{ml.best_family}}), the alert threshold maximizes F1 on validation, and the test set is evaluated once.

**Results.**

| Model | Precision | Recall | F1 | PR-AUC | PR-AUC 95% CI |
|---|---|---|---|---|---|
| Rule baseline | {{ml.test.rules.precision:.3f}} | {{ml.test.rules.recall:.3f}} | {{ml.test.rules.f1:.3f}} | {{ml.test.rules.pr_auc:.3f}} | [{{ml.test_ci_95_batch_bootstrap.rules.pr_auc.0:.3f}}, {{ml.test_ci_95_batch_bootstrap.rules.pr_auc.1:.3f}}] |
| Decision tree | {{ml.test.decision_tree.precision:.3f}} | {{ml.test.decision_tree.recall:.3f}} | {{ml.test.decision_tree.f1:.3f}} | {{ml.test.decision_tree.pr_auc:.3f}} | [{{ml.test_ci_95_batch_bootstrap.decision_tree.pr_auc.0:.3f}}, {{ml.test_ci_95_batch_bootstrap.decision_tree.pr_auc.1:.3f}}] |
| Random forest | {{ml.test.random_forest.precision:.3f}} | {{ml.test.random_forest.recall:.3f}} | {{ml.test.random_forest.f1:.3f}} | {{ml.test.random_forest.pr_auc:.3f}} | [{{ml.test_ci_95_batch_bootstrap.random_forest.pr_auc.0:.3f}}, {{ml.test_ci_95_batch_bootstrap.random_forest.pr_auc.1:.3f}}] |
| Gradient boosting | {{ml.test.xgboost.precision:.3f}} | {{ml.test.xgboost.recall:.3f}} | {{ml.test.xgboost.f1:.3f}} | {{ml.test.xgboost.pr_auc:.3f}} | [{{ml.test_ci_95_batch_bootstrap.xgboost.pr_auc.0:.3f}}, {{ml.test_ci_95_batch_bootstrap.xgboost.pr_auc.1:.3f}}] |
| Isolation forest | {{ml.test.isolation_forest.precision:.3f}} | {{ml.test.isolation_forest.recall:.3f}} | {{ml.test.isolation_forest.f1:.3f}} | {{ml.test.isolation_forest.pr_auc:.3f}} | [{{ml.test_ci_95_batch_bootstrap.isolation_forest.pr_auc.0:.3f}}, {{ml.test_ci_95_batch_bootstrap.isolation_forest.pr_auc.1:.3f}}] |

Intervals come from resampling whole batches. The supervised tree models clearly outperform the rule baseline and the unsupervised model, but their intervals overlap,
so **we make no claim that one of them is better than another**. On the unseen slow-drip scenario every model degrades; the random forest keeps a recall of
{{ml.stress_s5.random_forest.recall:.3f}} at a precision of {{ml.stress_s5.random_forest.precision:.3f}}, whereas gradient boosting reaches a recall of {{ml.stress_s5.xgboost.recall:.3f}}.
Recall on the burst scenario stays near {{ml.per_scenario_recall.test.random_forest.S2.recall:.2f}} for the forest: the first transfers of a burst look normal from
earlier history alone, a structural ceiling for any causal screening model.

**Calibration.** Raw random-forest scores have an expected calibration error of {{ml.calibration.random_forest.raw.ece:.3f}}; an isotonic correction fitted on validation data
reduces it to {{ml.calibration.random_forest.isotonic_fit_on_val.ece:.3f}}. The deployed scores are not yet corrected and are used only to rank transfers.

**Reproducibility.** Seeds, library versions and file hashes are fixed. A test on a 12-core machine exposed that multithreaded forest prediction adds tree votes in a varying
order and changes the last bits of the scores; prediction is therefore single-threaded.
