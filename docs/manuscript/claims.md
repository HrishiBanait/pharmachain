# Claim ledger

A claim may enter the manuscript only when its evidence file exists in the repository and the status is "verified".

| Claim | Evidence | Status |
|---|---|---|
| Rules are enforced by chaincode independent of the ML score | `docs/evidence/e2e-5org-*.log` (flagged transfer succeeds; rejections carry ERR codes), `docs/evidence/security-*.md` S9 | verified once the files exist |
| Replayed requests, wrong owners, oversells, recalled batches and altered documents are rejected or detected | `docs/evidence/security-*.md` S3-S8 | pending the run on your machine |
| A rewritten ledger is detected | `docs/evidence/tamper-evidence-*.log` | pending the run |
| Supervised tree models beat a rule baseline on synthetic data | `ml/reports/results.md` | verified on synthetic data only |
| The tree models cannot be ranked against each other | confidence intervals in `ml/reports/results.md` | verified |
| Blockchain and ML overhead (latency, throughput, storage) | `docs/evidence/benchmarks-*/report.md` | pending the full runs |
| Cost of larger endorsement policies | `docs/evidence/policy-*.md` | pending the sweep |

Not claimable: real-world counterfeit detection; superiority of one tree model; that the ledger proves a physical pack is genuine; production readiness.
