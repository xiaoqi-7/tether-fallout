"""Mem0 as a memory method, used as natively as the protocol allows.

Writing is Mem0's own ``Memory.add``, once per history session, with the session's user and
assistant text messages under one ``user_id`` (Mem0 itself drops tool messages; assistant turns
that only call tools carry no text). The one setting changed is ``custom_fact_extraction_prompt``,
set to Mem0's own legacy ``FACT_RETRIEVAL_PROMPT``: its current defaults extract from one side
of the conversation only (the user's messages, or with an agent_id the assistant's), while this
benchmark's facts come from both. Mem0's update step, its write-side search and its parsing of
model output are unchanged.

Reading is Mem0's own ``Memory.search`` (pure vector, bge-small through FastEmbed, in-memory
Qdrant) ranking every memory. The window then applies the same ``top_k`` and ``anchor_quota``
as the other methods: each candidate first takes up to ``anchor_quota`` of the memories that
name it as a whole word, in rank order; the rest are filled by rank; the window is shown in
rank order. A memory naming two candidates counts for both.

Every model call goes through the run's client (cache, offline replay, pacing). Mem0 swallows a
failed update call, so a transport failure is re-raised after ``add`` returns instead of losing
the session silently.
"""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

import numpy as np

from pmem.evaluation.methods import Prepared
from pmem.llm.client import Message
from pmem.recording import write_json

os.environ["MEM0_TELEMETRY"] = "False"  # read when mem0 is first imported

USER = "user"
COLLECTION = "mem0"
PROVIDER = "pmem_client"
_REGISTER = threading.Lock()


class SharedTextEmbedding:
    """FastEmbed's TextEmbedding inside Mem0, one model per name for every store in the process
    (each copy is ~270 MB): the same vectors, its embed calls serialized."""

    models: dict[str, tuple] = {}

    def __init__(self, model_name: str):
        from fastembed import TextEmbedding

        with _REGISTER:
            if model_name not in self.models:
                self.models[model_name] = (TextEmbedding(model_name=model_name), threading.Lock())
        self.model, self.lock = self.models[model_name]

    def embed(self, text):
        with self.lock:
            return list(self.model.embed(text))


class ClientLlmConfig:
    def __init__(self, client=None, **_ignored):
        self.client = client


class ClientLlm:
    """Mem0's LLM interface over the run's client: returns the raw text, Mem0 parses it."""

    def __init__(self, config: ClientLlmConfig):
        self.client = config.client
        self.audit: list[dict] = []
        self.failures: list[str] = []

    def generate_response(self, messages, response_format=None, **_ignored):
        purpose = "mem0.extract" if messages[0]["role"] == "system" else "mem0.update"
        entry = {"purpose": purpose, "messages": messages}
        self.audit.append(entry)
        try:
            entry["response"] = self.client.complete(
                [Message(role=m["role"], content=m["content"]) for m in messages], purpose=purpose)
        except Exception as exc:
            entry["error"] = f"{type(exc).__name__}: {exc}"
            self.failures.append(entry["error"])
            raise
        return entry["response"]


def construct(client, embedding_model: str, dims: int):
    from mem0.configs.base import MemoryConfig
    from mem0.configs.prompts import FACT_RETRIEVAL_PROMPT
    from mem0.embeddings import fastembed
    from mem0.llms.configs import LlmConfig
    from mem0.memory import main, telemetry
    from mem0.utils.factory import LlmFactory
    from qdrant_client import QdrantClient

    if telemetry.MEM0_TELEMETRY or main.MEM0_TELEMETRY:
        raise RuntimeError("Mem0 telemetry is enabled; mem0 was imported before this module")
    with _REGISTER:
        if PROVIDER not in LlmFactory.provider_to_class:
            LlmFactory.register_provider(PROVIDER, f"{__name__}.ClientLlm", ClientLlmConfig)
        fastembed.TextEmbedding = SharedTextEmbedding
    config = MemoryConfig.model_validate({
        "version": "v1.1",
        "history_db_path": ":memory:",
        "custom_fact_extraction_prompt": FACT_RETRIEVAL_PROMPT,
        "llm": {"provider": "langchain", "config": {}},  # replaced below
        "embedder": {"provider": "fastembed", "config": {"model": embedding_model, "embedding_dims": dims}},
        "vector_store": {"provider": "qdrant", "config": {
            "client": QdrantClient(location=":memory:"), "collection_name": COLLECTION,
            "embedding_model_dims": dims}},
    })
    # LlmConfig validates against a closed provider list although the factory takes registered ones.
    config.llm = LlmConfig.model_construct(provider=PROVIDER, config={"client": client})
    return main.Memory(config)


class Mem0Method:
    def __init__(self, client, *, intro: str, top_k: int, anchor_quota: int, embedding_model: str,
                 embedding_dims: int, cache_dir: str):
        os.environ.setdefault("FASTEMBED_CACHE_PATH", str(Path(cache_dir) / "models"))
        self.memory = construct(client, embedding_model, embedding_dims)
        self.intro, self.top_k, self.quota = intro, top_k, anchor_quota
        self.events: list[dict] = []
        self.windows: list[dict] = []

    @property
    def store(self):
        return self.memory.vector_store.client

    def points(self, vectors: bool = False) -> list:
        result, offset = [], None
        while True:
            page, offset = self.store.scroll(COLLECTION, limit=256, offset=offset, with_payload=True,
                                             with_vectors=vectors)
            result += page
            if offset is None:
                return result

    def consolidate(self, turns, session: int) -> None:
        messages = [{"role": t.role, "content": t.content} for t in turns
                    if t.role in ("user", "assistant") and t.content]
        mark = len(self.memory.llm.failures)
        result = self.memory.add(messages, user_id=USER, metadata={"session": session})
        if len(self.memory.llm.failures) > mark:
            raise RuntimeError(f"session {session}: {self.memory.llm.failures[mark]}")
        self.events.append({"session": session, "results": result["results"], "memories": len(self.points())})

    def save(self, directory: Path) -> None:
        points = sorted(self.points(vectors=True), key=lambda p: str(p.id))
        write_json(directory / "memories.json", [{"id": str(p.id), "payload": p.payload} for p in points])
        np.save(directory / "vectors.npy", np.array([p.vector for p in points], dtype=np.float32))

    def load(self, directory: Path) -> None:
        rows = json.loads((directory / "memories.json").read_text(encoding="utf-8"))
        if rows:
            vectors = np.load(directory / "vectors.npy")
            self.memory.vector_store.insert(vectors=vectors.tolist(), payloads=[r["payload"] for r in rows],
                                            ids=[r["id"] for r in rows])

    def window(self, request: str, candidates: list[str]) -> tuple[list[dict], dict]:
        stored = len(self.points())
        ranked = self.memory.search(request, user_id=USER, limit=stored)["results"] if stored else []
        order = [r["id"] for r in ranked]
        text = {r["id"]: r["memory"] for r in ranked}
        chosen: list[str] = []
        for candidate in candidates:
            names = re.compile(rf"\b{re.escape(candidate)}\b", re.IGNORECASE)
            chosen += [key for key in order if names.search(text[key]) and key not in chosen][:self.quota]
        anchored = list(chosen)
        chosen += [key for key in order if key not in chosen][:max(0, self.top_k - len(chosen))]
        chosen = sorted(chosen, key=order.index)
        trace = {"query": request, "returned": chosen, "anchored": anchored, "stored": stored,
                 "ranked": [{"id": r["id"], "score": r["score"]} for r in ranked[:30]]}
        self.windows.append(trace)
        return [r for r in ranked if r["id"] in chosen], trace

    def prepare(self, request: str, candidates) -> Prepared:
        rows, trace = self.window(request, [c.object_id for c in candidates])
        context = {"memories": [r["memory"] for r in rows]}
        return Prepared(section=f"\n\n{self.intro}\nmemory = {json.dumps(context, ensure_ascii=False)}",
                        trace={"memory": context, "window": trace})

    def report(self) -> dict:
        return {"events": self.events, "audit": self.memory.llm.audit}


def create(client, *, options: dict, workdir) -> Mem0Method:
    """options: intro, top_k, anchor_quota, embedding_model, embedding_dims, cache_dir."""
    return Mem0Method(client, **options)
