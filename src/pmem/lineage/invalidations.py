"""Invalidations: what an event does, and where in a family it may land.

A position picks the eligible targets among a family's nodes. An invalidation turns a target,
seen among its family's nodes, into an ``Effect``: the versions whose own conclusion fails, the new versions it brings into
being, and the version a notice announces as the replacement. Truth (World.own) reads only
the failed and introduced versions, so a new invalidation is a new function registered in
INVALIDATIONS plus its notice texts in each domain pack; a new position is a new entry in
POSITIONS.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pmem.dataset import Ref
from pmem.lineage.world import Node


def descendants(nodes: list[Node], ref: Ref) -> set[Ref]:
    found, frontier = set(), {ref}
    while frontier:
        frontier = {n.ref for n in nodes if set(n.parents) & frontier} - found
        found |= frontier
    return found


POSITIONS = {
    "root": lambda nodes: [n for n in nodes if not n.parents],
    # A mid node reaches at least two hops down, so its failure is felt beyond its children.
    "mid": lambda nodes: [n for n in nodes if n.parents and len(descendants(nodes, n.ref)) >= 2],
    "any": lambda nodes: list(nodes),
}


@dataclass
class Effect:
    fails: list[Ref]
    introduces: list[Node] = field(default_factory=list)
    new_version: int | None = None


def revoke(target: Node, nodes: list[Node]) -> Effect:
    return Effect(fails=[target.ref])


def rotation(target: Node, nodes: list[Node]) -> Effect:
    """The target is retired and a version above every existing one, resting on the same
    parents, replaces it."""
    version = max(n.version for n in nodes if n.id == target.id) + 1
    new = target.model_copy(update={"version": version})
    return Effect(fails=[target.ref], introduces=[new], new_version=version)


def range_revoke(target: Node, nodes: list[Node]) -> Effect:
    """Every version of the target's object up to the target fails; later versions stand. With
    one version per object this is a plain revoke."""
    return Effect(fails=sorted((n.ref for n in nodes if n.id == target.id and n.version <= target.version),
                               key=lambda ref: ref.version))


INVALIDATIONS = {"revoke": revoke, "rotation": rotation, "range_revoke": range_revoke}
