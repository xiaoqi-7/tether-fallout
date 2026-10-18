"""The memoryless baseline: it writes nothing and serves an empty record list."""

from __future__ import annotations

import json

from pmem.evaluation.methods import Prepared

EMPTY = {"records": []}


class Empty:
    def __init__(self, intro: str):
        self.intro = intro

    def consolidate(self, turns, session: int) -> None:
        pass

    def save(self, directory) -> None:
        pass

    def load(self, directory) -> None:
        pass

    def prepare(self, request: str, candidates) -> Prepared:
        return Prepared(section=f"\n\n{self.intro}\nmemory = {json.dumps(EMPTY)}",
                        trace={"memory": EMPTY, "window": None})

    def report(self) -> dict:
        return {}


def create(client, *, options: dict, workdir) -> Empty:
    return Empty(options["intro"])
