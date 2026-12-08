# Provenance statement

**All data in this folder is SYNTHETIC.** It was produced by `datagen` (seed 42) and does not
come from any real pharmaceutical supply chain, pharmacy, patient or commercial record. No external dataset or
licence is involved. Labels come from generator scenarios and are **not** evidence of real counterfeit medicines;
results on this data must never be presented as real-world counterfeit detection (PDF section 17).

## Generator assumptions (all invented by the project, not estimated from real data)
- Role flow: manufacturer to wholesaler or distributor; wholesaler to distributor; distributor to pharmacy.
- Normal transfers use mostly usual partners, business hours, and role-dependent quantity fractions.
- Suspicious scenarios S1 to S4 are injected with probability 0.03 per planned transfer;
  S5 (slow-drip) appears only in the separate stress set (`stress_s5.csv`), generated with a different seed.
- Hard-rule violations (expired, recalled, unauthorized, over-quantity) are not generated here: chaincode blocks them.

## Splits and leakage controls
- Whole batches stay in one partition; partitions are ordered by each batch's first transfer time.
- Features use earlier rows only (verified by an automated truncation test). Preprocessing must be fitted on `train` only.
- Thresholds are chosen on `val`; `test` is untouched until the final report; S5 is never used for training or validation.

## Reproduce
`PYTHONPATH=ml/src python -m datagen.cli --seed 42 --out ml/data/generated`
Realised class balance and file hashes are in `dataset_meta.json`.
