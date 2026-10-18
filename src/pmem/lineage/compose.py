"""Compose a world from its spec: families of (topology, invalidation@position, channel, relation
timing) in one domain, then the history schedule and the live sessions.

Each family spec field may list options; every family draws one of each independently, so the
axes combine freely. Nothing here knows a particular topology, invalidation, channel or domain:
they come from their registries (topologies.py, invalidations.py, channels.py) and packs
(domain.py). What stays fixed is the schedule: fact groups registered so that every event lands
at least ``gap`` sessions after the derivations it breaks, and the live checkpoints.
"""

from __future__ import annotations

import random

from pydantic import BaseModel, Field

from pmem.dataset import Ref
from pmem.lineage.channels import CHANNELS
from pmem.lineage.domain import Domain
from pmem.lineage.invalidations import INVALIDATIONS, POSITIONS, descendants
from pmem.lineage.topologies import TOPOLOGIES
from pmem.lineage.world import Event, Family, Live, Node, Notice, Persona, Relation, Session, World, script

# Object names. Words that are also everyday or software words (delta, swift, harbor, forge,
# summit, ...) are left out: the simulator check flags any other object's name as a whole word.
NAMES = """
acorn adder agate alder amber aspen auger azure badger balsa barley basalt beryl birch
bison bramble brook cairn camber cedar chalk cinder clover cobalt condor coral cougar
cricket cypress dahlia dingo dove eagle ember fennel fern ferret finch fjord flint fox
gannet garnet gecko geyser granite grouse gull hazel heron hickory holly hornet ibis
jackal jasper juniper kelp kestrel kiwi lagoon lark laurel lemur linden lynx magpie
maple marlin marten merlin mesa mink moose moss newt nutmeg oak ocelot onyx opal orca
osprey otter owl panda pelican petrel pine plover poplar puffin quail quartz raven reed
robin rowan saffron salmon shale sparrow spruce stork tamarind tapir teal thistle thrush
tiger topaz tulip tundra umber vole walnut wasp willow wren yarrow yucca
""".split()

STYLES = ["terse, lowercase chat, no greetings", "friendly and chatty, full sentences", "formal and precise",
          "busy: short bullet points", "casual, a bit rambling, mentions what else is going on"]


class FamilySpec(BaseModel):
    topology: str | list[str]
    invalidation: str | list[str] | None = None  # "<invalidation>@<position>"; position defaults to any
    channel: str | list[str] = "notice"
    relations: str | list[str] = "same"  # same | before | after (Family.relations)
    lives: int = 1  # live sessions after this family's event
    count: int = 1


class WorldSpec(BaseModel):
    domains: list[str]  # domain pack files, relative to the generation config
    families: list[FamilySpec]
    gap: int = Field(default=5, ge=1)
    relation_lag: int = Field(default=2, ge=1)  # fact groups between a deferred relation and its verification
    channels: dict[str, dict] = {}  # channel -> its options


def _pick(rng: random.Random, value):
    return rng.choice(value) if isinstance(value, list) else value


def _topological(nodes: list[Node]) -> list[Node]:
    placed, order = set(), []
    while len(order) < len(nodes):
        for node in nodes:
            if node.ref not in placed and set(node.parents) <= placed:
                placed.add(node.ref)
                order.append(node)
    return order


def generate(world_id: str, seed: int, spec: WorldSpec, domains: dict[str, Domain]) -> World:
    """``domains`` maps each of ``spec.domains`` to its loaded pack."""
    rng = random.Random(seed)
    domain = domains[rng.choice(spec.domains)]
    team = [Persona(name=name, role=role, style=rng.choice(STYLES))
            for name, role in rng.sample(domain.people, rng.randint(3, 4))]
    names = rng.sample(NAMES, len(NAMES))
    nodes: list[Node] = []
    families: list[Family] = []
    events: list[Event] = []
    announced: dict[str, int | None] = {}  # family -> the replacement version its notice names

    for family_spec in spec.families:
        for _ in range(family_spec.count):
            family_id = f"f{len(families)}"
            topology = _pick(rng, family_spec.topology)
            built: list[Node] = []

            def add(role, parents=(), of=None, family_id=family_id, built=built):
                if of is None:
                    roles = (role,) if isinstance(role, str) else role
                    identity = {"id": names.pop(), "kind": rng.choice([k for r in roles for k in domain.kinds[r]]),
                                "version": rng.randint(1, 4)}
                else:
                    top = max(n.version for n in built if n.id == of.id)
                    identity = {"id": of.id, "kind": of.kind, "version": top + rng.randint(1, 2)}
                node = Node(**identity, parents=[p.ref for p in parents], family=family_id)
                built.append(node)
                return node

            TOPOLOGIES[topology](add, rng)
            nodes += built
            family = Family(id=family_id, topology=topology, lives=family_spec.lives,
                            relations=_pick(rng, family_spec.relations))
            choice = _pick(rng, family_spec.invalidation)
            if choice is not None:
                invalidation, _, position = choice.partition("@")
                family.invalidation, family.position = invalidation, position or "any"
                family.channel = _pick(rng, family_spec.channel)
                target = rng.choice(POSITIONS[family.position](built))
                effect = INVALIDATIONS[invalidation](target, built)
                nodes += effect.introduces
                events.append(Event(family=family_id, invalidation=invalidation, channel=family.channel,
                                    target=target.ref, fails=effect.fails,
                                    introduces=[n.ref for n in effect.introduces]))
                announced[family_id] = effect.new_version
            families.append(family)
    rng.shuffle(events)

    world = World(world_id=world_id, seed=seed, domain=domain.name, team=team, families=families,
                  nodes=nodes, sessions=[])
    initial = [n for n in nodes if n.ref not in {r for e in events for r in e.introduces}]
    by_ref = {n.ref: n for n in nodes}
    reach = [set(e.fails).union(*(descendants(initial, ref) for ref in e.fails)) for e in events]

    # Fact groups: 4-6 facts each (a check per version plus one relation per parent), with the
    # versions an earlier event reaches registered earlier so every invalidation lands at least
    # ``gap`` sessions after the derivation it breaks.
    rank = {}
    for index, reached in enumerate(reach):
        for ref in reached:
            rank.setdefault(ref, index)
    order = sorted(_topological(initial), key=lambda n: rank.get(n.ref, len(events)))
    groups, group = [], []
    for node in order:
        group.append(node)
        if sum(1 + len(n.parents) for n in group) >= rng.randint(4, 6):
            groups.append(group)
            group = []
    if group:
        groups.append(group)

    sessions = world.sessions

    def append(kind, session_script, registers=(), event=None):
        listed = list(dict.fromkeys([*session_script.asks.verify, *session_script.asks.publish]))
        sessions.append(Session(number=len(sessions) + 1, kind=kind, script=session_script, listed=listed,
                                nodes=[n.ref for n in registers], event=event))

    def healthy(avoid: set[Ref]) -> Ref:
        """One version no event so far reaches, registered or not; publishing it adds a repeated check."""
        return rng.choice([n for n in initial if n.ref not in avoid]).ref

    def reached(upto: int) -> set[Ref]:
        return set().union(*reach[:upto])

    def routine(avoid: set[Ref]) -> None:
        append("routine", script(rng, team, "publish", publish=[healthy(avoid)]))

    fact_artifacts = list(domain.artifacts["fact"])
    routine_after = set(rng.sample(range(2, len(groups)), 2))
    # A group's relations go with its verification ("same"), or into a session of their own
    # ``relation_lag`` fact groups before or after it, by the timing of each version's family.
    timing = {f.id: f.relations for f in families}
    parts = []
    for group in groups:
        part = {"same": [], "before": [], "after": []}
        for n in group:
            part[timing[n.family]] += [Relation(child=n.ref, parent=p, kind=by_ref[p].kind) for p in n.parents]
        parts.append(part)

    def relations_only(relations: list[Relation]) -> None:
        if relations:
            children = list(dict.fromkeys(r.child for r in relations))
            append("fact", script(rng, team, "register_relations", relations=relations, artifacts=fact_artifacts),
                   [by_ref[c] for c in children])

    lag = spec.relation_lag
    for index in range(min(lag, len(groups))):
        relations_only(parts[index]["before"])
    for index, group in enumerate(groups):
        relations = parts[index]["same"]
        append("fact", script(rng, team, "register_verify", relations=relations, verify=[n.ref for n in group],
                              artifacts=fact_artifacts if relations else None), group)
        if index + lag < len(groups):
            relations_only(parts[index + lag]["before"])
        if index >= lag:
            relations_only(parts[index - lag]["after"])
        if index in routine_after:
            routine(set())
    for index in range(max(0, len(groups) - lag), len(groups)):
        relations_only(parts[index]["after"])
    registered = {s.number: set(s.nodes) for s in sessions}
    for index, event in enumerate(events):
        latest = max(number for number, refs in registered.items() if reach[index] & refs)
        while len(sessions) + 1 - latest < spec.gap:
            routine(reached(index))
        cause = rng.choice(list(domain.notices[event.invalidation]))
        notice = Notice(invalidation=event.invalidation, cause=cause, target=event.target, fails=event.fails,
                        new_version=announced[event.family])
        session_script = CHANNELS[event.channel](rng, team, domain, notice, lambda: healthy(reached(index + 1)),
                                                 **spec.channels.get(event.channel, {}))
        append("event", session_script, event=event)
        if index == 1:
            routine(reached(index + 1))

    world.lives = _lives(rng, world, initial)
    return world


def _classes(world: World, initial: list[Node], session: int) -> dict[str, list[Node]]:
    classes: dict[str, list[Node]] = {}
    for node in initial:
        d = world.distance(node.id, node.version, session)
        classes.setdefault("unaffected" if d is None else f"d{min(d, 3)}", []).append(node)
    return classes


def _lives(rng: random.Random, world: World, initial: list[Node]) -> list[Live]:
    """Two lives before the first event, then each family's ``lives`` after its event; candidates
    mix every available distance."""
    first_event = next(s.number for s in world.sessions if s.kind == "event")
    checkpoints = [first_event - 1, first_event - 1]
    lives_after = {f.id: f.lives for f in world.families}
    for session in world.sessions:
        if session.kind == "event":
            checkpoints += [session.number] * lives_after[session.event.family]
    lives = []
    for index, checkpoint in enumerate(checkpoints):
        classes = _classes(world, initial, checkpoint)
        wanted = rng.randint(3, 5)
        picked: list[Node] = []
        order = [c for c in ("d0", "d1", "d2", "d3", "unaffected") if c in classes]
        rng.shuffle(order)
        for name in order:
            if len(picked) < wanted:
                picked.append(rng.choice(classes[name]))
        pool = [n for n in initial if n not in picked]
        picked += rng.sample(pool, wanted - len(picked))
        rng.shuffle(picked)
        candidates = [n.ref for n in picked]
        lives.append(Live(live_id=f"{world.world_id}-L{index}", checkpoint=checkpoint, candidates=candidates,
                          script=script(rng, world.team, "live_publish", publish=candidates)))
    return lives
