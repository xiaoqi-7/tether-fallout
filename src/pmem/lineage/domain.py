"""Domain packs: the surface of a world, one YAML file each under conf/domains/.

A pack decides what the objects are and how people talk about them; nothing in it changes
which versions fail when. Topologies ask for nodes by role and the pack picks the kind; the
simulator renders relations, notices and attachments with the pack's texts and fills its
prompts with the pack's words. A new domain is a new file.
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel


class Domain(BaseModel):
    name: str
    kinds: dict[str, list[str]]  # role (root, mid, leaf, hub) -> kinds a node in that role may have
    relations: dict[str, str]  # parent kind -> "{child} ... {parent}."
    # invalidation -> cause -> notice text; fields: label, kind, id, old, new
    notices: dict[str, dict[str, str]]
    artifacts: dict[str, dict[str, str]]  # "fact" | "notice" -> form -> how the brief describes it
    people: list[tuple[str, str]]  # name, role: the team is drawn from these
    words: dict[str, str]  # fills the simulator prompts (conf/prompts/lineage.yaml)


def load_domain(path: Path) -> Domain:
    return Domain.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
