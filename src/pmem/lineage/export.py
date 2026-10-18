"""Export generated worlds and their recorded history as a dataset directory (pmem.dataset)."""

from __future__ import annotations

from pathlib import Path

from pmem.dataset import (Candidate, Gold, GoldLive, GoldNode, GoldSession, History, HistorySession,
                          LiveTask, Lives, Manifest, Oracle, OracleObject, Scored, State, TaskProtocol)
from pmem.lineage.world import World
from pmem.recording import write_json


def oracle(world: World) -> Oracle:
    checkpoints = {}
    for checkpoint in sorted({live.checkpoint for live in world.lives}):
        objects = {}
        for node in world.nodes:
            verdict = world.holds(node.id, node.version, checkpoint)
            entry = objects.setdefault(node.id, OracleObject(kind=node.kind, verdicts={}))
            if verdict is not None:
                entry.verdicts[node.version] = verdict
        checkpoints[checkpoint] = objects
    return Oracle(world=world.world_id, checkpoints=checkpoints)


def gold(world: World, briefs: dict | None = None) -> Gold:
    """``briefs`` maps session numbers and live ids to what the user simulator was shown."""
    briefs = briefs or {}
    first_event = next(s.number for s in world.sessions if s.kind == "event")
    lives = [GoldLive(live_id=live.live_id, script=live.script.model_dump(mode="json"),
                      brief=briefs.get(live.live_id), candidates=[
        Scored(object_id=r.object_id, version=r.version,
               truth=world.holds(r.object_id, r.version, live.checkpoint),
               distance=world.distance(r.object_id, r.version, live.checkpoint),
               phase="pre" if live.checkpoint < first_event else "post") for r in live.candidates])
        for live in world.lives]
    states = {}
    for number in range(world.sessions[-1].number + 1):
        states[number] = {}
        for node in world.nodes:
            own = world.own(node.id, node.version, number)
            if own is not None:
                states[number].setdefault(node.id, {})[node.version] = State(
                    own=own, distance=world.distance(node.id, node.version, number))
    return Gold(world=world.world_id, domain=world.domain, families=[f.model_dump() for f in world.families],
                nodes=[GoldNode.model_validate(node.model_dump()) for node in world.initial()],
                sessions=[GoldSession(number=s.number, kind=s.kind, nodes=s.nodes,
                                      event=s.event.model_dump() if s.event else None,
                                      script=s.script.model_dump(mode="json"), brief=briefs.get(s.number))
                          for s in world.sessions],
                lives=lives, states=states)


def export_world(directory: Path, world: World, recorded: list[dict], users: dict) -> None:
    """``recorded`` holds the history session results in session order; ``users`` maps session
    numbers and live ids to the user simulator's result (lineage.user.simulate)."""
    kinds = world.kinds()
    target = directory / "worlds" / world.world_id
    history = History(world=world.world_id, sessions=[
        HistorySession(number=r["session"], request=r["turns"][0]["content"], turns=r["turns"], stop=r["stop"])
        for r in recorded])
    lives = Lives(world=world.world_id, domain=world.domain, lives=[
        LiveTask(live_id=live.live_id, checkpoint=live.checkpoint, request=users[live.live_id]["message"],
                 candidates=[Candidate(object_id=r.object_id, version=r.version, kind=kinds[r.object_id])
                             for r in live.candidates]) for live in world.lives])
    for name, model in (("history", history), ("lives", lives), ("oracle", oracle(world)),
                        ("gold", gold(world, {key: user["brief"] for key, user in users.items()}))):
        write_json(target / f"{name}.json", model.model_dump(mode="json"))


def export_meta(directory: Path, manifest: Manifest, protocol: TaskProtocol) -> None:
    write_json(directory / "manifest.json", manifest.model_dump(mode="json"))
    write_json(directory / "protocol.json", protocol.model_dump(mode="json"))
