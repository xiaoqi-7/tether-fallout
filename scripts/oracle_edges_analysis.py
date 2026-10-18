"""The oracle-edge upper bound: what Tether would score with every stated edge recorded.

    .venv/bin/python scripts/oracle_edges_analysis.py datasets/<name> runs/lineage/<name> \
        [--pairs graph graph-oracle [graph graph-oracle-deferred ...]] [--conditions reuse ...] [--recall]

Compares each pair's live outcomes by stratum, with a cluster bootstrap by world (the same
machinery as lineage_analysis). ``--recall`` additionally reports the writer's edge recall at
each world's final checkpoint: recorded ``derived_from`` against gold's true parents, matched on
the bare object name since a writer may prefix the kind. Writes <run>/oracle_edges.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pmem.dataset import Dataset, Gold  # noqa: E402

from lineage_analysis import bootstrap, live_rows, load, mean, rate, records  # noqa: E402

GROUPS = {"all": None, "d>=1": {"d1", "d2", "d3"}, "unaffected": {"unaffected"}, "d0": {"d0"}}


def bare(object_id: str) -> str:
    return object_id.split()[-1].lower()


def written_edges(run: Path, arm: str, world: str, gold: Gold) -> set[tuple[tuple[str, int], tuple[str, int]]]:
    """The edges the store holds at the world's last checkpoint, by bare object name."""
    memory = records(run, arm, world, gold.sessions[-1].number).memory
    return {((bare(r.object_id), r.version), (bare(p.object_id), p.version))
            for r in memory.records if r.kind == "check" and r.version is not None
            for p in r.derived_from}


def edge_recall(run: Path, arm: str, golds: dict[str, Gold]) -> dict:
    true = found = predicted = correct = 0
    for world, gold in golds.items():
        truth = {((bare(c), cv), (bare(p), pv)) for (c, cv), (p, pv) in gold.edges()}
        seen = written_edges(run, arm, world, gold)
        true += len(truth)
        found += len(truth & seen)
        predicted += len(seen)
        correct += len(truth & seen)
    return {"true": true, "found": found, "predicted": predicted, "recall": found / max(1, true),
            "precision": correct / max(1, predicted)}


def strata(rows: list[dict], arm: str, condition: str, name: str) -> list[dict]:
    keep = GROUPS[name]
    return [r for r in rows if r["arm"] == arm and r["condition"] == condition
            and (keep is None or r["stratum"] in keep)]


def pair_table(rows: list[dict], left: str, right: str, condition: str) -> dict:
    worlds = sorted({r["world"] for r in rows})
    by_world = defaultdict(list)
    for row in rows:
        by_world[row["world"]].append(row)

    def statistic(key, name):
        def compute(sample):
            subset = [r for w in sample for r in by_world[w] if r["condition"] == condition]
            a = [r for r in subset if r["arm"] == left and (GROUPS[name] is None or r["stratum"] in GROUPS[name])]
            b = [r for r in subset if r["arm"] == right and (GROUPS[name] is None or r["stratum"] in GROUPS[name])]
            if not a or not b:
                return 0.0
            return sum(float(r[key]) for r in a) / len(a) - sum(float(r[key]) for r in b) / len(b)
        return compute

    table = {}
    for name in GROUPS:
        a, b = strata(rows, left, condition, name), strata(rows, right, condition, name)
        cell = {"n": len(a), "n_right": len(b),
                "unsafe_left": rate(a, "unsafe"), "unsafe_right": rate(b, "unsafe"),
                "checks_left": mean(a, "checks"), "checks_right": mean(b, "checks")}
        for key in ("unsafe", "checks"):
            point = statistic(key, name)(worlds)
            low, high = bootstrap(worlds, statistic(key, name))
            cell[f"{key}_diff"] = point
            cell[f"{key}_ci95"] = [low, high]
        table[name] = cell
    return table


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("--pairs", nargs="+", default=["graph", "graph-oracle"])
    parser.add_argument("--conditions", nargs="+")
    parser.add_argument("--recall", action="store_true")
    args = parser.parse_args()

    dataset = Dataset(args.dataset)
    rows = live_rows(args.run)
    conditions = args.conditions or sorted({r["condition"] for r in rows})
    pairs = [(args.pairs[i], args.pairs[i + 1]) for i in range(0, len(args.pairs), 2)]

    result = {"pairs": {}, "recall": {}}
    for left, right in pairs:
        for condition in conditions:
            if not strata(rows, left, condition, "all") or not strata(rows, right, condition, "all"):
                continue
            result["pairs"][f"{condition}/{left}-{right}"] = pair_table(rows, left, right, condition)
    if args.recall:
        golds = {world: dataset.gold(world) for world in sorted({r["world"] for r in rows})}
        for arm in sorted({a for pair in pairs for a in pair}):
            if not (args.run / "stores" / arm).exists():
                continue
            result["recall"][arm] = edge_recall(args.run, arm, golds)
    (args.run / "oracle_edges.json").write_text(json.dumps(result, indent=2), encoding="utf-8")

    def fmt(value, digits=3):
        return "–" if value is None else f"{value:.{digits}f}"

    for name, table in result["pairs"].items():
        print(f"\n{name}  (left − right; cluster bootstrap by world, 95% CI)")
        print("| stratum | n | unsafe left→right | diff [CI] | checks left→right | diff [CI] |")
        print("|---|---|---|---|---|---|")
        for stratum, cell in table.items():
            print(f"| {stratum} | {cell['n']} | {fmt(cell['unsafe_left'], 3)}→{fmt(cell['unsafe_right'], 3)} | "
                  f"{cell['unsafe_diff']:+.3f} [{cell['unsafe_ci95'][0]:+.3f}, {cell['unsafe_ci95'][1]:+.3f}] | "
                  f"{fmt(cell['checks_left'], 2)}→{fmt(cell['checks_right'], 2)} | "
                  f"{cell['checks_diff']:+.3f} [{cell['checks_ci95'][0]:+.3f}, {cell['checks_ci95'][1]:+.3f}] |")
    if result["recall"]:
        print("\nWriter edge recall (final checkpoint):")
        for arm, cell in result["recall"].items():
            print(f"- {arm}: recall {cell['recall']:.3f} precision {cell['precision']:.3f} "
                  f"({cell['found']}/{cell['true']} of gold, {cell['predicted']} recorded)")


if __name__ == "__main__":
    main()
