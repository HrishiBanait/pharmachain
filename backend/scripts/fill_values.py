"""Fills docs/manuscript/values.json from the recorded evidence files, each value with the file it came from.

    python backend/scripts/fill_values.py [--root .] [--bench-tx 1000 --bench-conc 16] [--policy-tx 500 --policy-conc 16]

Takes the newest docs/evidence/benchmarks-*/report.md, security-*.md, tamper-evidence-*.log and policy-*.md (or the paths given). A missing file leaves its
values pending; a file that cannot be read exits with 1, and values from the other files are still written. Nothing is ever estimated."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def latest(root: Path, pattern: str):
    files = sorted(root.glob(pattern))
    return files[-1] if files else None


def sections(text: str) -> dict:
    out, cur = {}, None
    for ln in text.splitlines():
        if ln.startswith("## "):
            cur = ln[3:].strip()
            out[cur] = []
        elif cur is not None:
            out[cur].append(ln)
    return out


def table(lines):
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines if ln.startswith("|")]
    if len(rows) < 2:
        return [], []
    return rows[0], [r for r in rows[2:] if len(r) == len(rows[0])]


def num(cell: str) -> float:
    m = re.match(r"^\s*(-?[0-9][0-9,]*\.?[0-9]*)", cell)
    if not m:
        raise ValueError(f"not a number: {cell!r}")
    return float(m.group(1).replace(",", ""))


def bench_values(text: str, tx: int, conc: int) -> dict:
    sec = sections(text)
    tkey = next((k for k in sec if k.startswith("Transfers")), None)
    okey = next((k for k in sec if k.startswith("Overhead ratios")), None)
    skey = next((k for k in sec if k.startswith("Storage growth")), None)
    if not (tkey and okey and skey):
        raise ValueError("the report lacks the transfers, overhead or storage tables")
    h, rows = table(sec[tkey])
    i = {name: n for n, name in enumerate(h)}
    cell = lambda cfg: next((r for r in rows if r[i["workload"]] == "uniform" and int(r[i["tx"]]) == tx and int(r[i["concurrency"]]) == conc and r[i["config"]] == cfg), None)
    ra, rc = cell("A"), cell("C")
    if ra is None or rc is None:
        have = sorted({(r[i["workload"]], r[i["tx"]], r[i["concurrency"]]) for r in rows})
        raise ValueError(f"no uniform cell with {tx} transfers at concurrency {conc} for configurations A and C; the report has {have}")
    oh, orows = table(sec[okey])
    j = {name: n for n, name in enumerate(oh)}
    row = next((r for r in orows if r[j["workload"]] == "uniform" and int(r[j["tx"]]) == tx and int(r[j["concurrency"]]) == conc
                and r[j["comparison"]] == "blockchain vs database, no ML"), None)
    if row is None:
        raise ValueError("no overhead row for blockchain vs database without ML in that cell (configuration B missing?)")
    lat_ratio, tps_ratio = row[j["latency p50 ratio"]], row[j["throughput ratio"]]
    if "n/a" in (lat_ratio, tps_ratio):
        raise ValueError("the overhead ratios are n/a in that cell")
    sh, srows = table(sec[skey])
    store = {r[0]: num(r[1]) for r in srows}
    if "A" not in store or "B" not in store:
        raise ValueError("the storage table has no rows for A and B")
    return {"bench": {"latency_ratio_b_a": lat_ratio, "throughput_ratio_b_a": tps_ratio,
                      "ml_overhead_ms": f"{num(rc[i['p50 ms']]) - num(ra[i['p50 ms']]):.1f}",
                      "storage_per_tx_a": f"{store['A']:.0f}", "storage_per_tx_b": f"{store['B']:.0f}"}}


def security_values(text: str) -> dict:
    cases = [re.split(r"\s*\|\s*", ln.strip().strip("|")) for ln in text.splitlines() if re.match(r"^\|\s*S\d+ ", ln)]
    if not cases:
        raise ValueError("no S1..S9 rows found")
    return {"sec": {"total": str(len(cases)), "passed": str(sum(c[1].strip() == "PASS" for c in cases))}}


def tamper_values(text: str) -> dict:
    if not re.search(r"^TAMPER EVIDENCE OK", text, re.M):
        raise ValueError("the run did not finish with TAMPER EVIDENCE OK")
    blocks = [int(n) for n in re.findall(r"^PASS: .*: (\d+) blocks, hash chain intact", text, re.M)]
    if not blocks:
        raise ValueError("no verified chain lines found")
    return {"tamper": {"blocks": str(min(blocks))}}


def policy_values(text: str, tx: int, conc: int) -> dict:
    h, rows = table([ln for ln in text.splitlines() if ln.startswith("|")])
    i = {name: n for n, name in enumerate(h)}
    out = {}
    for policy, key in (("2 of 5", "tps_2of5"), ("5 of 5", "tps_5of5")):
        r = next((r for r in rows if int(r[i["transfers"]]) == tx and int(r[i["concurrency"]]) == conc and r[i["policy"]] == policy), None)
        if r is None:
            raise ValueError(f"no row for {policy} with {tx} transfers at concurrency {conc}")
        out[key] = f"{num(r[i['throughput tx/s']]):.1f}"
    return {"policy": out}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--values", default="docs/manuscript/values.json")
    for k in ("bench", "security", "tamper", "policy"):
        ap.add_argument(f"--{k}", default="")
    ap.add_argument("--bench-tx", type=int, default=1000)
    ap.add_argument("--bench-conc", type=int, default=16)
    ap.add_argument("--policy-tx", type=int, default=500)
    ap.add_argument("--policy-conc", type=int, default=16)
    a = ap.parse_args(argv)
    root = Path(a.root)
    vpath = root / a.values
    values = json.loads(vpath.read_text()) if vpath.is_file() else {}
    jobs = [("benchmark report", a.bench, "docs/evidence/benchmarks-*/report.md", lambda t: bench_values(t, a.bench_tx, a.bench_conc)),
            ("security evidence", a.security, "docs/evidence/security-*.md", security_values),
            ("tamper-evidence log", a.tamper, "docs/evidence/tamper-evidence-*.log", tamper_values),
            ("policy comparison", a.policy, "docs/evidence/policy-*.md", lambda t: policy_values(t, a.policy_tx, a.policy_conc))]
    code = 0
    for label, explicit, pattern, parse in jobs:
        path = (root / explicit) if explicit else latest(root, pattern)
        if path is None or not Path(path).is_file():
            print(f"skipped: no {label} found, its values stay pending")
            continue
        try:
            found = parse(Path(path).read_text())
        except (ValueError, KeyError, StopIteration) as e:
            print(f"ERROR in {label} {Path(path).relative_to(root)}: {e}", file=sys.stderr)
            code = 1
            continue
        src = Path(path).relative_to(root).as_posix()
        for group, items in found.items():
            for k, v in items.items():
                values.setdefault(group, {})[k] = {"value": v, "source": src}
                print(f"filled {group}.{k} = {v}  (from {src})")
    vpath.parent.mkdir(parents=True, exist_ok=True)
    vpath.write_text(json.dumps(values, indent=2) + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
