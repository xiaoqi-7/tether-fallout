"""Exact vector ranking with a content-addressed embedding cache, BM25, and their rank fusion."""

from __future__ import annotations

import math
import re
import hashlib
import json
from pathlib import Path
from threading import RLock
from tempfile import NamedTemporaryFile
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field


class RetrievalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    # hybrid fuses the vector ranking with BM25 by reciprocal rank, so an exact
    # identifier named in the query can reach the window even when its record
    # reads like every other record to the embedding model.
    ranking: Literal["vector", "hybrid"] = "vector"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    top_k: int = Field(default=5, ge=1)
    chunk_tokens: int = Field(default=448, ge=1, le=448)
    cache_dir: str = ".pmem/embeddings"
    # Live reads only: each live candidate first gets up to this many of its own
    # records. Writers never read it, so it is not part of a store's identity.
    anchor_quota: int = Field(default=0, ge=0)


class VectorBackend:
    """One local model and content-addressed embedding cache per configuration.

    Only input text is cached, never method state. Model files are hashed before
    the first query; those actual bytes, not a floating model name, identify a run.
    Long documents are embedded in tokenizer-sized chunks and averaged, so the
    embedding library cannot silently truncate a history or negation qualifier.
    """

    def __init__(self, config: RetrievalConfig):
        from fastembed import TextEmbedding

        self.lock = RLock()
        self.chunk_tokens = config.chunk_tokens
        self.vectors: dict[str, np.ndarray] = {}
        self.model = TextEmbedding(model_name=config.embedding_model,
                                   cache_dir=str(Path(config.cache_dir) / "models"), threads=1)
        model_dir = Path(self.model.model._model_dir)
        hashes = {}
        for path in sorted(model_dir.rglob("*")):
            if path.is_file():
                hashes[str(path.relative_to(model_dir))] = hashlib.sha256(path.read_bytes()).hexdigest()
        if not hashes:
            raise RuntimeError("Embedding model has no verifiable files")
        # The cache directory is keyed by this identity; keep its bytes to keep the cache.
        identity = {"model": config.embedding_model, "files": hashes, "normalization": "l2",
                    "chunk_tokens": config.chunk_tokens}
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        self.cache = Path(config.cache_dir) / "vectors" / digest
        self.cache.mkdir(parents=True, exist_ok=True)
        # A separate tokenizer has no model-side truncation or padding enabled.
        from tokenizers import Tokenizer
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tokenizer.no_truncation()
        self.tokenizer.no_padding()

    def embed(self, texts: list[str]) -> np.ndarray:
        with self.lock:
            vectors = []
            for text in texts:
                key = hashlib.sha256(text.encode()).hexdigest()
                path = self.cache / f"{key}.npy"
                if key in self.vectors:
                    vector = self.vectors[key]
                elif path.exists():
                    vector = np.load(path, allow_pickle=False)
                else:
                    encoded = self.tokenizer.encode(text, add_special_tokens=False)
                    # Use offsets to retain literal input, not a lossy decode.
                    offsets = encoded.offsets
                    chunks = [text[offsets[i][0]:offsets[min(i + self.chunk_tokens - 1, len(offsets) - 1)][1]]
                              for i in range(0, len(offsets), self.chunk_tokens)] or [text]
                    vector = np.mean(list(self.model.embed(chunks)), axis=0)
                    norm = np.linalg.norm(vector)
                    if not np.isfinite(vector).all() or norm == 0:
                        raise ValueError("Invalid embedding")
                    vector = vector / norm
                    with NamedTemporaryFile(dir=path.parent, suffix=".npy", delete=False) as stream:
                        temporary = Path(stream.name)
                        np.save(stream, vector, allow_pickle=False)
                    temporary.replace(path)
                if not np.isfinite(vector).all() or not np.isclose(np.linalg.norm(vector), 1, atol=1e-5):
                    raise ValueError(f"Corrupt embedding cache: {path}")
                self.vectors[key] = vector
                vectors.append(vector)
            return np.asarray(vectors)


_BACKENDS: dict[tuple, VectorBackend] = {}
_BACKEND_LOCK = RLock()


def vector_backend(config: RetrievalConfig) -> VectorBackend:
    key = (config.embedding_model, str(Path(config.cache_dir).resolve()), config.chunk_tokens)
    with _BACKEND_LOCK:
        if key not in _BACKENDS:
            _BACKENDS[key] = VectorBackend(config)
        return _BACKENDS[key]


class VectorIndex:
    def __init__(self, documents: dict[str, str], backend: VectorBackend):
        self.keys = sorted(documents)
        self.backend = backend
        self.vectors = backend.embed([documents[key] for key in self.keys]) if self.keys else None

    def ranked(self, query: str, k: int) -> list[tuple[str, float]]:
        if not query.strip() or k < 1:
            raise ValueError("Search requires nonblank text and positive top_k")
        if not self.keys:
            return []
        vector = self.backend.embed([query])[0]
        scores = self.vectors @ vector
        return sorted(zip(self.keys, map(float, scores)), key=lambda item: (-item[1], item[0]))[:k]


RRF_K = 60


def fuse(vector: list[tuple[str, float]], lexical: list[str], k: int) -> list[tuple[str, float]]:
    """Reciprocal rank fusion (constant 60); ties break on the stable key."""
    scores: dict[str, float] = {}
    for ranking in ([key for key, _score in vector], lexical):
        for rank, key in enumerate(ranking, 1):
            scores[key] = scores.get(key, 0.0) + 1 / (RRF_K + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:k]


# Object identifiers in this corpus ("svc_access", "set-extract", "v3") are the
# strongest retrieval signal, so the tokenizer keeps every alphanumeric run and
# treats each other character as a separator.  "svc_access" therefore matches a
# query naming either the whole identifier or just its distinctive part.
_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """The search terms of ``text``, lowercased, in occurrence order."""
    return _TOKEN.findall(text.lower())


class LexicalIndex:
    """BM25 ranking over a fixed document set. Built once, queried many times."""

    K1 = 1.2
    B = 0.75

    def __init__(self, documents: dict[str, str]) -> None:
        self._keys = list(documents)
        self._tokens = {key: tokenize(text) for key, text in documents.items()}
        self._lengths = {key: len(tokens) for key, tokens in self._tokens.items()}
        self._average = (sum(self._lengths.values()) / len(self._keys)) if self._keys else 0.0
        self._counts: dict[str, dict[str, int]] = {}
        frequency: dict[str, int] = {}
        for key, tokens in self._tokens.items():
            counts: dict[str, int] = {}
            for token in tokens:
                counts[token] = counts.get(token, 0) + 1
            self._counts[key] = counts
            for token in counts:
                frequency[token] = frequency.get(token, 0) + 1
        total = len(self._keys)
        self._idf = {token: math.log(1 + (total - count + 0.5) / (count + 0.5))
                     for token, count in frequency.items()}

    def __len__(self) -> int:
        return len(self._keys)

    def search(self, query: str, k: int) -> list[str]:
        """The best ``k`` document keys for ``query``, best first.

        Ties keep construction order, so an unchanged index always ranks the same
        way; documents matching nothing are dropped rather than padded in.
        """
        if k < 1:
            raise ValueError("k must be positive")
        terms = set(tokenize(query))
        ranked = []
        for position, key in enumerate(self._keys):
            counts = self._counts[key]
            length = self._lengths[key]
            scale = self.K1 * (1 - self.B + self.B * (length / self._average))
            # fsum is exactly rounded, so the score does not depend on the set's iteration
            # order (which varies with PYTHONHASHSEED): equal scores tie exactly.
            score = math.fsum(self._idf[term] * counts[term] * (self.K1 + 1) / (counts[term] + scale)
                              for term in terms if counts.get(term))
            if score > 0:
                ranked.append((-score, position, key))
        ranked.sort()
        return [key for _, _, key in ranked[:k]]
