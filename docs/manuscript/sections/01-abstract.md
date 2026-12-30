# PharmaChain: Traceability with Deterministic Ledger Rules and Advisory Risk Screening for Pharmaceutical Supply Chains

## Abstract

Counterfeit and diverted medicines move through supply chains that no single party controls. PharmaChain is a research prototype that records custody of
medicine batches on a permissioned Hyperledger Fabric ledger shared by manufacturers, wholesalers, distributors, pharmacies and an auditor. Deterministic
chaincode rules decide whether a transaction is valid; a machine-learning model scores each transfer and flags unusual ones for human review, but it never
blocks a transaction and never labels a medicine counterfeit. We describe the design, report a measured evaluation, and state what the evidence does not show.
On synthetic data, supervised tree models reach a test F1 of {{ml.test.random_forest.f1:.3f}} (random forest) against {{ml.test.rules.f1:.3f}} for a fixed rule baseline;
the three tree models cannot be ranked because their confidence intervals overlap. Relative to a central-database baseline, the ledger configuration shows a
median transfer latency ratio of {{v.bench.latency_ratio_b_a}} and the risk-screening step adds {{v.bench.ml_overhead_ms}} ms per transfer.
All learning results use synthetic data and are not evidence of real-world counterfeit detection.

**Keywords:** pharmaceutical supply chain, permissioned blockchain, Hyperledger Fabric, anomaly screening, random forest, class imbalance
