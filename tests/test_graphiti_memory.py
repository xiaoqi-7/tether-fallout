"""Graphiti method on a running FalkorDB: snapshot round-trip and the anchored window, no model calls."""

from datetime import datetime, timezone

import pytest

from pmem.dataset import Candidate

pytestmark = pytest.mark.external_memory
graphiti_memory = pytest.importorskip("pmem.evaluation.graphiti_memory")

OPTIONS = dict(intro="memory holds records.", top_k=2, anchor_quota=1, embedding_model="BAAI/bge-small-en-v1.5",
               cache_dir=".pmem/embeddings", host="localhost", port=16379)
FACTS = ["Service gull v3 is signed with key heron v1.", "Key heron v1 passes verification.",
         "Bundle salmon v1 passes verification.", "Library newt v1 passes verification."]


@pytest.fixture
def writer():
    try:
        method = graphiti_memory.GraphitiMethod(None, **OPTIONS)
    except Exception as exc:  # no server
        pytest.skip(f"FalkorDB unreachable: {exc}")
    yield method
    if not method.loop.is_closed():
        method.report()


def test_save_load_window(writer, tmp_path):
    from graphiti_core.edges import EntityEdge, EpisodicEdge
    from graphiti_core.nodes import EntityNode, EpisodeType, EpisodicNode
    from graphiti_core.utils.bulk_utils import add_nodes_and_edges_bulk

    when, group = datetime(2026, 1, 2, tzinfo=timezone.utc), writer.group
    names = ["gull", "heron", "salmon", "newt"]
    entities = [EntityNode(name=f"{n} v1", group_id=group, labels=["Entity"], summary=f"{n} summary.",
                           name_embedding=writer.run(writer.embedder.create(f"{n} v1")), created_at=when)
                for n in names]
    episode = EpisodicNode(name="session-01", group_id=group, source=EpisodeType.message, source_description="s",
                           content="x", valid_at=when, created_at=when)
    facts = [EntityEdge(group_id=group, source_node_uuid=entities[i].uuid, target_node_uuid=entities[1].uuid,
                        name="FACT", fact=fact, fact_embedding=writer.run(writer.embedder.create(fact)),
                        episodes=[episode.uuid], created_at=when, valid_at=when,
                        invalid_at=when if i == 1 else None)
                 for i, fact in enumerate(FACTS)]
    mentions = [EpisodicEdge(source_node_uuid=episode.uuid, target_node_uuid=e.uuid, group_id=group, created_at=when)
                for e in entities]
    writer.run(add_nodes_and_edges_bulk(writer.graphiti.driver, [episode], mentions, entities, facts, writer.embedder))
    writer.save(tmp_path)

    reader = graphiti_memory.GraphitiMethod(None, **OPTIONS)
    reader.load(tmp_path)
    candidates = [Candidate(object_id=o, version=1, kind="x") for o in ("newt", "heron")]
    prepared = reader.prepare("Publish library newt v1 and key heron v1.", candidates)
    window = prepared.trace["window"]
    assert window["stored"] == {"facts": 4, "entities": 4}
    assert len(window["facts"]) == 2 and len(window["entities"]) == 2
    assert any("newt" in f for f in window["facts"]) and any("heron" in f for f in window["facts"])
    assert sorted(window["entities"]) == ["heron v1", "newt v1"]
    assert "Library newt v1 passes verification." in prepared.section and "2026-01-02" in prepared.section
