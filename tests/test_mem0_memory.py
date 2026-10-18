"""Mem0 method with scripted model responses: writing, save/load and the anchored window."""

import json

import pytest

from pmem.dataset import Candidate
from pmem.evaluation.mem0_memory import Mem0Method
from pmem.transcript import ReplayTurn, ToolCall

pytestmark = pytest.mark.external_memory

OPTIONS = dict(intro="memory holds records.", top_k=3, anchor_quota=1, embedding_model="BAAI/bge-small-en-v1.5",
               embedding_dims=384, cache_dir=".pmem/embeddings")


class Scripted:
    def __init__(self, facts):
        self.facts, self.purposes = iter(facts), []

    def complete(self, messages, *, purpose):
        self.purposes.append(purpose)
        if purpose == "mem0.extract":
            self.last = next(self.facts)
            return json.dumps({"facts": self.last})
        return json.dumps({"memory": [{"id": str(i), "text": f, "event": "ADD"} for i, f in enumerate(self.last)]})


def session(text):
    call = ToolCall(call_id="c", name="item_check", arguments={"item_id": "x"})
    return [ReplayTurn(turn_id="u", role="user", content=text),
            ReplayTurn(turn_id="a", role="assistant", tool_calls=(call,)),
            ReplayTurn(turn_id="t", role="tool", content="{}", tool_call_id="c", name="item_check", status="success"),
            ReplayTurn(turn_id="d", role="assistant", content="Done.")]


def test_write_save_load_window(tmp_path):
    facts = [["Service gull v3 is signed with key heron v1", "Key heron v1 passes verification"],
             ["Bundle salmon v1 passes verification", "Library newt v1 passes verification",
              "Model alder v1 passes verification"]]
    client = Scripted(facts)
    writer = Mem0Method(client, **OPTIONS)
    writer.consolidate(session("first"), 1)
    writer.consolidate(session("second"), 2)
    assert client.purposes[0] == "mem0.extract" and "mem0.update" in client.purposes
    assert writer.events[-1]["memories"] == 5
    writer.save(tmp_path)

    reader = Mem0Method(None, **OPTIONS)
    reader.load(tmp_path)
    candidates = [Candidate(object_id=o, version=1, kind="x") for o in ("newt", "heron")]
    prepared = reader.prepare("Publish library newt v1 and key heron v1.", candidates)
    window = prepared.trace["window"]
    memories = prepared.trace["memory"]["memories"]
    assert window["stored"] == 5 and len(memories) == 3
    assert any("newt" in m for m in memories) and any("heron" in m for m in memories)
    assert memories == [next(r for r in reader.memory.search("Publish library newt v1 and key heron v1.",
                                                              user_id="user", limit=5)["results"]
                             if r["id"] == key)["memory"] for key in window["returned"]]
