"""Shared conversation types for frozen histories and live agent runs."""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ToolCall(BaseModel):
    """One visible function call in a conversation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    call_id: str
    name: str = Field(min_length=1)
    arguments: dict[str, object]


class ReplayTurn(BaseModel):
    """One user, assistant, or tool message."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    turn_id: str
    role: Literal["user", "assistant", "tool"]
    content: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None
    name: str | None = None
    status: Literal["success", "error"] | None = None

    @model_validator(mode="after")
    def _shape_matches_role(self) -> "ReplayTurn":
        if self.role == "user":
            if not self.content or self.tool_calls or self.tool_call_id or self.name or self.status:
                raise ValueError(f"{self.turn_id}: a user message holds only non-empty content")
        elif self.role == "assistant":
            if not self.content and not self.tool_calls:
                raise ValueError(f"{self.turn_id}: an assistant message needs content or tool_calls")
            if self.tool_call_id or self.name or self.status:
                raise ValueError(f"{self.turn_id}: an assistant message cannot carry tool result fields")
        else:
            if not self.content or not self.tool_call_id or not self.name or not self.status:
                raise ValueError(f"{self.turn_id}: incomplete tool result fields")
            if self.tool_calls:
                raise ValueError(f"{self.turn_id}: a tool result cannot make calls")
        return self


def to_openai(turn: ReplayTurn) -> dict[str, object]:
    """Convert one replay turn to the Chat Completions message shape."""
    if turn.role == "user":
        return {"role": "user", "content": turn.content}
    if turn.role == "tool":
        return {
            "role": "tool",
            "tool_call_id": turn.tool_call_id,
            "content": turn.content,
        }
    message: dict[str, object] = {"role": "assistant", "content": turn.content}
    if turn.tool_calls:
        message["tool_calls"] = [
            {
                "id": call.call_id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(
                        call.arguments, ensure_ascii=False, separators=(",", ":")
                    ),
                },
            }
            for call in turn.tool_calls
        ]
    return message


__all__ = ["ReplayTurn", "ToolCall", "to_openai"]
