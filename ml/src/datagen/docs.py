"""Writes the data dictionary and provenance statement next to the data."""
from __future__ import annotations

DICTIONARY = [
    ("transfer_id", "id", "Unique id, assigned after chronological sorting."),
    ("batch_id", "id / group key", "Batch the transfer belongs to. Used for group splitting; NOT a model feature."),
    ("ts", "datetime", "Transfer initiation time (synthetic)."),
    ("from_org / to_org", "id", "Sender and recipient organisation ids (M=manufacturer, W=wholesaler, D=distributor, P=pharmacy)."),
    ("scenario", "label detail", "N0 normal; S1 quantity spike; S2 split-and-rapid-forward; S3 unusual counterparty with high quantity; S4 off-hours burst; S5 slow-drip (stress set only). NOT a feature."),
    ("label", "target", "0 normal, 1 suspicious. Defined by the generator's scenario, not by real counterfeit status. NOT a feature."),
    ("split", "partition", "train / val / test (group + time split) or stress (S5 stress set)."),
    ("qty", "feature", "Units in the transfer."),
    ("qty_ratio", "feature", "qty / sender's available quantity before the transfer."),
    ("qty_share_of_batch", "feature", "qty / batch initial quantity."),
    ("sender_qty_z", "feature", "z-score of qty_ratio against the sender's earlier transfers (0 if fewer than 5 earlier transfers)."),
    ("has_history", "feature", "1 if the sender has at least 5 earlier transfers."),
    ("partial_count_60m", "feature", "Earlier transfers by the same sender of the same batch within the previous 60 minutes."),
    ("sender_tx_60m", "feature", "Earlier transfers by the same sender (any batch) within the previous 60 minutes."),
    ("pair_novel", "feature", "1 if this sender-recipient pair has not appeared earlier."),
    ("hour", "feature", "Hour of day of the transfer."),
    ("is_off_hours", "feature", "1 if before 08:00, from 18:00, or on a weekend."),
    ("days_to_expiry", "feature", "Days from transfer date to batch expiry date."),
    ("from_role_code / to_role_code", "feature", "Role codes: manufacturer 0, wholesaler 1, distributor 2, pharmacy 3."),
    ("available_before, initial_qty, mfg_date, expiry_date, from_role, to_role", "raw", "Raw columns kept for audit; used only through the features above."),
]


def dictionary_md() -> str:
    rows = "\n".join(f"| `{a}` | {b} | {c} |" for a, b, c in DICTIONARY)
    return f"# Data dictionary (SYNTHETIC DATA)\n\n| Column | Role | Description |\n|---|---|---|\n{rows}\n"


def provenance_md(meta: dict) -> str:
    return f"""# Provenance statement

**All data in this folder is SYNTHETIC.** It was produced by `datagen` (seed {meta['config']['seed']}) and does not
come from any real pharmaceutical supply chain, pharmacy, patient or commercial record. No external dataset or
licence is involved. Labels come from generator scenarios and are **not** evidence of real counterfeit medicines;
results on this data must never be presented as real-world counterfeit detection (PDF section 17).

## Generator assumptions (all invented by the project, not estimated from real data)
- Role flow: manufacturer to wholesaler or distributor; wholesaler to distributor; distributor to pharmacy.
- Normal transfers use mostly usual partners, business hours, and role-dependent quantity fractions.
- Suspicious scenarios S1 to S4 are injected with probability {meta['config']['inject_prob']} per planned transfer;
  S5 (slow-drip) appears only in the separate stress set (`stress_s5.csv`), generated with a different seed.
- Hard-rule violations (expired, recalled, unauthorized, over-quantity) are not generated here: chaincode blocks them.

## Splits and leakage controls
- Whole batches stay in one partition; partitions are ordered by each batch's first transfer time.
- Features use earlier rows only (verified by an automated truncation test). Preprocessing must be fitted on `train` only.
- Thresholds are chosen on `val`; `test` is untouched until the final report; S5 is never used for training or validation.

## Reproduce
`PYTHONPATH=ml/src python -m datagen.cli --seed {meta['config']['seed']} --out ml/data/generated`
Realised class balance and file hashes are in `dataset_meta.json`.
"""
