"""OpenAI Chat Completions transport with content-addressed replay cache."""

from __future__ import annotations

import json
import re
import time
from contextlib import nullcontext
from pathlib import Path
from threading import Lock
from tempfile import NamedTemporaryFile
from typing import Callable, Literal, Sequence

import httpx
from pydantic import BaseModel, ConfigDict

from pmem.config import LLMSettings
from pmem.concurrency import (AdaptiveRequestGate, RateLimitWaitExceeded,
                              RequestCancelled)
from pmem.hashing import canonical_json, sha256_text
from pmem.transcript import ReplayTurn, ToolCall, to_openai

_RETRYABLE_STATUS = frozenset({408, 409, 425})
# Requests to the same cache file are serialized within a process: a later one waits until the
# earlier one has written the cache and then replays it, so identical writer requests sent
# concurrently by two arms get the same response instead of two samples.
_INFLIGHT: dict[Path, Lock] = {}
_INFLIGHT_GUARD = Lock()
_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.MULTILINE)


class LLMError(RuntimeError):
    """Infrastructure error (transport, provider), recorded apart from model output."""


class LLMProtocolError(LLMError):
    """The response has the wrong shape. Not retried: retrying would return the same bad shape."""


class _StreamCut(Exception):
    """The stream broke before finish_reason or carried an error event; retried as a transport failure."""


class CallStat(BaseModel):
    purpose: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    cached: bool = False


class ChatResult(BaseModel):
    content: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    role: Literal["system", "user", "assistant"]
    content: str


class LLMClient:
    """One process-local client; deterministic calls are replayed from cache."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        settings: LLMSettings,
        cache_dir: Path,
        error_dir: Path,
        max_infra_retries: int = 6,
        before_request: Callable[[], None] | None = None,
        on_request: Callable[[int | None, float], None] | None = None,
        request_gate: AdaptiveRequestGate | None = None,
        offline: bool = False,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._settings = settings
        self._cache_dir = cache_dir / sha256_text(self._base_url)[:16] / _slug(model)
        self._error_dir = error_dir
        self._max_infra_retries = max_infra_retries
        self._before_request = before_request
        self._on_request = on_request
        self._request_gate = request_gate
        # Replay only: a cache miss fails instead of sending a request.
        self._offline = offline
        self._client = httpx.Client(timeout=settings.timeout_s)
        self.calls: list[CallStat] = []
        self.requests: list[dict] = []


    @property
    def model(self) -> str:
        return self._model

    def close(self) -> None:
        self._client.close()

    # ── calls ────────────────────────────────────────────────────────

    def complete(self, messages: Sequence[Message], *, purpose: str, response_format: dict | None = None) -> str:
        payload = self._payload(messages)
        if response_format is not None:  # absent otherwise, so existing cache keys are unchanged
            payload["response_format"] = response_format
        key = self._key(payload, purpose)
        with self._exclusive(key):
            cached = self._read_cache(key)
            if cached is not None:
                text = cached.get("text")
                if text is None and isinstance(cached.get("body"), dict):
                    text = _parse_body(cached["body"])
                if isinstance(text, str) and text.strip():
                    self._record(purpose, cached.get("body"), cached=True, payload=payload)
                    return text

            started = time.monotonic()
            if (self._settings.schema_endpoint == "responses" and response_format is not None
                    and response_format.get("type") == "json_schema"):
                body = _chat_shape(self._post(self._responses_payload(payload, response_format), key,
                                              path="/responses", stream=False))
            else:
                body = self._post(payload, key)
            self._record(purpose, body, cached=False, elapsed=time.monotonic() - started, payload=payload)
            text = _parse_body(body)
            self._write_cache(key, {"purpose": purpose, "request": payload, "body": body, "text": text})
            return text

    def _responses_payload(self, payload: dict, response_format: dict) -> dict:
        """The same request for a Responses API: the cache key stays that of the chat payload."""
        schema = response_format["json_schema"]
        request = {"model": self._model, "input": payload["messages"],
                   "temperature": self._settings.temperature,
                   "max_output_tokens": self._settings.max_tokens,
                   "text": {"format": {"type": "json_schema", **schema}}}
        if (self._settings.thinking or {}).get("type") == "disabled":
            request["reasoning"] = {"effort": "none"}
        return request

    def chat(
        self,
        *,
        system: str,
        turns: Sequence[ReplayTurn],
        tools: Sequence[dict] = (),
        purpose: str,
        seed: int | None = None,
    ) -> ChatResult:
        payload: dict[str, object] = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}, *(to_openai(turn) for turn in turns)],
            "temperature": self._settings.temperature,
            self._settings.token_limit_field: self._settings.max_tokens,
            "stream": False,
        }
        self._add_thinking(payload)
        if tools:
            payload["tools"] = list(tools)
        if seed is not None:
            payload["seed"] = seed
        key = sha256_text(canonical_json({"purpose": purpose, **payload}))
        with self._exclusive(key):
            cached = self._read_cache(key)
            if cached is not None and isinstance(cached.get("body"), dict):
                self._record(purpose, cached["body"], cached=True, payload=payload)
                result = _parse_chat_body(cached["body"])
                return result

            started = time.monotonic()
            body = self._post(payload, key)
            self._record(purpose, body, cached=False, elapsed=time.monotonic() - started, payload=payload)
            result = _parse_chat_body(body)
            self._write_cache(key, {"purpose": purpose, "request": payload, "body": body})
            return result

    def _payload(self, messages: Sequence[Message]) -> dict:
        payload = {
            "model": self._model,
            "messages": [m.model_dump() for m in messages],
            "temperature": self._settings.temperature,
            self._settings.token_limit_field: self._settings.max_tokens,
            "stream": False,
        }
        self._add_thinking(payload)
        return payload

    def _key(self, payload: dict, purpose: str) -> str:
        return sha256_text(canonical_json({"purpose": purpose, **payload}))

    def _record(
        self,
        purpose: str,
        body: dict | None,
        *,
        cached: bool,
        elapsed: float = 0.0,
        payload: dict | None = None,
    ) -> None:
        self.requests.append({"purpose": purpose, "request": payload, "response": body, "cached": cached})
        usage = body.get("usage", {}) if isinstance(body, dict) else {}
        self.calls.append(
            CallStat(
                purpose=purpose,
                prompt_tokens=int(usage.get("prompt_tokens", 0) or 0),
                completion_tokens=int(usage.get("completion_tokens", 0) or 0),
                latency_ms=int(round(elapsed * 1000)),
                cached=cached,
            )
        )

    def complete_json(
        self, messages: Sequence[Message], *, purpose: str, schema_hint: str
    ) -> dict:
        """Request JSON output; an unparsable answer gets one repair.

        The repair request appends only the model's own bad output and one correction request, with
        no new memory or session content, so it keeps bounded writing bounded. Resending the same
        request would not help: at temperature 0 it returns the same bad output token for token.
        """
        # OpenAI-compatible providers can require one leading system message.
        # Keep all instructions, but never append a system turn after user input.
        instructions = [message.content for message in messages if message.role == "system"]
        instructions.append("Output valid JSON only, with no code fence or explanation. "
                            f"Use this shape: {schema_hint}")
        guarded = [Message(role="system", content="\n\n".join(instructions)),
                   *(message for message in messages if message.role != "system")]
        response = self.complete(guarded, purpose=purpose)
        parsed = _loads(response)
        if parsed is not None:
            return parsed

        # A response that is not valid JSON must not stay in the cache: the cache is read before the
        # network, so every later run would replay the same bad response and the store could never advance.
        self._drop_cache(self._key(self._payload(guarded), purpose))
        repair_messages = [
            *guarded,
            Message(role="assistant", content=response),
            Message(role="user", content=("The response above is not valid JSON. "
                                          "Output only the corrected JSON value.")),
        ]
        repaired = self.complete(repair_messages, purpose=f"{purpose}.repair")
        parsed = _loads(repaired)
        if parsed is None:
            self._drop_cache(self._key(self._payload(repair_messages), f"{purpose}.repair"))
            raise LLMProtocolError(f"{purpose}: no valid JSON after the repair")
        return parsed

    # ── transport ────────────────────────────────────────────────────────

    def _post(self, payload: dict, key: str, *, path: str = "/chat/completions", stream: bool = True) -> dict:
        if self._offline:
            raise LLMError(f"offline and no cached response {self._cache_dir / key}.json")
        url = f"{self._base_url}{path}"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        last: Exception | None = None

        ordinary_failures = 0
        rate_limit_deadline: float | None = None
        while ordinary_failures < self._max_infra_retries:
            if self._request_gate:
                try:
                    self._request_gate.acquire(deadline=rate_limit_deadline)
                except (RateLimitWaitExceeded, RequestCancelled) as exc:
                    self._archive(key, 429 if isinstance(exc, RateLimitWaitExceeded) else None, str(exc))
                    raise LLMError(str(exc)) from exc
            try:
                # Do not consume pacing slots while waiting for a provider cooldown.
                if self._before_request:
                    self._before_request()
            except BaseException:
                if self._request_gate:
                    self._request_gate.observe(None)
                raise
            started = time.monotonic()
            try:
                if stream:
                    response, body = self._send(url, headers, payload)
                else:
                    response, body = self._client.post(url, headers=headers, json=payload), None
            except (httpx.TransportError, _StreamCut) as exc:
                if self._request_gate:
                    self._request_gate.observe(None)
                if self._on_request:
                    self._on_request(None, time.monotonic() - started)
                last = exc
                ordinary_failures += 1
                if ordinary_failures < self._max_infra_retries:
                    time.sleep(min(2 ** (ordinary_failures - 1), 30))
                continue

            if self._on_request:
                self._on_request(response.status_code, time.monotonic() - started)
            if self._request_gate:
                self._request_gate.observe(response.status_code,
                                           retry_after=response.headers.get("Retry-After"))
            if response.status_code == 200:
                return body if body is not None else response.json()

            if response.status_code == 429:
                last = LLMError("HTTP 429")
                if self._request_gate is None:
                    ordinary_failures += 1
                    if ordinary_failures < self._max_infra_retries:
                        time.sleep(min(2 ** (ordinary_failures - 1), 30))
                    continue
                if rate_limit_deadline is None:
                    rate_limit_deadline = (time.monotonic()
                                           + self._request_gate.max_rate_limit_wait_s)
                continue

            if response.status_code in _RETRYABLE_STATUS or response.status_code >= 500:
                last = LLMError(f"HTTP {response.status_code}")
                ordinary_failures += 1
                if ordinary_failures < self._max_infra_retries:
                    time.sleep(min(2 ** (ordinary_failures - 1), 30))
                continue

            self._archive(key, response.status_code, response.text)
            raise LLMError(f"HTTP {response.status_code}: {response.text[:400]}")

        self._archive(key, None, str(last))
        raise LLMError(f"{self._max_infra_retries} ordinary transport attempts failed: {last}")

    def _send(self, url: str, headers: dict, payload: dict) -> tuple[httpx.Response, dict | None]:
        """Send the request streamed and reassemble the event stream into a non-streamed response.

        "stream": False in the payload describes the logical request and is part of the cache key;
        streaming is switched on only when sending, so existing cache entries still hit and callers
        and parsing are unchanged. body is None for a non-200 status or a plain JSON reply.
        """
        streamed = {**payload, "stream": True, "stream_options": {"include_usage": True}}
        with self._client.stream("POST", url, headers=headers, json=streamed) as response:
            if (response.status_code != 200
                    or not response.headers.get("content-type", "").startswith("text/event-stream")):
                response.read()
                return response, None
            return response, _collect_stream(response.iter_lines())

    def _add_thinking(self, payload: dict) -> None:
        if self._settings.thinking is not None:
            payload["thinking"] = self._settings.thinking
        if self._settings.enable_thinking is not None:
            payload["enable_thinking"] = self._settings.enable_thinking

    # ── cache and error archive ──────────────────────────────────────────────────

    @property
    def _caching(self) -> bool:
        return self._settings.temperature == 0.0

    def _exclusive(self, key: str):
        if not self._caching:
            return nullcontext()
        with _INFLIGHT_GUARD:
            return _INFLIGHT.setdefault(self._cache_dir / f"{key}.json", Lock())

    def _read_cache(self, key: str) -> dict | None:
        if not self._caching:
            return None
        path = self._cache_dir / f"{key}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def _write_cache(self, key: str, payload: dict) -> None:
        if not self._caching:
            return
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        # Concurrent runs can share a request key; readers must never see half a JSON file.
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self._cache_dir, delete=False) as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
        Path(stream.name).replace(self._cache_dir / f"{key}.json")

    def _drop_cache(self, key: str) -> None:
        if not self._caching:
            return
        (self._cache_dir / f"{key}.json").unlink(missing_ok=True)

    def _archive(self, key: str, status: int | None, detail: str) -> None:
        self._error_dir.mkdir(parents=True, exist_ok=True)
        (self._error_dir / f"{key}.json").write_text(
            json.dumps(
                {"key": key, "status": status, "detail": detail[:4000]},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )


def _collect_stream(lines) -> dict:
    content: list[str] = []
    reasoning: list[str] = []
    calls: dict[int, dict] = {}
    finish = None
    usage: dict = {}
    meta: dict = {}
    for line in lines:
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]":
            break
        try:
            chunk = json.loads(data)
        except json.JSONDecodeError as exc:
            raise _StreamCut(f"stream event is not JSON: {data[:200]}") from exc
        if chunk.get("error"):
            raise _StreamCut(f"stream error: {str(chunk['error'])[:400]}")
        for field in ("id", "model", "created"):
            if chunk.get(field) is not None:
                meta.setdefault(field, chunk[field])
        usage = chunk.get("usage") or usage
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            content.append(delta.get("content") or "")
            reasoning.append(delta.get("reasoning_content") or "")
            for call in delta.get("tool_calls") or []:
                # Without an index: a delta with an id starts a new call, one without continues the last call.
                index = call.get("index")
                if index is None:
                    index = len(calls) if call.get("id") or not calls else max(calls)
                slot = calls.setdefault(index, {"id": None, "type": "function",
                                                "function": {"name": "", "arguments": ""}})
                slot["id"] = call.get("id") or slot["id"]
                function = call.get("function") or {}
                slot["function"]["name"] += function.get("name") or ""
                slot["function"]["arguments"] += function.get("arguments") or ""
            finish = choice.get("finish_reason") or finish
    if finish is None:
        raise _StreamCut("stream ended before finish_reason")
    message: dict = {"role": "assistant", "content": "".join(content) or None}
    if "".join(reasoning):
        message["reasoning_content"] = "".join(reasoning)
    if calls:
        message["tool_calls"] = [calls[index] for index in sorted(calls)]
    return {**meta, "object": "chat.completion",
            "choices": [{"index": 0, "message": message, "finish_reason": finish}], "usage": usage}


def _parse_chat_body(body: dict) -> ChatResult:
    try:
        message = body["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMProtocolError(f"response lacks choices[0].message: {exc}") from exc
    if not isinstance(message, dict):
        raise LLMProtocolError("choices[0].message is not an object")
    content = message.get("content")
    if content is not None and not isinstance(content, str):
        raise LLMProtocolError("assistant content is not a string or null")
    calls: list[ToolCall] = []
    raw_calls = message.get("tool_calls") or []
    if not isinstance(raw_calls, list):
        raise LLMProtocolError("tool_calls is not a list")
    for index, raw in enumerate(raw_calls):
        try:
            function = raw["function"]
            name = function["name"]
            raw_arguments = function["arguments"]
            arguments = json.loads(raw_arguments)
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise LLMProtocolError(f"tool call {index} has invalid JSON arguments: {exc}") from exc
        if not isinstance(name, str) or not name.strip() or not isinstance(arguments, dict):
            raise LLMProtocolError(f"tool call {index} has a malformed name or arguments")
        calls.append(
            ToolCall(
                call_id=str(raw.get("id") or f"call-{index}"),
                name=name,
                arguments=arguments,
            )
        )
    if not (content and content.strip()) and not calls:
        raise LLMProtocolError("assistant content and tool_calls cannot both be empty")
    return ChatResult(content=content, tool_calls=tuple(calls))


def _parse_body(body: dict) -> str:
    """Check the protocol shape before caching, so that a bad response is never cached."""
    try:
        text = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMProtocolError(f"response lacks choices[0].message.content: {exc}") from exc
    if not isinstance(text, str) or not text.strip():
        raise LLMProtocolError("empty response content")
    return text


def _chat_shape(body: dict) -> dict:
    """A Responses API body in chat-completions form, so parsing, usage and caching are unchanged."""
    text = "".join(part.get("text", "") for item in body.get("output", []) if item.get("type") == "message"
                   for part in item.get("content", []) if part.get("type") == "output_text")
    usage = body.get("usage") or {}
    return {"choices": [{"message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": usage.get("input_tokens", 0),
                      "completion_tokens": usage.get("output_tokens", 0)},
            "responses_body": body}


def _loads(text: str) -> dict | None:
    stripped = _FENCE.sub("", text).strip()
    candidates = [stripped, _brace_slice(stripped)]
    # Some compatible endpoints append one array closer after an otherwise
    # complete JSON object. Repair only that exact, unambiguous suffix.
    candidates.extend(
        candidate[:-2]
        for candidate in tuple(candidates)
        if candidate.endswith("]}")
    )
    for candidate in candidates:
        if not candidate:
            continue
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _brace_slice(text: str) -> str:
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if 0 <= start < end else ""


def _slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", model).strip("-") or "model"
