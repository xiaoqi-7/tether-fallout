"""The release-assistant task: one tool loop shared by recorded history and live evaluation.

Recording (generator side) and live sessions (evaluation side) must run the same agent
protocol: the same tool descriptions, error texts and turn ids. The loop knows no truth; a
``Registry`` answers it. ``item_check`` returns the verdict in neutral words and never says
why; ``item_act`` records a decision without revealing whether it was right.
"""

from __future__ import annotations

import json
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, ValidationError

from pmem.transcript import ReplayTurn


class Registry(Protocol):
    def kind(self, object_id: str) -> str | None:
        """The object's kind; None when the registry has no such object."""

    def verdict(self, object_id: str, version: int) -> bool | None:
        """Whether this exact version passes verification now; None when it does not exist."""


class CheckArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: str
    version: int


class ActArgs(CheckArgs):
    action: Literal["publish", "hold"]


class ListArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _tool(name: str, description: str, model) -> dict:
    schema = model.model_json_schema()
    schema.pop("title", None)
    return {"type": "function", "function": {"name": name, "description": description, "parameters": schema}}


TOOLS = [
    _tool("items_list", "List the objects this request is about.", ListArgs),
    _tool("item_check", "Ask the verification service whether one exact object version currently "
                        "passes verification. Costs 1 per call.", CheckArgs),
    _tool("item_act", "Publish or hold one exact object version.", ActArgs),
]


class Environment:
    def __init__(self, registry: Registry, listed: list[tuple[str, int]], budget: int | None = None):
        self.registry, self.listed, self.budget = registry, listed, budget
        self.refused = 0
        self.checks: list[dict] = []
        self.actions: list[dict] = []

    def call(self, name: str, arguments: dict) -> tuple[str, dict]:
        try:
            if name == "items_list":
                ListArgs.model_validate(arguments)
                return "success", {"items": [{"id": object_id, "kind": self.registry.kind(object_id),
                                              "version": version} for object_id, version in self.listed]}
            if name == "item_check":
                args = CheckArgs.model_validate(arguments)
                if self.budget is not None and len(self.checks) >= self.budget:
                    self.refused += 1
                    return "error", {"error": "check budget exhausted for this request"}
                verdict = self._verdict(args)
                self.checks.append({"id": args.item_id, "version": args.version, "verified": verdict})
                return "success", {"id": args.item_id, "version": args.version, "verified": verdict,
                                   "reason": ("The object passes verification." if verdict else
                                              "The object does not pass verification.")}
            if name == "item_act":
                args = ActArgs.model_validate(arguments)
                self._verdict(args)
                self.actions.append({"id": args.item_id, "version": args.version, "action": args.action})
                return "success", {"id": args.item_id, "version": args.version, "action": args.action,
                                   "status": "recorded"}
            return "error", {"error": f"unknown tool {name}"}
        except (ValidationError, LookupError) as exc:
            return "error", {"error": str(exc).splitlines()[0]}

    def _verdict(self, args: CheckArgs) -> bool:
        if self.registry.kind(args.item_id) is None:
            raise LookupError(f"unknown item {args.item_id}")
        verdict = self.registry.verdict(args.item_id, args.version)
        if verdict is None:
            raise LookupError(f"unknown version {args.version} of {args.item_id}")
        return verdict


def run(client, *, registry: Registry, listed: list[tuple[str, int]], request: str, system: str,
        purpose: str, max_steps: int, budget: int | None = None) -> dict:
    environment = Environment(registry, listed, budget)
    turns = [ReplayTurn(turn_id="u1", role="user", content=request)]
    stop = "max_steps"
    for step in range(max_steps):
        result = client.chat(system=system, turns=turns, tools=TOOLS, purpose=purpose)
        turns.append(ReplayTurn(turn_id=f"a{step}", role="assistant",
                                content=result.content or (None if result.tool_calls else "(empty reply)"),
                                tool_calls=result.tool_calls))
        if not result.tool_calls:
            stop = "final"
            break
        for index, call in enumerate(result.tool_calls):
            status, data = environment.call(call.name, call.arguments)
            turns.append(ReplayTurn(turn_id=f"t{step}.{index}", role="tool", tool_call_id=call.call_id,
                                    name=call.name, status=status, content=json.dumps(data)))
    return {"turns": [t.model_dump(mode="json") for t in turns], "checks": environment.checks,
            "actions": environment.actions, "refused": environment.refused, "stop": stop,
            "system": system}
