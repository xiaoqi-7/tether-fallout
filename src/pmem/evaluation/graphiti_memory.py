"""Graphiti (the engine behind Zep) as a memory method, used as natively as the protocol allows.

Writing is Graphiti's own ``add_episode``, once per history session, with the session's user and
assistant text messages as one message episode dated one day after the previous session. Graphiti's
extraction, entity and fact deduplication, temporal invalidation (``invalid_at``/``expired_at``)
and summaries are unchanged. Its model calls go through the run's client (cache, offline replay,
pacing) on the path Graphiti's own OpenAI client takes: structured output with the response
model's JSON schema, the same preamble and language instruction. The graph lives in FalkorDB
(a docker container; ``host``/``port``); Graphiti's embedded Kuzu backend is deprecated upstream.

A checkpoint is Graphiti's own objects (episodes, entities, facts, mentions) exported with their
embeddings and imported into a fresh graph with Graphiti's bulk writer; loading calls no model.

Reading is Graphiti's own ``search_`` over facts and entities (BM25 and cosine, reciprocal-rank
fusion; the cosine floor is lowered to 0 so every fact and entity is ranked), then the same
``top_k``/``anchor_quota`` window as the other methods, applied to facts and to entities
separately: each candidate first takes up to ``anchor_quota`` of the facts that name it as a
whole word (entities: whose name does), in rank order; the rest are filled by rank. The window is
rendered by Graphiti's own ``search_results_to_context_string`` (facts with their validity dates,
entity summaries), as in Zep's paper.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from pmem.evaluation.methods import Prepared
from pmem.llm.client import Message
from pmem.recording import write_json
from pmem.retrieval import RetrievalConfig, vector_backend

os.environ["GRAPHITI_TELEMETRY_ENABLED"] = "false"  # read when graphiti_core is first imported

from graphiti_core import Graphiti  # noqa: E402
from graphiti_core.cross_encoder.client import CrossEncoderClient  # noqa: E402
from graphiti_core.driver.falkordb_driver import FalkorDriver  # noqa: E402
from graphiti_core.edges import EntityEdge, EpisodicEdge  # noqa: E402
from graphiti_core.embedder.client import EmbedderClient  # noqa: E402
from graphiti_core.llm_client.client import LLMClient, get_extraction_language_instruction  # noqa: E402
from graphiti_core.llm_client.config import LLMConfig  # noqa: E402
from graphiti_core.llm_client.openai_generic_client import OpenAIGenericClient  # noqa: E402
from graphiti_core.nodes import EntityNode, EpisodeType, EpisodicNode  # noqa: E402
from graphiti_core.search.search import search  # noqa: E402
from graphiti_core.search.search_config import (  # noqa: E402
    EdgeReranker, EdgeSearchConfig, EdgeSearchMethod, NodeReranker, NodeSearchConfig, NodeSearchMethod,
    SearchConfig, SearchResults)
from graphiti_core.search.search_filters import SearchFilters  # noqa: E402
from graphiti_core.search.search_helpers import search_results_to_context_string  # noqa: E402
from graphiti_core.utils.bulk_utils import add_nodes_and_edges_bulk  # noqa: E402
from openai.lib._parsing._completions import type_to_response_format_param  # noqa: E402

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
RANKED = 1000  # more than any graph here holds, so the ranking covers everything
KINDS = {"episodes": EpisodicNode, "entities": EntityNode, "facts": EntityEdge, "mentions": EpisodicEdge}
EMBEDDED = {"entities": "name_embedding", "facts": "fact_embedding"}


class ClientLlm(LLMClient):
    """Graphiti's OpenAI structured-output path over the run's client."""

    def __init__(self, client):
        super().__init__(LLMConfig(model="run-client"), cache=False)
        self.client = client
        self.audit: list[dict] = []

    async def generate_response(self, messages, response_model=None, max_tokens=None, model_size=None,
                                group_id=None, prompt_name=None, *, attribute_extraction=False):
        self._apply_attribute_extraction_preamble(messages, attribute_extraction)
        messages[0].content += get_extraction_language_instruction(group_id)
        purpose = f"graphiti.{prompt_name}"
        fmt = type_to_response_format_param(response_model) if response_model else {"type": "json_object"}
        entry = {"purpose": purpose, "messages": [{"role": m.role, "content": m.content} for m in messages]}
        self.audit.append(entry)
        entry["response"] = await asyncio.to_thread(
            self.client.complete, [Message(role=m.role, content=m.content) for m in messages],
            purpose=purpose, response_format=fmt)
        # As Graphiti's OpenAI-compatible client: a ```json fence is stripped before parsing.
        return json.loads(OpenAIGenericClient._strip_code_fences(entry["response"]))

    async def _generate_response(self, *args, **kwargs):
        raise NotImplementedError


class Embedder(EmbedderClient):
    def __init__(self, embedding_model: str, cache_dir: str):
        self.backend = vector_backend(RetrievalConfig(embedding_model=embedding_model, cache_dir=cache_dir))

    async def create(self, input_data):
        text = input_data if isinstance(input_data, str) else input_data[0]
        return self.backend.embed([text])[0].tolist()

    async def create_batch(self, input_data_list):
        return [v.tolist() for v in self.backend.embed(list(input_data_list))]


class NoRerank(CrossEncoderClient):
    """Unused by the RRF search; Graphiti would otherwise construct an OpenAI reranker."""

    async def rank(self, query, passages):
        return [(p, 1.0) for p in passages]


def episode_body(turns) -> str:
    return "\n".join(f"{t.role}: {t.content}" for t in turns if t.role in ("user", "assistant") and t.content)


def named(text: str, candidate: str) -> bool:
    return re.search(rf"\b{re.escape(candidate)}\b", text, re.IGNORECASE) is not None


def window(order: list[str], text: dict[str, str], candidates: list[str], top_k: int, quota: int):
    chosen: list[str] = []
    for candidate in candidates:
        chosen += [key for key in order if named(text[key], candidate) and key not in chosen][:quota]
    anchored = list(chosen)
    chosen += [key for key in order if key not in chosen][:max(0, top_k - len(chosen))]
    return sorted(chosen, key=order.index), anchored


class GraphitiMethod:
    def __init__(self, client, *, intro: str, top_k: int, anchor_quota: int, embedding_model: str,
                 cache_dir: str, host: str, port: int):
        self.intro, self.top_k, self.quota = intro, top_k, anchor_quota
        self.host, self.port = host, port
        self.loop = asyncio.new_event_loop()  # redis.asyncio connections bind to one loop; methods run in threads
        self.llm = ClientLlm(client)
        self.embedder = Embedder(embedding_model, cache_dir)
        self.group = f"pmem_{uuid.uuid4().hex}"
        self.graphiti = self.open(self.group)
        self.run(self.graphiti.build_indices_and_constraints())
        self.events: list[dict] = []
        self.windows: list[dict] = []

    def run(self, coroutine):
        return self.loop.run_until_complete(coroutine)

    def open(self, database: str) -> Graphiti:
        driver = FalkorDriver(host=self.host, port=self.port, database=database)
        return Graphiti(graph_driver=driver, llm_client=self.llm, embedder=self.embedder, cross_encoder=NoRerank())

    def consolidate(self, turns, session: int) -> None:
        result = self.run(self.graphiti.add_episode(
            name=f"session-{session:02d}", episode_body=episode_body(turns), source=EpisodeType.message,
            source_description="assistant chat session", reference_time=START + timedelta(days=session),
            group_id=self.group))
        self.events.append({"session": session, "entities": [n.name for n in result.nodes],
                            "facts": [{"fact": e.fact, "invalid_at": str(e.invalid_at) if e.invalid_at else None}
                                      for e in result.edges]})

    def export(self) -> dict[str, list]:
        driver, groups = self.graphiti.driver, [self.group]
        return {"episodes": self.run(EpisodicNode.get_by_group_ids(driver, groups)),
                "entities": self.run(EntityNode.get_by_group_ids(driver, groups, with_embeddings=True)),
                "facts": self.run(EntityEdge.get_by_group_ids(driver, groups, with_embeddings=True)),
                "mentions": self.run(EpisodicEdge.get_by_group_ids(driver, groups))}

    def save(self, directory: Path) -> None:
        state = {kind: sorted((o.model_dump(mode="json") for o in objects), key=lambda o: o["uuid"])
                 for kind, objects in self.export().items()}
        directory.mkdir(parents=True, exist_ok=True)
        for kind, field in EMBEDDED.items():
            np.save(directory / f"{kind}.npy", np.array([o.pop(field) for o in state[kind]], dtype=np.float32))
        write_json(directory / "graph.json", {"group": self.group, **state})

    def load(self, directory: Path) -> None:
        state = json.loads((directory / "graph.json").read_text(encoding="utf-8"))
        for kind, field in EMBEDDED.items():
            for row, vector in zip(state[kind], np.load(directory / f"{kind}.npy")):
                row[field] = vector.tolist()
        self.drop()
        self.group = state["group"]
        self.graphiti = self.open(f"pmem_{uuid.uuid4().hex}")
        self.run(self.graphiti.build_indices_and_constraints())
        objects = {kind: [KINDS[kind](**row) for row in state[kind]] for kind in KINDS}
        self.run(add_nodes_and_edges_bulk(self.graphiti.driver, objects["episodes"], objects["mentions"],
                                          objects["entities"], objects["facts"], self.embedder))

    def drop(self) -> None:
        """Delete this instance's graph from the server and close its connection."""
        driver = self.graphiti.driver
        self.run(driver.client.select_graph(driver._database).delete())
        self.run(driver.close())

    def ranked(self, request: str) -> SearchResults:
        config = SearchConfig(
            edge_config=EdgeSearchConfig(search_methods=[EdgeSearchMethod.bm25, EdgeSearchMethod.cosine_similarity],
                                         reranker=EdgeReranker.rrf, sim_min_score=0.0),
            node_config=NodeSearchConfig(search_methods=[NodeSearchMethod.bm25, NodeSearchMethod.cosine_similarity],
                                         reranker=NodeReranker.rrf, sim_min_score=0.0),
            limit=RANKED)
        clients = self.graphiti.clients
        return self.run(search(clients, request, [self.group], config, SearchFilters(), driver=clients.driver))

    def prepare(self, request: str, candidates) -> Prepared:
        names = [c.object_id for c in candidates]
        results = self.ranked(request)
        facts = {e.uuid: e for e in results.edges}
        entities = {n.uuid: n for n in results.nodes}
        fact_ids, fact_anchors = window(list(facts), {k: e.fact for k, e in facts.items()}, names, self.top_k, self.quota)
        entity_ids, entity_anchors = window(list(entities), {k: n.name for k, n in entities.items()}, names,
                                            self.top_k, self.quota)
        shown = SearchResults(edges=[facts[k] for k in fact_ids], nodes=[entities[k] for k in entity_ids])
        context = search_results_to_context_string(shown)
        trace = {"query": request, "stored": {"facts": len(facts), "entities": len(entities)},
                 "facts": [facts[k].fact for k in fact_ids], "entities": [entities[k].name for k in entity_ids],
                 "anchored": {"facts": [facts[k].fact for k in fact_anchors],
                              "entities": [entities[k].name for k in entity_anchors]}}
        self.windows.append(trace)
        self.drop()  # a live graph is used once
        self.loop.close()
        return Prepared(section=f"\n\n{self.intro}\n{context}", trace={"memory": {"context": context}, "window": trace})

    def report(self) -> dict:
        self.drop()  # every checkpoint is saved by now
        self.loop.close()
        return {"events": self.events, "audit": self.llm.audit}


def create(client, *, options: dict, workdir) -> GraphitiMethod:
    """options: intro, top_k, anchor_quota, embedding_model, cache_dir, host, port."""
    return GraphitiMethod(client, **options)
