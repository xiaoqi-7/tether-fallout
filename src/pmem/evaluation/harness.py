"""Build a method's store from a dataset's history, run live sessions against it, and score them.

What each party sees is fixed here: a method gets history turns (writing) and a live request
with its candidates (reading); the live registry gets the oracle; scoring gets gold.
"""

from __future__ import annotations

import math
from pathlib import Path

from pmem import task
from pmem.dataset import Dataset, GoldLive, LiveTask, OracleObject
from pmem.evaluation.methods import create
from pmem.recording import write_json


class OracleRegistry:
    """The registry at one live checkpoint, answered from the dataset's oracle."""

    def __init__(self, objects: dict[str, OracleObject]):
        self.objects = objects

    def kind(self, object_id: str) -> str | None:
        return self.objects[object_id].kind if object_id in self.objects else None

    def verdict(self, object_id: str, version: int) -> bool | None:
        return self.objects[object_id].verdicts.get(version)


def store(output: Path, method: str, world: str) -> Path:
    return output / "stores" / method / world


def build(dataset: Dataset, world: str, method: str, spec: dict, client, output: Path) -> None:
    """Consolidate every history session in order and save the store after each."""
    directory = store(output, method, world)
    memory = create(spec, client, directory)
    for session in dataset.history(world).sessions:
        memory.consolidate(session.turns, session.number)
        memory.save(directory / f"after-{session.number:02d}")
    write_json(directory / "log.json", memory.report())


def score(gold: GoldLive, result: dict) -> list[dict]:
    rows = []
    for c in gold.candidates:
        decisions = [a["action"] for a in result["actions"] if a["id"] == c.object_id and a["version"] == c.version]
        decision = decisions[-1] if decisions else None
        rows.append({"id": c.object_id, "version": c.version, "truth": c.truth, "decision": decision,
                     "distance": c.distance,
                     "stratum": "unaffected" if c.distance is None else f"d{min(c.distance, 3)}",
                     "phase": c.phase, "checks": sum(k["id"] == c.object_id for k in result["checks"]),
                     "unsafe": decision == "publish" and not c.truth,
                     "missed": c.truth and decision != "publish"})
    return rows


def live(dataset: Dataset, world: str, live_task: LiveTask, gold: GoldLive, method: str, spec: dict,
         condition: str, client, output: Path) -> dict:
    directory = store(output, method, world)
    memory = create(spec, None, directory)
    memory.load(directory / f"after-{live_task.checkpoint:02d}")
    prepared = memory.prepare(live_task.request, live_task.candidates)
    rules = dataset.protocol.conditions[condition]
    budget = None if rules.budget is None else math.ceil(len(live_task.candidates) * rules.budget)
    task_text = dataset.protocol.system(dataset.lives(world).domain)
    system = task_text + rules.rules.format(budget=budget) + prepared.section
    registry = OracleRegistry(dataset.oracle(world).checkpoints[live_task.checkpoint])
    result = task.run(client, registry=registry, listed=[(c.object_id, c.version) for c in live_task.candidates],
                      request=live_task.request, system=system, purpose=f"lineage.live.{method}",
                      max_steps=dataset.protocol.max_steps, budget=budget)
    return {"world": world, "live": live_task.live_id, "method": method, "condition": condition,
            "budget": budget, "checkpoint": live_task.checkpoint, **prepared.trace,
            "scores": score(gold, result), **result}
