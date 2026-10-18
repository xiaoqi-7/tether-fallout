"""Atomic-fact memory with one bounded window per read, flat or with derivation edges.

Both arms store the same kind of record: one atomic natural-language fact with its subject
identity. A check record holds the service's verdict on one exact object version; a fact
record holds anything else a session stated (for example a relation from a build record).
The graph arm's check records also carry ``derived_from``, a structured list of the exact
object versions the verdict rests on. Only the writer sees it; it neither takes window slots
nor widens retrieval: both arms rank records by the same text (identity, kind, content and
verdict) with the same hybrid ranking.

The live agent sees the same record fields and the same note in both arms. The graph arm
serves a passing check as ``verified: null`` when something it is derived from, directly or
transitively, is recorded as failed or not established, or is an integer version below a
higher one recorded for the same object. The writer always sees stored values.

A flat arm can instead flush coarsely, without edges (the invalidation baselines): ``global``
serves as ``verified: null`` every passing check recorded before the latest failing or
unestablished check in the store; ``mention`` does so for a passing check whose object a fact
record names together with a failing one (one hop, either direction).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from pmem.evaluation.methods import Prepared, text
from pmem.llm.client import Message
from pmem.recording import encode, write_json
from pmem.retrieval import LexicalIndex, RetrievalConfig, VectorIndex, fuse, vector_backend

class DeltaError(ValueError):
    pass


class Ref(BaseModel, frozen=True):
    model_config = ConfigDict(extra="forbid")

    object_id: str = Field(min_length=1)
    version: int


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1)
    object_id: str = Field(min_length=1)
    version: int | None
    kind: Literal["check", "fact"]
    verified: bool | None


class GraphRecord(Record):
    derived_from: list[Ref]


class Operation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    op: Literal["add", "update", "remove"]
    record_id: str | None = None
    record: Record | None = None


class GraphOperation(Operation):
    record: GraphRecord | None = None


class Extraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operations: list[Operation]


class GraphExtraction(Extraction):
    operations: list[GraphOperation]


class Stored(GraphRecord):
    record_id: str
    recorded_session: int


def infer(client, audit: list[dict], purpose: str, instruction: str, data: dict, schema: str) -> dict:
    messages = (Message(role="system", content=instruction), Message(role="user", content=encode(data)))
    entry = {"purpose": purpose, "messages": [m.model_dump() for m in messages], "schema_hint": schema}
    audit.append(entry)
    try:
        result = client.complete_json(messages, purpose=purpose, schema_hint=schema)
        entry["response"] = result
        return result
    except Exception as exc:
        entry["error"] = type(exc).__name__
        raise


def render(turns) -> list[dict]:
    rows = []
    for turn in turns:
        row = {"role": turn.role}
        if turn.content:
            row["content"] = turn.content
        if turn.tool_calls:
            row["tool_calls"] = [{"name": c.name, "arguments": c.arguments} for c in turn.tool_calls]
        if turn.role == "tool":
            row["tool"] = turn.name
        rows.append(row)
    return rows


class LineageMemory:
    def __init__(self, client, *, graph: bool, retrieval: dict, prompt: str = "", retry: str = "",
                 live_top_k: int | None = None, flush: Literal["global", "mention"] | None = None):
        """``prompt`` is the writer instruction; ``retry`` is appended to it after a rejected response.
        ``live_top_k`` sizes live windows apart from writer windows (default: ``retrieval.top_k``).
        ``flush`` selects a coarse invalidation of a flat arm's live view (see the module note)."""
        if flush and graph:
            raise ValueError("flush is a flat-arm baseline; the graph arm withdraws along its edges")
        self.client = client
        self.graph = graph
        self.flush = flush
        self.config = RetrievalConfig.model_validate(retrieval)
        self.live_top_k = live_top_k or self.config.top_k
        self.backend = vector_backend(self.config)
        self.prompt, self.retry = prompt, retry
        self.schema = GraphExtraction if graph else Extraction
        self.records: list[Stored] = []
        self.issued = 0
        self.events: list[dict] = []
        self.windows: list[dict] = []
        self.audit: list[dict] = []

    # ── retrieval ──────────────────────────────────────────────────

    @staticmethod
    def _text(record: Stored) -> str:
        # Edges are not part of the ranked text: they must not widen what a query reaches.
        return encode(record.model_dump(include={"content", "object_id", "version", "kind", "verified"}))

    def window(self, query: str, anchors: tuple[str, ...] = (), purpose: str = "writer") -> list[str]:
        """Top-k by reciprocal-rank fusion of vector and BM25 ranks; each anchor (a live
        candidate) first gets up to ``anchor_quota`` of its own records in rank order."""
        started = time.monotonic()
        documents = {r.record_id: self._text(r) for r in self.records}
        ranked = []
        if documents:
            vector = VectorIndex(documents, self.backend).ranked(query, len(documents))
            ranked = [key for key, _ in (fuse(vector, LexicalIndex(documents).search(query, len(documents)),
                                               len(documents)) if self.config.ranking == "hybrid" else vector)]
        subject = {r.record_id: r.object_id for r in self.records}
        chosen: list[str] = []
        for anchor in anchors:
            chosen += [key for key in ranked if subject[key] == anchor and key not in chosen][:self.config.anchor_quota]
        anchored = list(chosen)
        top_k = self.live_top_k if purpose == "live" else self.config.top_k
        chosen += [key for key in ranked if key not in chosen][:max(0, top_k - len(chosen))]
        chosen = sorted(chosen, key=ranked.index)
        self.windows.append({"purpose": purpose, "query": query, "returned": chosen, "anchored": anchored,
                             "ranked": ranked[:30], "stored": len(documents),
                             "elapsed_ms": round((time.monotonic() - started) * 1000, 1)})
        return chosen

    # ── serving ────────────────────────────────────────────────────

    def withdrawn(self) -> set[str]:
        checks = {(r.object_id, r.version): r for r in self.records if r.kind == "check" and r.version is not None}
        latest: dict[str, int] = {}
        for object_id, version in [*checks, *((r.object_id, r.version) for r in self.records if r.version is not None),
                                   *((p.object_id, p.version) for r in self.records for p in r.derived_from)]:
            latest[object_id] = max(latest.get(object_id, version), version)

        def bad(key) -> bool:
            record = checks.get(key)
            return (record is not None and record.verified is not True) or key[1] < latest[key[0]]

        memo: dict[tuple, bool] = {}

        def failed(key, path=frozenset()) -> bool:
            if key in memo:
                return memo[key]
            if key in path:  # a recorded cycle adds nothing
                return False
            record = checks.get(key)
            parents = [(p.object_id, p.version) for p in record.derived_from] if record else []
            memo[key] = any(bad(p) or failed(p, path | {key}) for p in parents)
            return memo[key]

        return {r.record_id for key, r in checks.items() if r.verified is True and failed(key)}

    def flushed(self) -> set[str]:
        failing = [r for r in self.records if r.kind == "check" and r.version is not None and r.verified is not True]
        passing = [r for r in self.records if r.kind == "check" and r.verified is True]
        if not failing:
            return set()
        if self.flush == "global":
            latest = max(r.recorded_session for r in failing)
            return {r.record_id for r in passing if r.recorded_session < latest}

        def names(record, content) -> bool:
            bare = re.escape(record.object_id.split()[-1])
            return re.search(rf"\b{bare}\s+v{record.version}\b", content, re.IGNORECASE) is not None

        facts = [r.content for r in self.records if r.kind == "fact"]
        return {r.record_id for r in passing if r.version is not None
                and any(names(r, c) and any(names(f, c) for f in failing) for c in facts)}

    def served(self, ids: list[str], *, live: bool) -> list[dict]:
        by_id = {r.record_id: r for r in self.records}
        withdrawn = set()
        if live:
            withdrawn = self.withdrawn() if self.graph else self.flushed() if self.flush else set()
        rows = []
        for key in ids:
            row = by_id[key].model_dump(mode="json")
            if live or not self.graph:
                del row["derived_from"]
            if key in withdrawn:
                row["verified"] = None
            rows.append(row)
        return rows

    def live_context(self, request: str, candidates: tuple[str, ...], note: str) -> dict:
        ids = self.window(request, anchors=candidates, purpose="live")
        return {"note": note,
                "records": self.served(ids, live=True), "stored_records": len(self.records)}

    # ── writing ────────────────────────────────────────────────────

    def consolidate(self, turns, session: int) -> None:
        transcript = render(turns)
        ids = self.window(json.dumps(transcript, ensure_ascii=False))
        data = {"previous_memory": {"records": self.served(ids, live=False),
                                    "stored_records": len(self.records)},
                "session_number": session, "session": transcript}
        schema = json.dumps(self.schema.model_json_schema())
        prompt, error = self.prompt, None
        for attempt in range(2):
            result = infer(self.client, self.audit, f"lineage.writer.{'graph' if self.graph else 'flat'}",
                           prompt, data, schema)
            try:
                staged, counts = self._stage(self.schema.model_validate(result), session)
                break
            except (ValidationError, DeltaError) as exc:
                error = f"{type(exc).__name__}: {exc}"
                prompt = self.prompt + self.retry
                data = {**data, "rejected_response": result, "validation_error": error}
        else:
            self.events.append({"type": "write_failed", "session": session, "error": error})
            return
        self.records = staged
        self.events.append({"type": "write", "session": session, "window": ids, "operations": counts,
                            "corrected": attempt == 1, "records": len(staged)})

    def _stage(self, extraction: Extraction, session: int):
        records = list(self.records)
        counts = {"add": 0, "replace": 0, "update": 0, "remove": 0, "duplicate": 0, "ignored": 0}

        def at(record_id):
            return next((i for i, r in enumerate(records) if r.record_id == record_id), None)

        def holder(record, other_than=None):
            if record.kind != "check":
                return None
            return next((i for i, r in enumerate(records) if r.record_id != other_than and r.kind == "check"
                         and (r.object_id, r.version) == (record.object_id, record.version)), None)

        def stored(record, record_id, previous=None):
            payload = record.model_dump()
            payload.setdefault("derived_from", [])
            if previous is not None and not payload["derived_from"]:
                payload["derived_from"] = [p.model_dump() for p in previous.derived_from]
            return Stored(record_id=record_id, recorded_session=session, **payload)

        seen = set()
        for index, operation in enumerate(extraction.operations, 1):
            if operation.op == "add":
                if operation.record is None or operation.record_id is not None:
                    raise DeltaError(f"operation {index}: add needs a record and no record_id")
                if (i := holder(operation.record)) is not None:
                    records[i] = stored(operation.record, records[i].record_id, records[i])
                    counts["replace"] += 1
                elif any(r.kind == "fact" and r.content == operation.record.content for r in records):
                    counts["duplicate"] += 1
                else:
                    self.issued += 1
                    records.append(stored(operation.record, f"r{self.issued}"))
                    counts["add"] += 1
                continue
            if operation.record_id is None or operation.record_id in seen:
                raise DeltaError(f"operation {index}: {operation.op} needs one distinct record_id")
            seen.add(operation.record_id)
            if (operation.op == "update") != (operation.record is not None):
                raise DeltaError(f"operation {index}: update needs a record, remove must not carry one")
            if (i := at(operation.record_id)) is None:
                counts["ignored"] += 1
            elif operation.op == "update":
                records[i] = stored(operation.record, operation.record_id, records[i])
                if (j := holder(records[i], other_than=operation.record_id)) is not None:
                    del records[j]
                counts["update"] += 1
            else:
                del records[i]
                counts["remove"] += 1
        return records, counts

    # ── persistence ────────────────────────────────────────────────

    def snapshot(self) -> dict:
        return {"graph": self.graph, "issued": self.issued,
                "records": [r.model_dump(mode="json") for r in self.records]}

    def restore(self, snapshot: dict) -> None:
        self.issued = snapshot["issued"]
        self.records = [Stored.model_validate(r) for r in snapshot["records"]]
        self.windows = []
        self.audit = []


# ── edge noise (robustness experiment) ──────────────────────────────


def _unit(*parts) -> float:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:15], 16) / 16 ** 15


def perturb_edges(records: list[Stored], final: list[Stored], world: str, *, missing: float = 0.0,
                  spurious: float = 0.0, seed: int = 0) -> list[Stored]:
    """Drop and add ``derived_from`` edges of check records after the store was written.

    Each decision is a hash of (seed, world, child, parent), so an edge is dropped or added in
    every checkpoint of a world alike, and the edges of a lower rate are a subset of a higher
    one. ``missing`` is the share of recorded edges dropped. ``spurious`` adds, among pairs of a
    check record and another object's checked version that are not already an edge, a share
    chosen so that the world's final store gains that many edges per recorded edge.
    """
    def nodes(rs):
        return {(r.object_id, r.version) for r in rs if r.kind == "check" and r.version is not None}

    def open_pairs(rs):
        pool = nodes(rs)
        return sum(1 for r in rs if r.kind == "check" and r.version is not None
                   for n in pool if n[0] != r.object_id and Ref(object_id=n[0], version=n[1]) not in r.derived_from)

    edges = sum(len(r.derived_from) for r in final if r.kind == "check")
    rate = spurious * edges / max(1, open_pairs(final))
    pool = sorted(nodes(records))
    result = []
    for r in records:
        if r.kind != "check" or r.version is None:
            result.append(r)
            continue
        child = (r.object_id, r.version)
        kept = [p for p in r.derived_from if _unit(seed, "missing", world, child, (p.object_id, p.version)) >= missing]
        added = [Ref(object_id=n[0], version=n[1]) for n in pool
                 if n[0] != r.object_id and Ref(object_id=n[0], version=n[1]) not in r.derived_from
                 and _unit(seed, "spurious", world, child, n) < rate]
        result.append(r.model_copy(update={"derived_from": kept + added}))
    return result


def oracle_edges(records: list[Stored], stated: dict) -> list[Stored]:
    """Replace every check record's ``derived_from`` with the true parents of its exact version
    among the relations history has stated so far: a writer that records every stated edge.

    ``stated`` maps (child id, version) to its parents' (id, version). Ids match on the bare
    object name, since a writer may prefix the kind ("mold cedar"); a parent keeps the store's
    own spellings where the store has any."""
    def bare(object_id: str) -> str:
        return object_id.split()[-1].lower()

    spelling: dict[str, list[str]] = {}
    for r in records:
        if r.object_id not in spelling.setdefault(bare(r.object_id), []):
            spelling[bare(r.object_id)].append(r.object_id)
    result = []
    for r in records:
        if r.kind != "check" or r.version is None:
            result.append(r)
            continue
        parents = stated.get((bare(r.object_id), r.version), [])
        result.append(r.model_copy(update={"derived_from": [Ref(object_id=name, version=v) for i, v in parents
                                                           for name in spelling.get(i, [i])]}))
    return result


def stated_edges(dataset: str, world: str, checkpoint: int) -> dict:
    """The true (child -> parents) relation as history has stated it by ``checkpoint``, from gold."""
    from pmem.dataset import Dataset  # an upper bound only: no other method reads gold

    stated: dict[tuple, list] = {}
    for session in Dataset(Path(dataset)).gold(world).sessions:
        if session.number > checkpoint:
            break
        for relation in (session.script or {}).get("relations", []):
            child, parent = relation["child"], relation["parent"]
            parents = stated.setdefault((child["object_id"], child["version"]), [])
            if (parent["object_id"], parent["version"]) not in parents:
                parents.append((parent["object_id"], parent["version"]))
    return stated


# ── method plugin (pmem.evaluation.methods) ─────────────────────────


class RecordsMethod:
    """flat or graph records behind the method protocol; the store is ``memory.json``."""

    def __init__(self, memory: LineageMemory, intro: str, note: str, edge_noise: dict | None = None,
                 oracle: str | None = None):
        self.memory, self.intro, self.note, self.edge_noise, self.oracle = memory, intro, note, edge_noise, oracle

    def consolidate(self, turns, session: int) -> None:
        self.memory.consolidate(turns, session)

    def save(self, directory) -> None:
        write_json(directory / "memory.json", self.memory.snapshot())

    def load(self, directory) -> None:
        self.memory.restore(json.loads((directory / "memory.json").read_text(encoding="utf-8")))
        if self.oracle:
            # The upper bound: the stored records, with every stated true edge and no other.
            directory = Path(directory)
            checkpoint = int(directory.name.removeprefix("after-"))
            self.memory.records = oracle_edges(self.memory.records,
                                               stated_edges(self.oracle, directory.parent.name, checkpoint))
        if self.edge_noise:
            # Noise applies to what is served, never to what the writer saw while building.
            directory = Path(directory)
            last = max(directory.parent.glob("after-*"))
            final = json.loads((last / "memory.json").read_text(encoding="utf-8"))["records"]
            self.memory.records = perturb_edges(self.memory.records, [Stored.model_validate(r) for r in final],
                                                directory.parent.name, **self.edge_noise)

    def prepare(self, request: str, candidates) -> Prepared:
        context = self.memory.live_context(request, tuple(c.object_id for c in candidates), self.note)
        return Prepared(section=f"\n\n{self.intro}\nmemory = {json.dumps(context, ensure_ascii=False)}",
                        trace={"memory": context, "window": self.memory.windows[-1]})

    def report(self) -> dict:
        return {"events": self.memory.events, "windows": self.memory.windows, "audit": self.memory.audit}


def create(client, *, options: dict, workdir) -> RecordsMethod:
    """options: graph, retrieval, memory_prompt (a key of prompts.memory), prompts (records.yaml),
    live_top_k (optional live window size), flush (optional, flat only: global or mention; see
    LineageMemory.flushed), edge_noise (optional: missing, spurious, seed; see
    perturb_edges), oracle_edges (optional: a dataset directory whose gold edges replace the
    recorded ones when the store is served; see oracle_edges)."""
    prompts = options["prompts"]
    writer = prompts["writer"]["graph" if options["graph"] else "flat"]
    memory = LineageMemory(client, graph=options["graph"], retrieval=options["retrieval"],
                           prompt=text(writer["prompt"]), retry=text(writer["retry"]),
                           live_top_k=options.get("live_top_k"), flush=options.get("flush"))
    shown = prompts["memory"][options["memory_prompt"]]
    return RecordsMethod(memory, shown["intro"], shown["note"], options.get("edge_noise"),
                         options.get("oracle_edges"))
