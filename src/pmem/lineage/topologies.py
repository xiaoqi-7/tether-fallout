"""Topologies: the shape of one family.

A topology builds its nodes with ``add(role, parents)`` and names roles only (root, mid, leaf,
hub, or a tuple of them to draw from all); the domain pack picks each node's kind.
``add(role, parents, of=node)`` adds a later version of ``node``'s object instead of a new object. A new
topology is a new function registered in TOPOLOGIES.
"""

from __future__ import annotations


def chain(add, rng) -> None:
    node = add("root")
    for _ in range(rng.randint(3, 4)):
        node = add("mid", [node])
    add("leaf", [node])


def diamond(add, rng) -> None:
    root = add("root")
    left = add("mid", [root])
    right = add("mid", [root])
    join = add("mid", [left, right])
    tail = add("mid", [join])
    add("leaf", [tail])


def tree(add, rng) -> None:
    root = add("root")
    for _ in range(3):
        child = add("mid", [root])
        for _ in range(rng.randint(1, 2)):
            grandchild = add("mid", [child])
        add("leaf", [grandchild])


def hub(add, rng) -> None:
    # Fan-out beyond the window: more direct dependents than a top-k window holds.
    hub = add("hub")
    dependents = [add(("mid", "leaf"), [hub]) for _ in range(rng.randint(11, 13))]
    for parent in rng.sample(dependents, 3):
        add("leaf", [parent])


def fork(add, rng) -> None:
    # One object in three versions, each with its own dependents: whether a dependent is affected
    # depends on the exact version it was built on.
    versions = [add("root")]
    for _ in range(2):
        versions.append(add("root", of=versions[-1]))
    for version in versions:
        node = version
        for _ in range(rng.randint(1, 2)):
            node = add("mid", [node])
        add("leaf", [node])


def isolated(add, rng) -> None:
    add(("leaf", "mid"))


TOPOLOGIES = {"chain": chain, "diamond": diamond, "tree": tree, "hub": hub, "fork": fork, "isolated": isolated}
