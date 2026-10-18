"""The memory method protocol and its loader.

A method is a writer (extraction), a reader and its own memory prompt. It gets an LLM client
only for writing: ``prepare`` has none, so no method can add a model call on the read side.
The live system prompt is the benchmark's task, then the condition's rules, then
``Prepared.section`` verbatim.

A method is declared in ``conf/methods/<name>.yaml``:

    factory: package.module:function      # create(client, *, options, workdir) -> Method
    prompts: ../prompts/x.yaml            # optional; loaded into options["prompts"]
    options: {...}
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import yaml

from pmem.dataset import Candidate
from pmem.transcript import ReplayTurn


@dataclass
class Prepared:
    section: str  # appended verbatim to the live system prompt
    trace: dict = field(default_factory=dict)  # written to the live result, never shown to the agent


class Method(Protocol):
    def consolidate(self, turns: list[ReplayTurn], session: int) -> None: ...

    def save(self, directory: Path) -> None:
        """Write the state after the last consolidated session into ``directory``."""

    def load(self, directory: Path) -> None: ...

    def prepare(self, request: str, candidates: list[Candidate]) -> Prepared: ...

    def report(self) -> dict:
        """What writing did, written once after the last session."""


def text(value: str | list[str]) -> str:
    """A prompt text; a YAML list is joined verbatim."""
    return "".join(value) if isinstance(value, list) else value


def load_spec(path: Path) -> dict:
    """The resolved declaration: factory and options, with the prompts file's content inlined."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    options = dict(raw.get("options") or {})
    if raw.get("prompts"):
        options["prompts"] = yaml.safe_load((path.parent / raw["prompts"]).read_text(encoding="utf-8"))
    return {"factory": raw["factory"], "options": options}


def create(spec: dict, client, workdir: Path) -> Method:
    module, function = spec["factory"].split(":")
    return getattr(importlib.import_module(module), function)(client, options=spec["options"], workdir=workdir)
