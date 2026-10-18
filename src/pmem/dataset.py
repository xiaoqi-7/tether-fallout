"""The lineage dataset: the only thing the generator hands to evaluation.

    manifest.json              who made it: generator revision, recording model and prompt
    protocol.json              the task: tools, live task prompt, conditions, step limit
    worlds/<w>/history.json    recorded sessions, the only input to a memory method's writer
    worlds/<w>/lives.json      live requests and their candidates
    worlds/<w>/oracle.json     every object's verdicts at each live checkpoint (live registry only)
    worlds/<w>/gold.json       world structure, session labels and candidate truth (scoring only)

Evaluation keeps the three audiences apart by what it passes where, not by checks here.
"""

from __future__ import annotations

import json
from functools import cached_property
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from pmem.transcript import ReplayTurn


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Ref(Model):
    model_config = ConfigDict(extra="forbid", frozen=True)
    object_id: str
    version: int


class Candidate(Ref):
    kind: str


class Condition(Model):
    rules: str = ""  # may contain {budget}
    budget: float | None = None  # item_check calls allowed per candidate, rounded up


class TaskProtocol(Model):
    # the live system prompt before the condition's rules and the method's memory section; one per
    # domain (Lives.domain) when the dataset spans several
    task: str | dict[str, str]
    conditions: dict[str, Condition]
    max_steps: int
    tools: list[dict]

    def system(self, domain: str | None) -> str:
        return self.task if isinstance(self.task, str) else self.task[domain]


class Manifest(Model):
    name: str
    worlds: list[str]
    seed: int
    model: str
    history_system: str | dict[str, str]  # one per domain, as TaskProtocol.task
    generator: dict
    simulator: dict | None = None  # model, prompts and settings of the user simulator


class HistorySession(Model):
    number: int
    request: str
    turns: list[ReplayTurn]
    stop: str


class History(Model):
    world: str
    sessions: list[HistorySession]


class LiveTask(Model):
    live_id: str
    checkpoint: int  # history sessions completed before this live session
    request: str
    candidates: list[Candidate]


class Lives(Model):
    world: str
    domain: str | None = None  # picks the world's task text (TaskProtocol.system)
    lives: list[LiveTask]


class OracleObject(Model):
    kind: str
    verdicts: dict[int, bool]


class Oracle(Model):
    world: str
    checkpoints: dict[int, dict[str, OracleObject]]


class GoldNode(Model):
    id: str
    kind: str
    version: int
    parents: list[Ref]  # the exact versions it was built on
    family: str


class GoldSession(Model):
    number: int
    kind: Literal["fact", "event", "routine"]
    nodes: list[Ref]  # versions a fact session registers
    event: dict | None = None  # lineage.world.Event: family, invalidation, channel, target, fails, introduces
    script: dict | None = None  # what the user message had to convey (lineage.world.Script)
    brief: str | None = None  # the script as the user simulator saw it


class State(Model):
    own: bool  # the object's own conclusion at its bound version, ignoring what it rests on
    distance: int | None  # hops to the nearest failed ancestor-or-self; None if none


class Scored(Ref):
    truth: bool
    distance: int | None
    phase: Literal["pre", "post"]


class GoldLive(Model):
    live_id: str
    candidates: list[Scored]
    script: dict | None = None
    brief: str | None = None


class Gold(Model):
    world: str
    domain: str | None = None
    families: list[dict] = []  # lineage.world.Family
    nodes: list[GoldNode]  # the versions that exist from the start
    sessions: list[GoldSession]
    lives: list[GoldLive]
    # after each history session (0 = before any): object -> version -> state, for every version
    # that exists by then
    states: dict[int, dict[str, dict[int, State]]]

    @model_validator(mode="before")
    @classmethod
    def _upgrade(cls, data: dict) -> dict:
        """Gold written before families: one bound version per object, parents by id."""
        if "motif" not in (data["nodes"] or [{}])[0]:
            return data
        version = {n["id"]: n["version"] for n in data["nodes"]}
        ref = lambda i: {"object_id": i, "version": version[i]}  # noqa: E731
        return {**data,
                "nodes": [{"id": n["id"], "kind": n["kind"], "version": n["version"], "family": n["motif"],
                           "parents": [ref(p) for p in n["parents"]]} for n in data["nodes"]],
                "sessions": [{**s, "nodes": [ref(i) for i in s["nodes"]]} for s in data["sessions"]],
                "states": {n: {i: {version[i]: state} for i, state in states.items()}
                           for n, states in data["states"].items()}}

    @cached_property
    def by_ref(self) -> dict[Ref, GoldNode]:
        return {Ref(object_id=node.id, version=node.version): node for node in self.nodes}

    def edges(self) -> set[tuple[tuple[str, int], tuple[str, int]]]:
        """(child, parent) at exact versions: the true derived_from relation."""
        return {((n.id, n.version), (p.object_id, p.version)) for n in self.nodes for p in n.parents}


class Dataset:
    def __init__(self, directory: Path):
        self.directory = directory
        self.manifest = Manifest.model_validate(_load(directory / "manifest.json"))
        self.protocol = TaskProtocol.model_validate(_load(directory / "protocol.json"))

    def _world(self, world: str, name: str) -> dict:
        return _load(self.directory / "worlds" / world / f"{name}.json")

    def history(self, world: str) -> History:
        return History.model_validate(self._world(world, "history"))

    def lives(self, world: str) -> Lives:
        return Lives.model_validate(self._world(world, "lives"))

    def oracle(self, world: str) -> Oracle:
        return Oracle.model_validate(self._world(world, "oracle"))

    def gold(self, world: str) -> Gold:
        return Gold.model_validate(self._world(world, "gold"))


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
