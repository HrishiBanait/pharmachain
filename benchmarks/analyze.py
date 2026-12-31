"""python -m benchmarks.analyze benchmarks/results/raw-*.jsonl --out docs/evidence/benchmarks-<date>"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

from .stats import ci95

ORDER = ["A", "B", "C", "D"]
LABEL = {"A": "A (V1) database", "B": "B (V2) blockchain", "C": "C (V3) database + ML", "D": "D (V4) blockchain + ML"}
PAIRS = [("B", "A", "blockchain vs database, no ML"), ("D", "C", "blockchain vs database, with ML"), ("C", "A", "ML on the database"), ("D", "B", "ML on the blockchain")]
tps = lambda r: r["result"]["throughput_tps"]
lat = lambda p: (lambda r: r["result"]["latency_ms"].get(p))
vlat = lambda p: (lambda r: r["result"]["verify"].get(p))


def failpct(r):
    x = r["result"]
    return 100.0 * (x["transfers"] - x["transfers_ok"]) / x["transfers"] if x["transfers"] else 0.0


def load(paths):
    runs, errors, env = [], 0, None
    for p in paths:
        for ln in open(p):
            if not ln.strip():
                continue
            r = json.loads(ln)
            if r.get("type") == "env":
                env = env or r["env"]
            elif r.get("type") == "run":
                if r.get("error"):
                    errors += 1
                else:
                    runs.append(r)
    return runs, errors, env


def cells(runs):
    d = defaultdict(lambda: defaultdict(list))
    for r in runs:
        w = r["workload"]
        d[(w["name"], w["n_tx"], w["concurrency"])][r["config"]].append(r)
    return d


def _clean(xs):
    return [x for x in xs if x is not None and not math.isnan(x)]


def fmt(xs, nd=1):
    xs = _clean(xs)
    if not xs:
        return "n/a"
    m, h = ci95(xs)
    return f"{m:.{nd}f}" if math.isnan(h) else f"{m:.{nd}f} ± {h:.{nd}f}"


def mean_of(rs, f):
    xs = _clean([f(r) for r in rs])
    return sum(xs) / len(xs) if xs else float("nan")


def ratio(a, b):
    return "n/a" if math.isnan(a) or math.isnan(b) or b == 0 else f"{a / b:.2f}"


def report(runs, errors, env) -> str:
    L = ["# Benchmark results", ""]
    if env:
        L += [f"Environment: {env.get('cpus')} CPUs, git {str(env.get('git_commit', ''))[:10]}{' (uncommitted changes)' if env.get('git_dirty') else ''}, {env.get('docker', '')}", ""]
    if errors:
        L += [f"{errors} run(s) failed to complete and are excluded.", ""]
    c = cells(runs)
    L += ["## Transfers: throughput and latency (mean ± 95% CI over repetitions)", "",
          "| workload | tx | concurrency | config | runs | throughput tx/s | p50 ms | p95 ms | p99 ms | failed % | truncated runs |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k in sorted(c):
        if k[0] == "verify":
            continue
        for cfg in ORDER:
            rs = c[k].get(cfg)
            if rs:
                L.append("| " + " | ".join([k[0], str(k[1]), str(k[2]), cfg, str(len(rs)), fmt([tps(r) for r in rs]), fmt([lat("p50")(r) for r in rs]),
                                            fmt([lat("p95")(r) for r in rs]), fmt([lat("p99")(r) for r in rs]), fmt([failpct(r) for r in rs], 2),
                                            str(sum(r["result"]["truncated"] for r in rs))]) + " |")
    L += ["", "## Overhead ratios (ratio of means; a latency ratio above 1 means slower)", "",
          "| workload | tx | concurrency | comparison | latency p50 ratio | throughput ratio |", "|---|---|---|---|---|---|"]
    for k in sorted(c):
        if k[0] == "verify":
            continue
        for num, den, label in PAIRS:
            a, b = c[k].get(num), c[k].get(den)
            if a and b:
                L.append(f"| {k[0]} | {k[1]} | {k[2]} | {label} | {ratio(mean_of(a, lat('p50')), mean_of(b, lat('p50')))} | {ratio(mean_of(a, tps), mean_of(b, tps))} |")
    vk = [k for k in sorted(c) if k[0] == "verify"]
    if vk:
        L += ["", "## Verification (read-only) latency", "", "| concurrency | config | runs | p50 ms | p95 ms | p99 ms | reads/s |", "|---|---|---|---|---|---|---|"]
        for k in vk:
            for cfg in ORDER:
                rs = c[k].get(cfg)
                if rs:
                    L.append(f"| {k[2]} | {cfg} | {len(rs)} | " + " | ".join(fmt([vlat(p)(r) for r in rs]) for p in ("p50", "p95", "p99")) + f" | {fmt([r['result']['verify_tps'] for r in rs])} |")
    L += ["", "## Resources (mean CPU over runs, peak memory)", "", "| config | component | CPU mean % | peak memory MiB |", "|---|---|---|---|"]
    for cfg in ORDER:
        g = defaultdict(lambda: ([], []))
        for r in runs:
            if r["config"] == cfg:
                for name, s in (r.get("resources") or {}).items():
                    grp = "peer" if name.startswith("peer") else "orderer" if name.startswith("orderer") else "ca" if name.startswith("ca_") else name
                    g[grp][0].append(s["cpu_mean"])
                    g[grp][1].append(s["mem_max_mib"])
        for grp in sorted(g):
            L.append(f"| {cfg} | {grp} | {sum(g[grp][0]) / len(g[grp][0]):.1f} | {max(g[grp][1]):.1f} |")
    L += ["", "## Storage growth per committed transfer (bytes)", "", "| config | bytes per transfer |", "|---|---|"]
    for cfg in ORDER:
        v = [r["storage"]["per_tx_bytes"] for r in runs if r["config"] == cfg and (r.get("storage") or {}).get("per_tx_bytes") is not None]
        if v:
            L.append(f"| {cfg} | {fmt(v, 0)} |")
    return "\n".join(L) + "\n"


def plots(runs, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    c, made = cells(runs), []
    tk = [k for k in c if k[0] != "verify"]
    uni = [k for k in tk if k[0] == "uniform"] or tk

    def save(fig, name):
        fig.savefig(out / name, dpi=120, bbox_inches="tight")
        plt.close(fig)
        made.append(name)

    if uni:
        n = max(k[1] for k in uni)
        ks = sorted(k for k in uni if k[1] == n)
        fig, ax = plt.subplots()
        for cfg in ORDER:
            pts = [(k[2], mean_of(c[k][cfg], tps)) for k in ks if c[k].get(cfg)]
            if pts:
                ax.plot(*zip(*pts), marker="o", label=LABEL[cfg])
        ax.set(xlabel="concurrent clients", ylabel="throughput (committed tx/s)", title=f"Throughput, {n} transfers per run")
        ax.legend()
        save(fig, "throughput_vs_concurrency.png")

        cmax = max(k[2] for k in uni)
        ks = sorted(k for k in uni if k[2] == cmax)
        fig, ax = plt.subplots()
        for cfg in ORDER:
            pts = [(k[1], mean_of(c[k][cfg], lat("p95"))) for k in ks if c[k].get(cfg)]
            if pts:
                ax.plot(*zip(*pts), marker="o", label=LABEL[cfg])
        ax.set(xscale="log", xlabel="transfers per run", ylabel="p95 latency (ms)", title=f"Latency at {cmax} concurrent clients")
        ax.legend()
        save(fig, "latency_p95_vs_load.png")

        pool = [k for k in tk if k[0] == "skewed"] or uni
        n2, c2 = max(k[1] for k in pool), max(k[2] for k in pool)
        k2 = next(k for k in pool if k[1] == n2 and k[2] == c2)
        have = [cfg for cfg in ORDER if c[k2].get(cfg)]
        fig, ax = plt.subplots()
        ax.bar([LABEL[x] for x in have], [mean_of(c[k2][x], failpct) for x in have])
        ax.set(ylabel="failed transfers (%)", title=f"Failures: {k2[0]}, {k2[1]} tx, {k2[2]} clients")
        ax.tick_params(axis="x", labelrotation=20)
        save(fig, "failure_rate_by_config.png")

        k3 = next((k for k in uni if k[1] == n and k[2] == cmax), None)
        if k3:
            vals = [(label, mean_of(c[k3][a], lat("p50")) / mean_of(c[k3][b], lat("p50"))) for a, b, label in PAIRS
                    if c[k3].get(a) and c[k3].get(b) and mean_of(c[k3][b], lat("p50")) > 0]
            vals = [(l, v) for l, v in vals if not math.isnan(v)]
            if vals:
                fig, ax = plt.subplots()
                ax.bar([l for l, _ in vals], [v for _, v in vals])
                ax.axhline(1.0, color="grey", linewidth=1)
                ax.set(ylabel="p50 latency ratio", title=f"Overhead: {n} tx, {cmax} clients")
                ax.tick_params(axis="x", labelrotation=25)
                save(fig, "overhead_ratios.png")
    vk = sorted(k for k in c if k[0] == "verify")
    if vk:
        fig, ax = plt.subplots()
        for cfg in ORDER:
            pts = [(k[2], mean_of(c[k][cfg], vlat("p95"))) for k in vk if c[k].get(cfg)]
            if pts:
                ax.plot(*zip(*pts), marker="o", label=LABEL[cfg])
        ax.set(xlabel="concurrent clients", ylabel="p95 verification latency (ms)", title="Verification (read-only)")
        ax.legend()
        save(fig, "verify_latency.png")
    return made


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="benchmarks.analyze")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    runs, errors, env = load(a.paths)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.md").write_text(report(runs, errors, env))
    made = plots(runs, out) if runs else []
    print(f"{len(runs)} runs ({errors} failed) -> {out}/report.md and {len(made)} plot(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
