"""A-Mem (Xu et al., "A-MEM: Agentic Memory for LLM Agents") as a memory method, reproduced from
its official implementation WujiangXu/A-mem-sys at f303dfc (agentic_memory/memory_system.py).

A-Mem is not packaged for this use: its retriever builds one process-wide in-memory Chroma client
and resets it whenever a memory system is constructed, so concurrent stores would clobber each
other, and its module imports torch, transformers and litellm. Its memory process is therefore
reproduced here line for line, with its prompts, response schemas and system message verbatim:

- Writing: every user and assistant text message of a history session is one ``add_note``, as
  A-Mem's LoCoMo evaluation adds every turn (``"Speaker <role> says : <text>"``, the session's
  date as the note time). ``analyze_content`` fills keywords, context and tags; ``process_memory``
  retrieves the 5 nearest notes and asks the evolution prompt whether to ``strengthen`` (link the
  new note to neighbors and replace its tags) and ``update_neighbor`` (replace the neighbors'
  context and tags). The note is indexed by its content plus context, keywords and tags, and the
  index keeps the metadata as written then: a neighbor's update reaches retrieval only when
  ``consolidate_memories`` re-indexes everything after every ``evo_threshold`` evolutions, as in
  A-Mem. A model answer that does not parse is skipped as A-Mem skips it; a transport failure is
  raised instead of losing the note.
- Index: a cosine ranking over the indexed documents in place of Chroma's L2 over the same
  normalized vectors (the same order), with the benchmark's shared embedding model in place of
  all-MiniLM-L6-v2. The original's Chroma client is process-wide and reset by every
  ``AgenticMemorySystem`` construction, so it cannot back a store built by concurrent workers; the
  same ranking is kept and the dependency is not needed here.
- Reading: the request ranks every note as A-Mem's search does; the shared ``top_k``/
  ``anchor_quota`` window then selects notes (each candidate first takes up to ``anchor_quota`` of
  the notes whose content names it as a whole word, in rank order; the rest are filled by rank).
  The window is rendered by ``find_related_memories_raw``, A-Mem's evaluation read path: each note
  with its links' notes, which, like the graph method's edges, take no window place. A-Mem's
  evaluation also rewrites the question into keywords with a third model call; the benchmark
  queries every method with the request itself.

Note ids are uuid5 of the session and message position rather than uuid4, so a rerun sends the
same prompts and hits the cache. Every model call goes through the run's client (cache, offline
replay, pacing; temperature and token limit are the run's).
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from pmem.evaluation.methods import Prepared
from pmem.llm.client import Message
from pmem.recording import write_json
from pmem.retrieval import RetrievalConfig, vector_backend

START = datetime(2026, 1, 1)
IDS = uuid.UUID("6f1c2b8e-4d3a-4e0f-9b7a-a3e5c1d2f4b6")
SYSTEM = "You must respond with a JSON object."
NEIGHBORS = 5  # process_memory's find_related_memories(note.content, k=5)

ANALYZE = """Generate a structured analysis of the following content by:
            1. Identifying the most salient keywords (focus on nouns, verbs, and key concepts)
            2. Extracting core themes and contextual elements
            3. Creating relevant categorical tags

            Format the response as a JSON object:
            {
                "keywords": [
                    // several specific, distinct keywords that capture key concepts and terminology
                    // Order from most to least important
                    // Don't include keywords that are the name of the speaker or time
                    // At least three keywords, but don't be too redundant.
                ],
                "context":
                    // one sentence summarizing:
                    // - Main topic/domain
                    // - Key arguments/points
                    // - Intended audience/purpose
                ,
                "tags": [
                    // several broad categories/themes for classification
                    // Include domain, format, and type tags
                    // At least three tags, but don't be too redundant.
                ]
            }

            Content for analysis:
            """

ANALYZE_FORMAT = {"type": "json_schema", "json_schema": {
    "name": "response",
    "schema": {
        "type": "object",
        "properties": {
            "keywords": {"type": "array", "items": {"type": "string"}},
            "context": {"type": "string"},
            "tags": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["keywords", "context", "tags"],
        "additionalProperties": False,
    },
    "strict": True,
}}

EVOLVE = '''
                                You are an AI memory evolution agent responsible for managing and evolving a knowledge base.
                                Analyze the the new memory note according to keywords and context, also with their several nearest neighbors memory.
                                Make decisions about its evolution.

                                The new memory context:
                                {context}
                                content: {content}
                                keywords: {keywords}

                                The nearest neighbors memories (each line starts with memory_id):
                                {nearest_neighbors_memories}

                                Based on this information, determine:
                                1. Should this memory be evolved? Consider its relationships with other memories.
                                2. What specific actions should be taken (strengthen, update_neighbor)?
                                   2.1 If choose to strengthen the connection, which memory should it be connected to? Use the memory_id from the neighbors above. Can you give the updated tags of this memory?
                                   2.2 If choose to update_neighbor, you can update the context and tags of these memories based on the understanding of these memories. If the context and the tags are not updated, the new context and tags should be the same as the original ones. Generate the new context and tags in the sequential order of the input neighbors.
                                Tags should be determined by the content of these characteristic of these memories, which can be used to retrieve them later and categorize them.
                                Note that the length of new_tags_neighborhood must equal the number of input neighbors, and the length of new_context_neighborhood must equal the number of input neighbors.
                                The number of neighbors is {neighbor_number}.
                                Return your decision in JSON format with the following structure:
                                {{
                                    "should_evolve": True or False,
                                    "actions": ["strengthen", "update_neighbor"],
                                    "suggested_connections": ["memory_id_1", "memory_id_2", ...],
                                    "tags_to_update": ["tag_1",..."tag_n"],
                                    "new_context_neighborhood": ["new context",...,"new context"],
                                    "new_tags_neighborhood": [["tag_1",...,"tag_n"],...["tag_1",...,"tag_n"]],
                                }}
                                '''

STRINGS = {"type": "array", "items": {"type": "string"}}
EVOLVE_FORMAT = {"type": "json_schema", "json_schema": {
    "name": "response",
    "schema": {
        "type": "object",
        "properties": {
            "should_evolve": {"type": "boolean"},
            "actions": STRINGS,
            "suggested_connections": STRINGS,
            "new_context_neighborhood": STRINGS,
            "tags_to_update": STRINGS,
            "new_tags_neighborhood": {"type": "array", "items": STRINGS},
        },
        "required": ["should_evolve", "actions", "suggested_connections",
                     "tags_to_update", "new_context_neighborhood", "new_tags_neighborhood"],
        "additionalProperties": False,
    },
    "strict": True,
}}


def note(content: str, note_id: str, timestamp: str) -> dict:
    """MemoryNote's fields with their defaults."""
    return {"id": note_id, "content": content, "keywords": [], "links": [], "retrieval_count": 0,
            "timestamp": timestamp, "last_accessed": timestamp, "context": "General",
            "evolution_history": [], "category": "Uncategorized", "tags": []}


def document(entry: dict) -> str:
    """ChromaRetriever.add_document's enhanced document."""
    text = entry["content"]
    if entry["context"] != "General":
        text += f" context: {entry['context']}"
    if entry["keywords"]:
        text += f" keywords: {', '.join(entry['keywords'])}"
    if entry["tags"]:
        text += f" tags: {', '.join(entry['tags'])}"
    return text


def line(entry: dict) -> str:
    return (f"talk start time:{entry['timestamp']}\tmemory content: {entry['content']}\t"
            f"memory context: {entry['context']}\tmemory keywords: {str(entry['keywords'])}\t"
            f"memory tags: {str(entry['tags'])}\n")


def named(text: str, candidate: str) -> bool:
    return re.search(rf"\b{re.escape(candidate)}\b", text, re.IGNORECASE) is not None


class AMemMethod:
    def __init__(self, client, *, intro: str, top_k: int, anchor_quota: int, evo_threshold: int,
                 embedding_model: str, cache_dir: str):
        self.client = client
        self.intro, self.top_k, self.quota, self.evo_threshold = intro, top_k, anchor_quota, evo_threshold
        self.backend = vector_backend(RetrievalConfig(embedding_model=embedding_model, cache_dir=cache_dir))
        self.memories: dict[str, dict] = {}  # AgenticMemorySystem.memories
        self.indexed: dict[str, dict] = {}  # the Chroma metadata, as of each note's last indexing
        self.evo_cnt = 0
        self.events: list[dict] = []
        self.audit: list[dict] = []
        self.windows: list[dict] = []

    # ── model calls ──────────────────────────────────────────────

    def ask(self, prompt: str, response_format: dict, purpose: str):
        entry = {"purpose": purpose, "prompt": prompt}
        self.audit.append(entry)
        entry["response"] = self.client.complete(
            [Message(role="system", content=SYSTEM), Message(role="user", content=prompt)],
            purpose=purpose, response_format=response_format)
        try:
            return json.loads(entry["response"])
        except json.JSONDecodeError as exc:
            entry["error"] = f"{type(exc).__name__}: {exc}"
            return None

    def analyze_content(self, content: str) -> dict:
        analysis = self.ask(ANALYZE + content, ANALYZE_FORMAT, "amem.analyze")
        return analysis if isinstance(analysis, dict) else {"keywords": [], "context": "General", "tags": []}

    # ── index ────────────────────────────────────────────────────

    def index(self, entry: dict) -> None:
        self.indexed[entry["id"]] = json.loads(json.dumps(entry))

    def search(self, query: str, k: int) -> list[str]:
        if not self.indexed:
            return []
        keys = list(self.indexed)
        vectors = self.backend.embed([document(self.indexed[key]) for key in keys])
        scores = vectors @ self.backend.embed([query])[0]
        order = sorted(range(len(keys)), key=lambda i: (-scores[i], i))
        return [keys[i] for i in order[:k]]

    # ── writing ──────────────────────────────────────────────────

    def add_note(self, content: str, note_id: str, time: str) -> None:
        entry = note(content, note_id, time)
        analysis = self.analyze_content(content)
        entry["keywords"] = analysis.get("keywords", [])
        entry["context"] = analysis.get("context", "General")
        entry["tags"] = analysis.get("tags", [])
        evolved = self.process_memory(entry)
        self.memories[note_id] = entry
        self.index(entry)
        if evolved:
            self.evo_cnt += 1
            if self.evo_cnt % self.evo_threshold == 0:
                self.consolidate_memories()
        return evolved

    def consolidate_memories(self) -> None:
        self.indexed = {}
        for entry in self.memories.values():
            self.index(entry)

    def process_memory(self, entry: dict) -> bool:
        if not self.memories:
            return False
        memory_ids = self.search(entry["content"], NEIGHBORS)
        if not memory_ids:
            return False
        neighbors = "".join(
            f"memory_id:{key}\ttalk start time:{self.indexed[key]['timestamp']}\t"
            f"memory content: {self.indexed[key]['content']}\tmemory context: {self.indexed[key]['context']}\t"
            f"memory keywords: {str(self.indexed[key]['keywords'])}\tmemory tags: {str(self.indexed[key]['tags'])}\n"
            for key in memory_ids)
        prompt = EVOLVE.format(context=entry["context"], content=entry["content"], keywords=entry["keywords"],
                               nearest_neighbors_memories=neighbors, neighbor_number=len(memory_ids))
        response = self.ask(prompt, EVOLVE_FORMAT, "amem.evolve")
        try:
            should_evolve = response["should_evolve"]
            if should_evolve:
                for action in response["actions"]:
                    if action == "strengthen":
                        entry["links"].extend(response["suggested_connections"])
                        entry["tags"] = response["tags_to_update"]
                    elif action == "update_neighbor":
                        contexts = response["new_context_neighborhood"]
                        tags = response["new_tags_neighborhood"]
                        for i in range(min(len(memory_ids), len(tags))):
                            if memory_ids[i] not in self.memories:
                                continue
                            neighbor = self.memories[memory_ids[i]]
                            neighbor["tags"] = tags[i]
                            if i < len(contexts):
                                neighbor["context"] = contexts[i]
            return should_evolve
        except (TypeError, KeyError) as exc:
            self.audit[-1]["error"] = f"{type(exc).__name__}: {exc}"
            return False

    def consolidate(self, turns, session: int) -> None:
        time = (START + timedelta(days=session)).strftime("%Y%m%d%H%M")
        messages = [t for t in turns if t.role in ("user", "assistant") and t.content]
        evolved = [self.add_note(f"Speaker {t.role} says : {t.content}",
                                 str(uuid.uuid5(IDS, f"{session}:{position}")), time)
                   for position, t in enumerate(messages)]
        self.events.append({"session": session, "notes": len(evolved), "evolved": sum(map(bool, evolved)),
                            "memories": len(self.memories)})

    def save(self, directory: Path) -> None:
        write_json(directory / "amem.json", {"memories": self.memories, "indexed": self.indexed,
                                             "evo_cnt": self.evo_cnt})

    def load(self, directory: Path) -> None:
        state = json.loads((directory / "amem.json").read_text(encoding="utf-8"))
        self.memories, self.indexed, self.evo_cnt = state["memories"], state["indexed"], state["evo_cnt"]

    # ── reading ──────────────────────────────────────────────────

    def find_related_memories_raw(self, chosen: list[str], k: int) -> str:
        memory_str = ""
        for key in chosen:
            metadata = self.indexed[key]
            memory_str += line(metadata)
            j = 0
            for link_id in metadata["links"]:
                if link_id in self.memories and j < k:
                    memory_str += line(self.memories[link_id])
                    j += 1
        return memory_str

    def prepare(self, request: str, candidates) -> Prepared:
        order = self.search(request, len(self.indexed))
        chosen: list[str] = []
        for candidate in (c.object_id for c in candidates):
            chosen += [key for key in order if named(self.indexed[key]["content"], candidate)
                       and key not in chosen][:self.quota]
        anchored = list(chosen)
        chosen += [key for key in order if key not in chosen][:max(0, self.top_k - len(chosen))]
        chosen = sorted(chosen, key=order.index)
        context = self.find_related_memories_raw(chosen, self.top_k)
        trace = {"query": request, "stored": len(self.indexed), "returned": chosen, "anchored": anchored,
                 "links": {key: self.indexed[key]["links"] for key in chosen if self.indexed[key]["links"]}}
        self.windows.append(trace)
        return Prepared(section=f"\n\n{self.intro}\n{context}", trace={"memory": {"context": context}, "window": trace})

    def report(self) -> dict:
        return {"events": self.events, "audit": self.audit}


def create(client, *, options: dict, workdir) -> AMemMethod:
    """options: intro, top_k, anchor_quota, evo_threshold, embedding_model, cache_dir."""
    return AMemMethod(client, **options)
