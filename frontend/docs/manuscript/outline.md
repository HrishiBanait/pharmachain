# Manuscript outline

1. Introduction: counterfeit and diverted medicines; what a ledger can and cannot guarantee (integrity of records, not authenticity of goods).
2. Related work: from the Milestone 2 literature matrix only (no unverified citations); prior uses of the name "PharmaChain" are acknowledged here.
3. System design: actors and trust, data model, two-phase custody, role attributes in certificates, advisory ML boundary, off-chain audit log.
4. Implementation: Fabric network, chaincode layers (rules / contract / adapter), bridge, backend, frontend.
5. Risk screening: synthetic data and its limits, features, models, leakage controls, results with confidence intervals, calibration, stress scenario.
6. Evaluation: (a) correctness and security cases; (b) ledger tamper evidence; (c) benchmarks A-D and ablation V1-V4; (d) endorsement-policy cost.
7. Discussion: what the overhead buys, where the design is weak (trust gap of off-chain scores, operator-held scan counters, client timestamps).
8. Limitations and future work (`limitations.md`).
9. Conclusion.

Every number in sections 5 and 6 is copied from a file listed in `docs/EVIDENCE.md` or `ml/reports/results.md`, and `claims.md` records which file.
