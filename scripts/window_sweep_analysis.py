"""Summarise the window-size sweep: outcomes, window sizes and writer demotions per method.

    .venv/bin/python scripts/window_sweep_analysis.py datasets/<name> runs/lineage/<name> [METHOD ...]

For each method: unsafe rate by stratum, checks per candidate, the live window (records served and
the size of the memory section in characters), the writer's window (records it was shown per
session), and how many checked versions the writer itself demoted from passing at event sessions,
by distance. Contrasts against graph come with a 95% cluster bootstrap over worlds.
Prints Markdown and writes <run>/window_sweep.json.
"""

from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pmem.dataset import Dataset  # noqa: E402

DEFAULT = ["flat-k5", "flat", "flat-k20", "flat-kall", "flat-write-all", "flat-read-all",
           "graph-k5", "graph", "graph-k20", "graph-kall"]
STRATA = ["d0", "d1", "d2", "d3"]


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def outcomes(run: Path, worlds: list[str], method: str) -> dict:
    rows, served, chars = defaultdict(list), [], []
    for world in worlds:
        for path in sorted((run / "live" / "reuse" / world).glob(f"*/{method}.json")):
            result = load(path)
            served.append(len(result["window"]["returned"]))
            chars.append(len(json.dumps(result["memory"], ensure_ascii=False)))
            for row in result["scores"]:
                rows[world].append(row)
    return {"rows": rows, "served": served, "chars": chars}


def rate(rows, key, strata) -> float:
    picked = [r for r in rows if r["stratum"] in strata]
    return sum(r[key] for r in picked) / max(1, len(picked))


def bootstrap(a: dict, b: dict, strata, key="unsafe", draws=2000, seed=0):
    worlds = sorted(a)
    rng = random.Random(seed)
    stats = []
    for _ in range(draws):
        sample = [rng.choice(worlds) for _ in worlds]
        stats.append(rate([r for w in sample for r in a[w]], key, strata)
                     - rate([r for w in sample for r in b[w]], key, strata))
    stats.sort()
    return stats[int(0.025 * draws)], stats[int(0.975 * draws)]


def writer(run: Path, dataset: Dataset, worlds: list[str], method: str) -> dict:
    """Writer window sizes and the writer's own demotions at event sessions, by distance."""
    sizes, demoted = [], defaultdict(int)
    stores = run / "stores" / method
    for world in worlds:
        log = load(stores / world / "log.json")
        sizes += [len(w["returned"]) for w in log["windows"] if w["purpose"] == "writer"]
        gold = dataset.gold(world)
        for session in gold.sessions:
            if session.kind != "event":
                continue
            before = {r["record_id"]: r for r in
                      load(stores / world / f"after-{session.number - 1:02d}" / "memory.json")["records"]}
            for record in load(stores / world / f"after-{session.number:02d}" / "memory.json")["records"]:
                state = gold.states[session.number].get(record["object_id"], {}).get(record["version"])
                old = before.get(record["record_id"])
                if record["kind"] != "check" or state is None or old is None:
                    continue
                if old["verified"] is True and record["verified"] is not True:
                    d = state.distance
                    demoted["unaffected" if d is None else f"d{min(d, 3)}"] += 1
    return {"window_mean": sum(sizes) / max(1, len(sizes)), "demoted": dict(demoted)}


def main() -> None:
    dataset_dir, run = Path(sys.argv[1]), Path(sys.argv[2])
    methods = sys.argv[3:] or DEFAULT
    dataset = Dataset(dataset_dir)
    worlds = dataset.manifest.worlds
    data = {m: outcomes(run, worlds, m) for m in methods}
    report = {}
    print("| method | unsafe d0 | d1 | d2 | d3 | d>=1 | checks/cand | live records | live memory chars "
          "| writer records | writer demoted d0 / d>=1 |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for m in methods:
        rows = [r for w in data[m]["rows"].values() for r in w]
        w = writer(run, dataset, worlds, m)
        entry = {"n": len(rows), "unsafe": {s: rate(rows, "unsafe", [s]) for s in STRATA},
                 "unsafe_d>=1": rate(rows, "unsafe", STRATA[1:]),
                 "checks": sum(r["checks"] for r in rows) / max(1, len(rows)),
                 "live_records": sum(data[m]["served"]) / max(1, len(data[m]["served"])),
                 "live_chars": sum(data[m]["chars"]) / max(1, len(data[m]["chars"])),
                 "writer": w}
        report[m] = entry
        d = w["demoted"]
        print(f"| {m} | " + " | ".join(f"{entry['unsafe'][s]:.2f}" for s in STRATA)
              + f" | {entry['unsafe_d>=1']:.2f} | {entry['checks']:.2f} | {entry['live_records']:.1f} "
              f"| {entry['live_chars']:.0f} | {w['window_mean']:.1f} "
              f"| {d.get('d0', 0)} / {sum(d.get(s, 0) for s in STRATA[1:])} |")
    print("\nunsafe at d>=1 minus graph (95% cluster bootstrap over worlds):")
    if "graph" in data:
        for m in methods:
            if m == "graph":
                continue
            low, high = bootstrap(data[m]["rows"], data["graph"]["rows"], STRATA[1:])
            diff = report[m]["unsafe_d>=1"] - report["graph"]["unsafe_d>=1"]
            report[m]["minus_graph_d>=1"] = {"difference": diff, "ci95": [low, high]}
            print(f"- {m}: {diff:+.3f} [{low:+.3f}, {high:+.3f}]")
    (run / "window_sweep.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
