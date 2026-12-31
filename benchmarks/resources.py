"""Resource sampling (docker stats), storage probes and environment capture."""
from __future__ import annotations

import json
import os
import platform
import re
import resource
import subprocess
import threading
import time

_UNIT = {"B": 1 / 2**20, "KIB": 1 / 1024, "MIB": 1.0, "GIB": 1024.0, "KB": 1e3 / 2**20, "MB": 1e6 / 2**20, "GB": 1e9 / 2**20}


def to_mib(s: str) -> float:
    m = re.fullmatch(r"\s*([0-9.]+)\s*([A-Za-z]+)\s*", s)
    if not m or m.group(2).upper() not in _UNIT:
        raise ValueError(s)
    return float(m.group(1)) * _UNIT[m.group(2).upper()]


def parse_docker_stats(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        try:
            d = json.loads(line)
            out.append({"name": d["Name"], "cpu": float(d["CPUPerc"].rstrip("%")), "mem_mib": to_mib(d["MemUsage"].split("/")[0])})
        except (ValueError, KeyError, AttributeError):
            continue
    return out


def default_runner(cmd, timeout=30) -> str:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.stdout if p.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


class ResourceSampler:
    def __init__(self, prefixes, interval=2.0, runner=default_runner):
        self.prefixes, self.interval, self.runner = [p for p in prefixes if p], interval, runner
        self._data, self._stop, self._thread, self.failures = {}, threading.Event(), None, 0

    def _loop(self):
        while not self._stop.is_set():
            rows = [r for r in parse_docker_stats(self.runner(["docker", "stats", "--no-stream", "--format", "{{json .}}"]))
                    if any(r["name"].startswith(p) for p in self.prefixes)]
            if not rows:
                self.failures += 1
            for r in rows:
                self._data.setdefault(r["name"], []).append((r["cpu"], r["mem_mib"]))
            self._stop.wait(self.interval)

    def start(self):
        if self.prefixes:
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()

    def stop(self) -> dict:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=60)
        return {n: {"cpu_mean": sum(c for c, _ in v) / len(v), "cpu_max": max(c for c, _ in v), "mem_max_mib": max(m for _, m in v), "samples": len(v)}
                for n, v in self._data.items()}


def list_containers(prefixes, runner=default_runner) -> list[str]:
    return [n for n in runner(["docker", "ps", "--format", "{{.Names}}"]).split() if any(n.startswith(p) for p in prefixes)]


def du_bytes(container, path, runner=default_runner):
    try:
        return int(runner(["docker", "exec", container, "du", "-sb", path]).split()[0])
    except (IndexError, ValueError):
        return None


def fabric_storage(names, runner=default_runner):
    total = 0
    for n in names:
        b = du_bytes(n, "/var/hyperledger/production/orderer" if n.startswith("orderer.") else "/var/hyperledger/production", runner)
        if b is None:
            return None
        total += b
    return total if names else None


def sqlite_size(url: str) -> int:
    p = url.replace("sqlite:///", "", 1)
    return sum(os.path.getsize(p + s) for s in ("", "-wal") if os.path.exists(p + s))


def postgres_size(engine) -> int:
    from sqlalchemy import text
    with engine.connect() as c:
        return c.execute(text("SELECT pg_database_size(current_database())")).scalar()


def process_usage(cpu0: float) -> dict:
    return {"cpu_s": time.process_time() - cpu0, "peak_rss_mib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0}


def env_info() -> dict:
    def sh(*cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return ""
    mem = ""
    try:
        mem = next(l for l in open("/proc/meminfo") if l.startswith("MemTotal")).split()[1]
    except (OSError, StopIteration):
        pass
    return {"python": platform.python_version(), "platform": platform.platform(), "cpus": os.cpu_count(), "mem_total_kb": mem,
            "git_commit": sh("git", "rev-parse", "HEAD"), "git_dirty": bool(sh("git", "status", "--porcelain")), "docker": sh("docker", "--version"),
            "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
