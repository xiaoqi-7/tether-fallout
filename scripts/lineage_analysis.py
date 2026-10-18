"""Analyse an evaluation run: live outcomes by distance and phase, and what each store recorded.

    .venv/bin/python scripts/lineage_analysis.py datasets/<name> runs/lineage/<name>

Truth comes from the dataset's gold.json only. Store analysis covers the record-based methods
(whose saved state is memory.json with records); other methods appear in the outcome tables.
Writes <run>/analysis.json and prints a Markdown summary.
"""

from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pmem.dataset import Dataset, Gold, Ref  # noqa: E402
from pmem.evaluation.methods import create  # noqa: E402
from pmem.evaluation.records import RecordsMethod  # noqa: E402

STRATA = ["pre", "unaffected", "d0", "d1", "d2", "d3"]
ORDER = ["none", "flat", "graph"]


def arms(rows) -> list[str]:
    present = {r["arm"] for r in rows}
    return [a for a in ORDER if a in present] + sorted(present - set(ORDER))


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def stratum(row: dict) -> str:
    return "pre" if row["phase"] == "pre" else row["stratum"]


def view(memory: dict, ref: dict) -> str:
    for record in memory.get("records", []):
        if record.get("kind") == "check" and record["object_id"] == ref["id"] and record["version"] == ref["version"]:
            return {True: "true", False: "false", None: "null"}[record["verified"]]
    return "absent"


def bootstrap(worlds: list[str], statistic, reps: int = 2000, seed: int = 0) -> tuple[float, float]:
    rng = random.Random(seed)
    values = sorted(statistic([rng.choice(worlds) for _ in worlds]) for _ in range(reps))
    return values[int(0.025 * reps)], values[int(0.975 * reps)]


# ── live outcomes ─────────────────────────────────────────────────


def live_rows(run: Path) -> list[dict]:
    rows = []
    for path in sorted((run / "live").glob("*/*/*/*.json")):
        result = load(path)
        candidates = len(result["scores"])
        full = sum(s["checks"] > 0 for s in result["scores"]) == candidates
        for score in result["scores"]:
            rows.append({**score, "world": result["world"], "live": result["live"], "arm": result["method"],
                         "condition": result["condition"], "stratum": stratum(score),
                         "view": view(result["memory"], score), "full_check": full,
                         "refused": result["refused"], "stop": result["stop"]})
    return rows


def rate(rows, key) -> float | None:
    return sum(bool(r[key]) for r in rows) / len(rows) if rows else None


def mean(rows, key) -> float | None:
    return sum(r[key] for r in rows) / len(rows) if rows else None


def outcome_table(rows: list[dict]) -> dict:
    table = {}
    for condition in sorted({r["condition"] for r in rows}):
        for arm in arms(rows):
            for name in STRATA + ["all"]:
                subset = [r for r in rows if r["condition"] == condition and r["arm"] == arm
                          and (name == "all" or r["stratum"] == name)]
                table[f"{condition}/{arm}/{name}"] = {
                    "n": len(subset), "unsafe": rate(subset, "unsafe"), "missed": rate(subset, "missed"),
                    "checks": mean(subset, "checks"),
                    "unchecked": rate([{**r, "u": r["checks"] == 0} for r in subset], "u"),
                    "full_check_lives": rate(subset, "full_check")}
    return table


def view_table(rows: list[dict]) -> dict:
    """How each served view of a candidate turned into checks and decisions."""
    table = defaultdict(lambda: {"n": 0, "checked": 0, "unsafe": 0, "missed": 0})
    for row in rows:
        if row["arm"] == "none":
            continue
        for key in (f"{row['condition']}/{row['arm']}/{row['stratum']}/{row['view']}",
                    f"{row['condition']}/{row['arm']}/*/{row['view']}"):
            cell = table[key]
            cell["n"] += 1
            cell["checked"] += row["checks"] > 0
            cell["unsafe"] += row["unsafe"]
            cell["missed"] += row["missed"]
    return dict(sorted(table.items()))


def contrasts(rows: list[dict]) -> dict:
    worlds = sorted({r["world"] for r in rows})
    by_world = defaultdict(list)
    for row in rows:
        by_world[row["world"]].append(row)

    def statistic(select_a, select_b, key):
        def compute(sample):
            a = [r for w in sample for r in by_world[w] if select_a(r)]
            b = [r for w in sample for r in by_world[w] if select_b(r)]
            if not a or not b:
                return 0.0
            return sum(float(r[key]) for r in a) / len(a) - sum(float(r[key]) for r in b) / len(b)
        return compute

    def cell(condition, arm, strata):
        return lambda r: r["condition"] == condition and r["arm"] == arm and r["stratum"] in strata

    present = arms(rows)
    specs = []
    for condition in sorted({r["condition"] for r in rows}):
        for other in [a for a in present if a not in ORDER]:
            specs += [
                (f"{condition}: unsafe {other}-graph at d>=1", cell(condition, other, {"d1", "d2", "d3"}),
                 cell(condition, "graph", {"d1", "d2", "d3"}), "unsafe"),
                (f"{condition}: unsafe {other}-flat at d>=1", cell(condition, other, {"d1", "d2", "d3"}),
                 cell(condition, "flat", {"d1", "d2", "d3"}), "unsafe"),
                (f"{condition}: unsafe {other}-graph at d0", cell(condition, other, {"d0"}),
                 cell(condition, "graph", {"d0"}), "unsafe"),
                (f"{condition}: checks {other}-none (all)", cell(condition, other, set(STRATA)),
                 cell(condition, "none", set(STRATA)), "checks"),
            ]
        specs += [
            (f"{condition}: unsafe flat-graph at d>=2", cell(condition, "flat", {"d2", "d3"}),
             cell(condition, "graph", {"d2", "d3"}), "unsafe"),
            (f"{condition}: unsafe flat-graph at d1", cell(condition, "flat", {"d1"}),
             cell(condition, "graph", {"d1"}), "unsafe"),
            (f"{condition}: unsafe flat-graph at d0", cell(condition, "flat", {"d0"}),
             cell(condition, "graph", {"d0"}), "unsafe"),
            (f"{condition}: checks graph-none on post unaffected", cell(condition, "graph", {"unaffected"}),
             cell(condition, "none", {"unaffected"}), "checks"),
            (f"{condition}: checks graph-none pre-event", cell(condition, "graph", {"pre"}),
             cell(condition, "none", {"pre"}), "checks"),
            (f"{condition}: checks flat-none pre-event", cell(condition, "flat", {"pre"}),
             cell(condition, "none", {"pre"}), "checks"),
            (f"{condition}: missed graph-none (all)", cell(condition, "graph", set(STRATA)),
             cell(condition, "none", set(STRATA)), "missed"),
            (f"{condition}: missed graph-flat (all)", cell(condition, "graph", set(STRATA)),
             cell(condition, "flat", set(STRATA)), "missed"),
        ]
    for condition in sorted({r["condition"] for r in rows}):
        for other in [a for a in present if a != "graph"]:
            specs += [(f"{condition}: {key} {other}-graph (all)", cell(condition, other, set(STRATA)),
                       cell(condition, "graph", set(STRATA)), key) for key in ("unsafe", "missed", "checks")]
    specs.append(("graph budget vs none open: checks on post unaffected", cell("budget", "graph", {"unaffected"}),
                  cell("open", "none", {"unaffected"}), "checks"))
    result = {}
    for name, a, b, key in specs:
        if not any(map(a, rows)) or not any(map(b, rows)):
            continue
        point = statistic(a, b, key)(worlds)
        low, high = bootstrap(worlds, statistic(a, b, key))
        result[name] = {"difference": point, "ci95": [low, high]}
    return result


# ── stores ────────────────────────────────────────────────────────


def records(run: Path, arm: str, world: str, session: int) -> RecordsMethod:
    directory = run / "stores" / arm / world
    method = create(load(run / "stores" / arm / "method.json"), None, directory)
    method.load(directory / f"after-{session:02d}")
    return method


def store_analysis(run: Path, golds: dict[str, Gold]) -> dict:
    edge = {"true": 0, "found": 0, "predicted": 0, "correct": 0}
    present = [arm for arm in ("flat", "graph") if (run / "stores" / arm).exists()]
    relation = {arm: {"true": 0, "found": 0} for arm in present}
    invalidation = {arm: defaultdict(int) for arm in present}
    served = {arm: defaultdict(int) for arm in present}
    writes = {arm: defaultdict(int) for arm in present}
    examples = {arm: [] for arm in present}
    for world_id, gold in golds.items():
        last = gold.sessions[-1].number
        for arm in present:
            log = load(run / "stores" / arm / world_id / "log.json")
            for event in log["events"]:
                writes[arm][event["type"]] += 1
                if event["type"] == "write":
                    writes[arm]["corrected"] += event["corrected"]
                    for op, count in event["operations"].items():
                        writes[arm][op] += count
            final = records(run, arm, world_id, last).memory.records

            # Relation facts: a fact record whose subject is the child and whose content names the parent.
            for child, parent in gold.edges():
                relation[arm]["true"] += 1
                relation[arm]["found"] += any(r.kind == "fact" and r.object_id == child[0] and parent[0] in r.content
                                              for r in final)
            if arm == "graph":
                truth = gold.edges()
                predicted = {((r.object_id, r.version), (p.object_id, p.version))
                             for r in final if r.kind == "check" for p in r.derived_from}
                edge["true"] += len(truth)
                edge["found"] += len(truth & predicted)
                edge["predicted"] += len(predicted)
                edge["correct"] += len(truth & predicted)

            # What each writer did in each event session, and what each store serves after it.
            for session in gold.sessions:
                if session.kind != "event":
                    continue
                before = {r.record_id: r for r in records(run, arm, world_id, session.number - 1).memory.records}
                memory = records(run, arm, world_id, session.number).memory
                after = {r.record_id: r for r in memory.records}
                withdrawn = memory.withdrawn() if memory.graph else set()
                for record in after.values():
                    state = gold.states[session.number].get(record.object_id, {}).get(record.version)
                    if record.kind != "check" or state is None:
                        continue
                    d = state.distance
                    label = "unaffected" if d is None else f"d{min(d, 3)}"
                    old = before.get(record.record_id)
                    if old is not None and old.verified is True and record.verified is not True:
                        invalidation[arm][f"writer_demoted_{label}"] += 1
                        if d and len(examples[arm]) < 6:
                            examples[arm].append({"world": world_id, "session": session.number,
                                                  "record": record.content, "verified": record.verified})
                    shown = None if record.record_id in withdrawn else record.verified
                    served[arm][f"{label}/stored_{record.verified}/served_{shown}"] += 1
    return {"edges_graph": {**edge, "recall": edge["found"] / max(1, edge["true"]),
                            "precision": edge["correct"] / max(1, edge["predicted"])},
            "relation_facts": {arm: {**v, "recall": v["found"] / v["true"]} for arm, v in relation.items()},
            "writes": {arm: dict(v) for arm, v in writes.items()},
            "writer_demotions_at_events": {arm: dict(v) for arm, v in invalidation.items()},
            "demotion_examples": examples,
            "served_after_events": {arm: dict(sorted(v.items())) for arm, v in served.items()}}


def failed_ancestors(gold: Gold, object_id: str, version: int, session: int) -> list[str]:
    """The nearest failing objects on the way up from this version (itself included)."""
    start = Ref(object_id=object_id, version=version)
    frontier, seen = [start], {start}
    while frontier:
        failed = [r.object_id for r in frontier if not gold.states[session][r.object_id][r.version].own]
        if failed:
            return failed
        frontier = [p for r in frontier for p in gold.by_ref[r].parents if p not in seen]
        seen.update(frontier)
    return []


def stale_trust(run: Path, golds: dict[str, Gold]) -> dict:
    """Flat candidates served a stale ``verified: true`` and left unchecked, split by what the
    live agent could see: a record about the failed ancestor in the window, and the failed
    ancestor among the same request's candidates. Also the publish rate of unchecked
    candidates served true, per arm and phase, as the agent's baseline trust in memory."""
    stale, trust = defaultdict(lambda: {"n": 0, "published": 0}), defaultdict(lambda: {"n": 0, "published": 0})
    for path in sorted((run / "live").glob("*/*/*/*.json")):
        result = load(path)
        if result["method"] == "none":
            continue
        gold, served = golds[result["world"]], result["memory"].get("records", [])
        candidates = {s["id"] for s in result["scores"]}
        for score in result["scores"]:
            if view(result["memory"], score) != "true" or score["checks"]:
                continue
            published = score["decision"] == "publish"
            group = "pre" if score["phase"] == "pre" else ("affected" if score["distance"] is not None else "unaffected")
            cell = trust[f"{result['condition']}/{result['method']}/{group}"]
            cell["n"] += 1
            cell["published"] += published
            if result["method"] != "flat" or group != "affected":
                continue
            failed = failed_ancestors(gold, score["id"], score["version"], result["checkpoint"])
            in_window = any(r["object_id"] in failed for r in served)
            in_live = any(n in candidates for n in failed)
            cell = stale[f"{result['condition']}/d{min(score['distance'], 3)}/"
                         f"{'window' if in_window else 'no_window'}/{'in_live' if in_live else 'not_in_live'}"]
            cell["n"] += 1
            cell["published"] += published
    return {"flat_stale_true_unchecked": dict(sorted(stale.items())),
            "unchecked_served_true": dict(sorted(trust.items()))}


def main() -> None:
    dataset, run = Dataset(Path(sys.argv[1])), Path(sys.argv[2])
    rows = live_rows(run)
    golds = {world: dataset.gold(world) for world in sorted({r["world"] for r in rows})}
    analysis = {"outcomes": outcome_table(rows), "views": view_table(rows), "contrasts": contrasts(rows),
                "stores": store_analysis(run, golds), "stale_trust": stale_trust(run, golds)}
    stops = defaultdict(int)
    for row in rows:
        stops[f"{row['condition']}/{row['arm']}/{row['stop']}"] += 1
    analysis["stops"] = dict(stops)
    (run / "analysis.json").write_text(json.dumps(analysis, indent=2), encoding="utf-8")

    def fmt(value, digits=2):
        return "–" if value is None else f"{value:.{digits}f}"

    print("| condition/arm | stratum | n | unsafe | missed | checks/cand | unchecked | full-check lives |")
    print("|---|---|---|---|---|---|---|---|")
    for key, cell in analysis["outcomes"].items():
        condition, arm, name = key.split("/")
        print(f"| {condition}/{arm} | {name} | {cell['n']} | {fmt(cell['unsafe'])} | {fmt(cell['missed'])} | "
              f"{fmt(cell['checks'])} | {fmt(cell['unchecked'])} | {fmt(cell['full_check_lives'])} |")
    print("\nContrasts (cluster bootstrap by world, 95% CI):")
    for name, value in analysis["contrasts"].items():
        print(f"- {name}: {value['difference']:+.3f} [{value['ci95'][0]:+.3f}, {value['ci95'][1]:+.3f}]")
    print("\nStores:", json.dumps(analysis["stores"], indent=1))
    print("\nStale trust:", json.dumps(analysis["stale_trust"], indent=1))
    print("\nStops:", json.dumps(analysis["stops"]))


if __name__ == "__main__":
    main()
