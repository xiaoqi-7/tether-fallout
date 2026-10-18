"""The user simulator (tier 1, one message): writes a session's user message from its script.

The simulator sees a brief rendered from the script and nothing else: no world, no other
session, nothing about memory. Whether the message keeps to the script is checked twice
before it is used: deterministically for object names, then by a separate model call that
reads only the message and extracts what it states and asks. A message that fails is
rewritten with the problems listed, up to ``retries`` times; then generation stops.
"""

from __future__ import annotations

import re

from pmem.lineage.domain import Domain
from pmem.lineage.world import Script
from pmem.llm.client import Message


class SimulationError(RuntimeError):
    def __init__(self, message: str, record: dict):
        super().__init__(message)
        self.record = record  # the brief and every attempt, for diagnosis


def brief(script: Script, kinds: dict[str, str], texts: dict, domain: Domain) -> str:
    def label(object_id: str, version: int) -> str:
        return f"{kinds[object_id]} {object_id} v{version}"

    ordered = sorted(script.refs(), key=lambda ref: (script.allowed.index(ref[0]), ref[1]))
    lines = [texts["person"].format(**script.persona.model_dump()),
             texts["want"].format(intent=texts["intents"][script.intent]),
             texts["objects"].format(objects=", ".join(label(*ref) for ref in ordered))]
    artifact = {form: text for forms in domain.artifacts.values() for form, text in forms.items()}.get(script.artifact)
    if script.relations:
        lines.append(texts["dependencies"].format(artifact=artifact))
        lines += [f"- {domain.relations[r.kind].format(child=label(r.child.object_id, r.child.version), parent=f'{r.parent.object_id} v{r.parent.version}')}"
                  for r in script.relations]
    if script.notice:
        target = script.notice.target
        versions = [f"{r.object_id} v{r.version}" for r in script.notice.fails]
        notice = domain.notices[script.notice.invalidation][script.notice.cause].format(
            label=label(target.object_id, target.version), kind=kinds[target.object_id], id=target.object_id,
            old=target.version, new=script.notice.new_version,
            versions=" and ".join([", ".join(versions[:-1]), versions[-1]] if len(versions) > 1 else versions))
        lines.append(texts["notice"].format(artifact=artifact, notice=notice))
    for ask in ("verify", "publish"):
        refs = getattr(script.asks, ask)
        if refs:
            lines.append(texts[ask].format(items=", ".join(f"{r.object_id} v{r.version}" for r in refs)))
    return "\n".join(lines)


def identifier_problems(text: str, script: Script, names: list[str]) -> list[str]:
    """Every required version named as ``<name> v<N>``, no other version of a listed object,
    and no other object of the world named at all."""
    problems, refs = [], script.refs()
    for object_id, version in sorted(refs):
        if not re.search(rf"\b{object_id}\s+v{version}\b", text, re.IGNORECASE):
            problems.append(f"{object_id} v{version} is not written in exactly that form.")
    for match in re.finditer(rf"\b({'|'.join(script.allowed)})\s+v(\d+)\b", text, re.IGNORECASE):
        if (match[1].lower(), int(match[2])) not in refs:
            problems.append(f"{match[0]} is not a version in the brief.")
    for name in names:
        if name not in script.allowed and re.search(rf"\b{name}\b", text, re.IGNORECASE):
            problems.append(f'The word "{name}" names an object the brief does not list; do not use it.')
    return list(dict.fromkeys(problems))


def _ref(value: dict) -> tuple[str, int]:
    # A reader may keep the kind ("key heron"); the name is the last word.
    return str(value["id"]).split()[-1].lower(), int(value["version"])


def _names(refs) -> str:
    return ", ".join(f"{i} v{v}" for i, v in sorted(refs))


def semantic_problems(extracted: dict, script: Script) -> list[str]:
    """Compare what a reader extracted from the message with the script, item by item."""
    problems = []
    want = {((r.child.object_id, r.child.version), (r.parent.object_id, r.parent.version)) for r in script.relations}
    got = {(_ref(d["child"]), _ref(d["parent"])) for d in extracted.get("dependencies") or []}
    for child, parent in sorted(want - got):
        problems.append(f"A reader could not tell that {child[0]} v{child[1]} rests on {parent[0]} v{parent[1]} "
                        "(in that direction).")
    for child, parent in sorted(got - want):
        problems.append(f"A reader took the message to say that {child[0]} v{child[1]} rests on "
                        f"{parent[0]} v{parent[1]}; the brief has no such dependency.")

    notice, found = script.notice, extracted.get("notice")
    if notice is None and found:
        problems.append("A reader took the message to report an event; the brief has no notice.")
    if notice is not None:
        kind = "rotated" if notice.new_version is not None else "invalidated"
        targets = {(r.object_id, r.version) for r in notice.fails}
        if not found or found.get("kind") != kind or {_ref(t) for t in found.get("targets") or []} != targets:
            problems.append(f"A reader could not tell that exactly {_names(targets)} {'was' if len(targets) == 1 else 'were'} "
                            f"{kind}.")
        elif notice.new_version is not None and found.get("new_version") != notice.new_version:
            problems.append(f"A reader could not tell that {notice.target.object_id} v{notice.new_version} is the "
                            "new version.")

    publish = {(r.object_id, r.version) for r in script.asks.publish}
    verify = {(r.object_id, r.version) for r in script.asks.verify}
    got_publish = {_ref(x) for x in extracted.get("publish") or []}
    got_verify = {_ref(x) for x in extracted.get("verify") or []}
    if publish - got_publish:
        problems.append(f"A reader could not tell that the user asks to publish {_names(publish - got_publish)}.")
    if got_publish - publish:
        problems.append(f"A reader took the message to ask to publish {_names(got_publish - publish)}; "
                        "the brief does not ask that.")
    if verify - got_verify - got_publish:
        problems.append(f"A reader could not tell that the user asks to check {_names(verify - got_verify)}.")
    if got_verify - verify - publish:
        problems.append(f"A reader took the message to ask to check {_names(got_verify - verify - publish)}; "
                        "the brief does not ask that.")
    asserted = {_ref(x) for x in extracted.get("asserted") or []}
    if asserted:
        problems.append(f"The message states a verification result for {_names(asserted)}; only the "
                        "verification service can say that.")
    return problems


def simulate(client, checker, script: Script, kinds: dict[str, str], prompts: dict, domain: Domain, *,
             retries: int) -> dict:
    """``client`` writes the message, ``checker`` extracts from it; ``prompts`` is the
    simulator section of conf/prompts/lineage.yaml, filled with the domain pack's words."""
    shown = brief(script, kinds, prompts["brief"], domain)
    system, check = prompts["system"].format(**domain.words), prompts["check"].format(**domain.words)
    messages = [Message(role="system", content=system), Message(role="user", content=shown)]
    attempts = []
    for _ in range(retries + 1):
        text = client.complete(messages, purpose="lineage.user").strip()
        problems, extracted = identifier_problems(text, script, list(kinds)), None
        if not problems:
            extracted = checker.complete_json(
                [Message(role="system", content=check), Message(role="user", content=text)],
                purpose="lineage.user.check", schema_hint=prompts["schema"])
            problems = semantic_problems(extracted, script)
        attempts.append({"text": text, "extracted": extracted, "problems": problems})
        if not problems:
            return {"brief": shown, "message": text, "attempts": attempts}
        messages += [Message(role="assistant", content=text),
                     Message(role="user", content=prompts["retry"].format(
                         problems="\n".join(f"- {p}" for p in problems)))]
    raise SimulationError(f"no acceptable message after {retries + 1} attempts: {attempts[-1]['problems']}",
                          {"brief": shown, "message": None, "attempts": attempts})
