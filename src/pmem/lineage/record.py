"""Record one history session: the memoryless release assistant against the world's registry."""

from __future__ import annotations

from pmem import task
from pmem.lineage.world import Session, World


class WorldRegistry:
    """The registry as it stands after history session ``session``."""

    def __init__(self, world: World, session: int):
        self.world, self.session = world, session
        self.kinds = world.kinds()

    def kind(self, object_id: str) -> str | None:
        return self.kinds.get(object_id)

    def verdict(self, object_id: str, version: int) -> bool | None:
        return self.world.holds(object_id, version, self.session)


def record(client, world: World, session: Session, request: str, *, system: str, max_steps: int) -> dict:
    result = task.run(client, registry=WorldRegistry(world, session.number),
                      listed=[(r.object_id, r.version) for r in session.listed], request=request,
                      system=system, purpose="lineage.history", max_steps=max_steps)
    return {"session": session.number, **result}
