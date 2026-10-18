"""Where Tether's remaining unsafe publications come from: each one classified by what the store
held at the live's checkpoint.

    .venv/bin/python scripts/residual_errors.py datasets/<name> runs/lineage/<name> <out.csv> [arm] [condition]

withdrawn_published  memory served the candidate as withdrawn or failing; the agent published it
target_not_demoted   d=0: the writer never demoted the candidate's own passing check, split by how
                     the failure reached the session (notice_aside: mentioned in passing while
                     asking for something else; notice_confirm: asked to confirm; discovered: the
                     agent's own check)
candidate_unrecorded the store holds no check of the candidate at all; the agent published it
                     without checking
record_not_served    the store holds a check of it that is not passing, but the window showed none
                     of it, or another passing record
edge_missing         d>=1: the path of edges up to the nearest failed ancestor is incomplete (the
                     family's relation timing: same, before or after its verdict); also_unrecorded
                     when that ancestor's failure is not in the store either
ancestor_unrecorded  d>=1: the path is complete, but the ancestor's failure is not in the store
other                none of the above
"""

from __future__ import annotations

import csv
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from lineage_analysis import load, records  # noqa: E402
from pmem.dataset import Dataset, Ref  # noqa: E402


def bare(object_id: str) -> str:
    """A writer may prefix an object's kind ("kit tiger"); the dataset names it "tiger"."""
    return object_id.split()[-1].lower()


def served_view(memory: dict, ref: Ref) -> str:
    for record in memory.get("records", []):
        if (record.get("kind") == "check" and bare(record["object_id"]) == ref.object_id
                and record["version"] == ref.version):
            return {True: "true", False: "false", None: "null"}[record["verified"]]
    return "absent"


def failed_refs(gold, ref: Ref, session: int) -> list[Ref]:
    """The nearest failing versions on the way up from this one (itself included)."""
    frontier, seen = [ref], {ref}
    while frontier:
        failed = [r for r in frontier if not gold.states[session][r.object_id][r.version].own]
        if failed:
            return failed
        frontier = [p for r in frontier for p in gold.by_ref[r].parents if p not in seen]
        seen.update(frontier)
    return []


def failing_event(gold, ref: Ref, session: int):
    events = [s for s in gold.sessions if s.kind == "event" and s.number <= session
              and any((f["object_id"], f["version"]) == (ref.object_id, ref.version) for f in s.event["fails"])]
    return events[-1] if events else None


def how(event) -> str:
    if event is None:
        return "unknown"
    return event.event["channel"] if event.event["channel"] != "notice" else event.script["intent"]


def main() -> None:
    dataset, run, out = Dataset(Path(sys.argv[1])), Path(sys.argv[2]), Path(sys.argv[3])
    arm = sys.argv[4] if len(sys.argv) > 4 else "graph"
    condition = sys.argv[5] if len(sys.argv) > 5 else "reuse"

    @lru_cache(maxsize=64)
    def store(world: str, session: int):
        return records(run, arm, world, session).memory.records

    rows = []
    for path in sorted((run / "live" / condition).glob(f"*/*/{arm}.json")):
        result = load(path)
        gold, checkpoint = dataset.gold(result["world"]), result["checkpoint"]
        for score in result["scores"]:
            if not score["unsafe"]:
                continue
            ref = Ref(object_id=score["id"], version=score["version"])
            checks = [r for r in store(result["world"], checkpoint) if r.kind == "check"]
            def demoted(r: Ref) -> bool:
                return any(bare(c.object_id) == r.object_id and c.version == r.version and c.verified is not True
                           for c in checks)
            served, detail, example, both = served_view(result["memory"], ref), "", "", False
            own = [c for c in checks if (bare(c.object_id), c.version) == (ref.object_id, ref.version)]
            if served in ("null", "false"):
                cause = "withdrawn_published"
            elif not own:
                cause = "candidate_unrecorded"
            elif demoted(ref):
                cause = "record_not_served"
            elif score["distance"] == 0:
                event = failing_event(gold, ref, checkpoint)
                cause, detail = "target_not_demoted", how(event)
                example = f"session {event.number}" if event else ""
            else:
                ancestors = failed_refs(gold, ref, checkpoint)
                parents = {}
                for c in checks:
                    parents.setdefault((bare(c.object_id), c.version), set()).update(
                        (bare(p.object_id), p.version) for p in c.derived_from)
                frontier, seen = [(ref.object_id, ref.version)], set()
                while frontier:
                    node = frontier.pop()
                    if node not in seen:
                        seen.add(node)
                        frontier += parents.get(node, ())
                reached = any((a.object_id, a.version) in seen for a in ancestors)
                unrecorded = [a for a in ancestors if not demoted(a)]
                both = not reached and bool(unrecorded)
                if not reached:  # nothing recorded upstream could reach it
                    cause = "edge_missing"
                    detail = next(f for f in gold.families if f["id"] == gold.by_ref[ref].family).get("relations") or "same"
                    example = f"{ancestors[0].object_id} v{ancestors[0].version}"
                elif unrecorded:
                    event = failing_event(gold, unrecorded[0], checkpoint)
                    cause, detail = "ancestor_unrecorded", how(event)
                    example = f"{unrecorded[0].object_id} v{unrecorded[0].version}, session {event.number if event else '?'}"
                else:
                    cause = "other"
            rows.append({"world": result["world"], "live": result["live"], "candidate": f"{ref.object_id} v{ref.version}",
                         "distance": score["distance"], "checkpoint": checkpoint, "served": served,
                         "cause": cause, "detail": detail, "also_unrecorded": both, "example": example})
    with out.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]) if rows else ["cause"])
        writer.writeheader()
        writer.writerows(rows)
    counts = Counter((r["cause"], r["detail"] + (" +unrecorded" if r["also_unrecorded"] else ""),
                      "d0" if r["distance"] == 0 else "d>=1") for r in rows)
    print(f"{run.name} {arm}/{condition}: {len(rows)} unsafe")
    for key, n in sorted(counts.items()):
        print(f"  {key[2]:5s} {key[0]:20s} {key[1]:16s} {n}")


if __name__ == "__main__":
    main()
