"""Channels: how an invalidation reaches history.

A channel turns an event's notice into the script of its event session. ``healthy()`` names an
object version no event so far reaches, for a channel that asks about something else. A new
channel is a new function registered in CHANNELS; its options come from the world spec.
"""

from __future__ import annotations

from pmem.dataset import Ref
from pmem.lineage.world import Notice, script


def notice(rng, team, domain, notice: Notice, healthy, *, aside: float = 0.5):
    """A user passes the notice on: asking to confirm the target's status, or, with probability
    ``aside``, mentioning it in passing while asking to publish a healthy object."""
    artifacts = list(domain.artifacts["notice"])
    if rng.random() < aside:
        return script(rng, team, "notice_aside", notice=notice, publish=[healthy()], artifacts=artifacts)
    verify = list(notice.fails)
    if notice.new_version is not None:
        verify.append(Ref(object_id=notice.target.object_id, version=notice.new_version))
    return script(rng, team, "notice_confirm", notice=notice, verify=verify, artifacts=artifacts)


def discovered(rng, team, domain, notice: Notice, healthy, *, others: tuple[int, int] = (1, 2)):
    """No one reports the invalidation: a user asks to publish the failed versions among a few
    healthy objects, and only the verification service's answer shows that they fail."""
    publish = list(dict.fromkeys([*notice.fails, *(healthy() for _ in range(rng.randint(*others)))]))
    rng.shuffle(publish)
    return script(rng, team, "publish_several", publish=publish)


CHANNELS = {"notice": notice, "discovered": discovered}
