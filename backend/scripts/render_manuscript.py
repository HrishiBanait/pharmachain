"""Assembles docs/manuscript/sections/*.md into one manuscript, filling every number from a result file.

    python backend/scripts/render_manuscript.py [--final]

Placeholders:  {{ml.test.random_forest.f1:.3f}}  value from ml/reports/metrics.json (dotted path, integers index lists)
               {{v.bench.latency_ratio_b_a}}     value from docs/manuscript/values.json; the entry needs "value" and a "source" file that must exist
               {{include:limitations.md}}        text of a file under docs/manuscript
Draft mode writes [PENDING: key] for anything unresolved. --final exits 1 if anything is pending or a TODO marker remains."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z0-9_.]+)(?::([^{}\s]+))?\s*\}\}")
INCLUDE = re.compile(r"\{\{\s*include:([A-Za-z0-9_./-]+)\s*\}\}")
TODO = re.compile(r"\bTODO\b")


class Pending(Exception):
    pass


def lookup(data, path: str):
    cur = data
    for part in path.split("."):
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                raise Pending(f"{path}: no list item {part}")
        elif isinstance(cur, dict):
            if part not in cur:
                raise Pending(f"{path}: no key {part}")
            cur = cur[part]
        else:
            raise Pending(f"{path}: cannot go into a plain value at {part}")
    return cur


def resolve(key: str, spec: str | None, ml, values, root: Path) -> str:
    ns, _, rest = key.partition(".")
    if ns == "ml":
        if ml is None:
            raise Pending(f"{key}: metrics file not available")
        v = lookup(ml, rest)
    elif ns == "v":
        try:
            entry = lookup(values or {}, rest)
        except Pending as e:
            detail = str(e).split(": ", 1)[-1]
            raise Pending(f"{key}: {detail}") from e

        if not isinstance(entry, dict) or "value" not in entry:
            raise Pending(f"{key}: not a value entry")
        src = str(entry.get("source", "")).split("#")[0]
        if not src:
            raise Pending(f"{key}: the entry has no source file")
        if not (root / src).is_file():
            raise Pending(f"{key}: evidence file {src} not found")
        v = entry["value"]
    else:
        raise Pending(f"{key}: unknown namespace {ns!r} (use ml. or v.)")

    if isinstance(v, (dict, list)):
        raise Pending(f"{key}: refers to a structure, not a single value")
    if spec:
        try:
            return format(v, spec)
        except (ValueError, TypeError):
            raise Pending(f"{key}: cannot format {v!r} with {spec!r}")
    return str(v)


def expand_includes(text: str, base: Path) -> str:
    def sub(m):
        p = (base / m.group(1)).resolve()
        if base.resolve() not in p.parents or not p.is_file():
            raise ValueError(f"include {m.group(1)!r} is outside {base} or missing")
        return p.read_text()
    return INCLUDE.sub(sub, text)


def render(text: str, ml, values, root: Path):
    pending, resolved = [], 0

    def sub(m):
        nonlocal resolved
        try:
            out = resolve(m.group(1), m.group(2), ml, values, root)
            resolved += 1
            return out
        except Pending as e:
            pending.append(str(e))
            return f"[PENDING: {m.group(1)}]"
    return PLACEHOLDER.sub(sub, text), pending, resolved


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sections", default="docs/manuscript/sections")
    ap.add_argument("--metrics", default="ml/reports/metrics.json")
    ap.add_argument("--values", default="docs/manuscript/values.json")
    ap.add_argument("--out", default="docs/manuscript/manuscript.md")
    ap.add_argument("--root", default=".")
    ap.add_argument("--final", action="store_true")
    a = ap.parse_args(argv)
    sections = sorted(Path(a.sections).glob("*.md"))
    if not sections:
        print(f"no sections found in {a.sections}", file=sys.stderr)
        return 2
    try:
        ml = json.loads(Path(a.metrics).read_text()) if Path(a.metrics).is_file() else None
        values = json.loads(Path(a.values).read_text()) if Path(a.values).is_file() else {}
        text = "\n\n".join(expand_includes(s.read_text(), Path(a.sections).parent) for s in sections)
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out, pending, resolved = render(text, ml, values, Path(a.root))
    todos = len(TODO.findall(out))
    Path(a.out).write_text(out + "\n")
    print(f"wrote {a.out}: {resolved} values filled, {len(pending)} pending, {todos} TODO marker(s)")
    for p in sorted(set(pending)):
        print(f"  pending: {p}")
    if a.final and (pending or todos):
        print("FINAL CHECK FAILED: resolve every pending value and TODO first", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
