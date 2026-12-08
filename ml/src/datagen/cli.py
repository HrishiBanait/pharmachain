"""Generate the synthetic dataset: python -m datagen.cli --seed 42 --out ml/data/generated"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from .docs import dictionary_md, provenance_md
from .features import build_features
from .simulate import Config, simulate
from .splits import assign_splits


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generate(cfg: Config, out: Path, stress_seed_offset: int = 1000, stress_inject_prob: float = 0.01):
    out.mkdir(parents=True, exist_ok=True)
    main = assign_splits(build_features(simulate(cfg)))
    stress_cfg = Config(**{**cfg.to_dict(), "seed": cfg.seed + stress_seed_offset, "inject_prob": stress_inject_prob,
                           "scenarios": ("S5",), "scenario_weights": cfg.scenario_weights})
    stress = build_features(simulate(stress_cfg))
    stress["split"] = "stress"

    main.to_csv(out / "dataset.csv", index=False)
    stress.to_csv(out / "stress_s5.csv", index=False)

    def summary(df):
        return {s: {"rows": int(len(g)), "suspicious": int(g.label.sum()), "suspicious_fraction": round(float(g.label.mean()), 4),
                    "batches": int(g.batch_id.nunique()), "scenarios": g.scenario.value_counts().to_dict()}
                for s, g in df.groupby("split")}

    meta = {"config": cfg.to_dict(), "stress_config": stress_cfg.to_dict(),
            "splits": {**summary(main), **summary(stress)},
            "files": {"dataset.csv": _sha(out / "dataset.csv"), "stress_s5.csv": _sha(out / "stress_s5.csv")},
            "note": "SYNTHETIC DATA. Labels are generator-defined, not real counterfeit status."}
    (out / "dataset_meta.json").write_text(json.dumps(meta, indent=2, default=str))
    (out / "DATA_DICTIONARY.md").write_text(dictionary_md())
    (out / "PROVENANCE.md").write_text(provenance_md(meta))
    return main, stress, meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--n-batches", type=int, default=600)
    ap.add_argument("--inject-prob", type=float, default=0.03)
    ap.add_argument("--out", default="ml/data/generated")
    a = ap.parse_args()
    cfg = Config(seed=a.seed, n_batches=a.n_batches, inject_prob=a.inject_prob)
    _, _, meta = generate(cfg, Path(a.out))
    for name, s in meta["splits"].items():
        print(f"{name:7s} rows={s['rows']:6d} suspicious={s['suspicious']:5d} ({s['suspicious_fraction']:.2%}) batches={s['batches']}")


if __name__ == "__main__":
    main()
