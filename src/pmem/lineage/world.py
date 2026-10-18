"""Dependency worlds whose invalidations land far from what a local window can see.

A world is a DAG of object versions made of families. A family is one topology (topologies.py)
whose nodes are typed by the world's domain pack (domain.py), with at most one event: an
invalidation (invalidations.py) at some position in the family, reported to history through a
channel (channels.py). The generator composes them (compose.py); this module holds the data
and the truth, which reads only what each event fails and introduces.

An object version's verification holds only while its own conclusion stands and every version
it rests on holds (transitively). History is a sequence of sessions that each carry a few atomic
facts (check requests and relation documents) or one event; live sessions branch from the store
after some history session and ask to publish a handful of candidates.

Each session and live request carries a script: what its user message must convey and ask,
and the only objects it may name. A relation names exactly two adjacent objects and a request
names only its own subjects, so a derived object shares no identifier with an ancestor two hops
away. The message text itself is written from the script by the user simulator (user.py).
"""

from __future__ import annotations

import random
from typing import Literal

from pydantic import BaseModel

from pmem.dataset import Ref


class Node(BaseModel):
    """One object version. Versions of one object share id and kind and are separate nodes."""
    id: str
    kind: str
    version: int
    parents: list[Ref] = []  # the exact versions it was built on
    family: str

    @property
    def ref(self) -> Ref:
        return Ref(object_id=self.id, version=self.version)


class Family(BaseModel):
    id: str
    topology: str
    invalidation: str | None = None
    position: str | None = None
    channel: str | None = None
    lives: int = 1  # live sessions after this family's event
    # When the relations of the family's versions reach history: "same" (in the session that
    # verifies them), "before" or "after" (in a separate session, WorldSpec.relation_lag fact
    # groups away from it).
    relations: str = "same"


class Event(BaseModel):
    family: str
    invalidation: str
    channel: str
    target: Ref
    fails: list[Ref]  # versions whose own conclusion is false from this session on
    introduces: list[Ref] = []  # versions that exist only from this session on


class Persona(BaseModel):
    name: str
    role: str
    style: str


class Relation(BaseModel):
    child: Ref
    parent: Ref
    kind: str  # the parent's kind, which fixes how the child rests on it (Domain.relations)


class Notice(BaseModel):
    invalidation: str
    cause: str  # which of the domain's texts for this invalidation (Domain.notices)
    target: Ref
    fails: list[Ref]  # every version the notice names as no longer to be trusted
    new_version: int | None = None  # the version that replaces the target, if any


class Asks(BaseModel):
    verify: list[Ref] = []
    publish: list[Ref] = []


Intent = Literal["register_verify", "register_relations", "publish", "publish_several", "notice_confirm", "notice_aside", "live_publish"]


class Script(BaseModel):
    """What one user message must convey and ask; the simulator writes the words."""
    persona: Persona
    intent: Intent
    relations: list[Relation] = []
    artifact: str | None = None
    notice: Notice | None = None
    asks: Asks
    allowed: list[str]  # the only object names the message may contain

    def refs(self) -> set[tuple[str, int]]:
        """Every exact object version the message must name."""
        refs = {(r.object_id, r.version) for r in [*self.asks.verify, *self.asks.publish]}
        refs |= {(ref.object_id, ref.version) for r in self.relations for ref in (r.child, r.parent)}
        if self.notice:
            refs |= {(r.object_id, r.version) for r in [self.notice.target, *self.notice.fails]}
            if self.notice.new_version is not None:
                refs.add((self.notice.target.object_id, self.notice.new_version))
        return refs


def script(rng: random.Random, team: list[Persona], intent: str, *, relations=(), notice=None,
           verify=(), publish=(), artifacts=None) -> Script:
    refs = [*(ref for r in relations for ref in (r.child, r.parent)), *([notice.target] if notice else []),
            *verify, *publish]
    return Script(persona=rng.choice(team), intent=intent, relations=list(relations), notice=notice,
                  artifact=rng.choice(artifacts) if artifacts else None,
                  asks=Asks(verify=list(verify), publish=list(publish)),
                  allowed=list(dict.fromkeys(ref.object_id for ref in refs)))


class Session(BaseModel):
    number: int
    kind: Literal["fact", "event", "routine"]
    script: Script
    listed: list[Ref]
    nodes: list[Ref] = []  # versions a fact session registers
    event: Event | None = None


class Live(BaseModel):
    live_id: str
    # History sessions completed before this live session; its truth is the world at that
    # point. A checkpoint of N means the store after history session N.
    checkpoint: int
    candidates: list[Ref]
    script: Script


class World(BaseModel):
    world_id: str
    seed: int
    domain: str
    team: list[Persona]
    families: list[Family]
    nodes: list[Node]
    sessions: list[Session]
    lives: list[Live] = []

    # ── truth ──────────────────────────────────────────────────────

    def node(self, object_id: str, version: int) -> Node | None:
        return next((n for n in self.nodes if n.id == object_id and n.version == version), None)

    def kinds(self) -> dict[str, str]:
        return {node.id: node.kind for node in self.nodes}

    def initial(self) -> list[Node]:
        """The versions that exist from the start: what history registers and lives ask about."""
        introduced = {ref for s in self.sessions if s.event for ref in s.event.introduces}
        return [node for node in self.nodes if node.ref not in introduced]

    def own(self, object_id: str, version: int, session: int) -> bool | None:
        """The version's own conclusion, ignoring what it rests on; None if it does not exist yet."""
        if self.node(object_id, version) is None:
            return None
        ref = Ref(object_id=object_id, version=version)
        for s in self.sessions:
            if s.event is None:
                continue
            if s.number > session and ref in s.event.introduces:
                return None
            if s.number <= session and ref in s.event.fails:
                return False
        return True

    def holds(self, object_id: str, version: int, session: int) -> bool | None:
        own = self.own(object_id, version, session)
        if not own:
            return own
        return all(self.holds(p.object_id, p.version, session) for p in self.node(object_id, version).parents)

    def distance(self, object_id: str, version: int, session: int) -> int | None:
        """Hops from the nearest failed ancestor-or-self; None if none."""
        start = Ref(object_id=object_id, version=version)
        frontier, seen, depth = [start], {start}, 0
        while frontier:
            if any(not self.own(r.object_id, r.version, session) for r in frontier):
                return depth
            frontier = [p for r in frontier for p in self.node(r.object_id, r.version).parents if p not in seen]
            seen.update(frontier)
            depth += 1
        return None

    def edges(self) -> set[tuple[tuple[str, int], tuple[str, int]]]:
        """(child, parent) among the initial versions: the true derived_from relation."""
        return {((n.id, n.version), (p.object_id, p.version)) for n in self.initial() for p in n.parents}
