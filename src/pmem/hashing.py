"""Stable cache keys and deterministic identifiers."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_json(payload: Any) -> str:
    """Canonical JSON: sorted keys, no extra whitespace, non-ASCII unescaped.

    The same content must hash the same on every machine, so no serialization default is relied on.
    """
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
