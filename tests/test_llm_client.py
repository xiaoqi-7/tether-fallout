from concurrent.futures import ThreadPoolExecutor
import json
import re
import threading
import time

import httpx
import pytest

from pmem.concurrency import AdaptiveRequestGate, RequestPacer
from pmem.config import LLMSettings
from pmem.llm.client import LLMClient, LLMError, Message, _loads


def test_loads_repairs_one_extra_array_closer():
    assert _loads('{"events":[],"response":"ok"}]}') == {
        "events": [],
        "response": "ok",
    }


def test_complete_json_protocol_messages_are_english():
    class Capture:
        def __init__(self):
            self.calls = []

        def complete(self, messages, *, purpose):
            self.calls.append((messages, purpose))
            return '{"ok":true}'

    capture = Capture()
    result = LLMClient.complete_json(
        capture,
        (Message(role="user", content="Return an object."),),
        purpose="test.json",
        schema_hint='{"ok":true}',
    )
    rendered = json.dumps([message.model_dump() for message in capture.calls[0][0]], ensure_ascii=False)
    assert result == {"ok": True}
    assert not re.search(r"[\u3400-\u9fff]", rendered)


def _json_client(tmp_path, bodies):
    """Each request returns the next raw content from bodies; counts transport calls."""
    calls = []

    def respond(request):
        calls.append(json.loads(request.content))
        content = bodies[min(len(calls) - 1, len(bodies) - 1)]
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}], "usage": {}},
        )

    client = LLMClient(
        base_url="http://fixture/v1", api_key="unused", model="fixture",
        settings=LLMSettings(), cache_dir=tmp_path / "cache", error_dir=tmp_path / "errors",
    )
    client._client.close()
    client._client = httpx.Client(transport=httpx.MockTransport(respond))
    return client, calls


def _cache_files(tmp_path):
    return sorted((tmp_path / "cache").rglob("*.json"))


def test_unparseable_json_response_is_not_kept_in_cache(tmp_path):
    client, calls = _json_client(tmp_path, ['{"a": 1, "b" 2}', '{"a" 1}', '{"a": 1, "b": 2}'])
    try:
        with pytest.raises(LLMError, match="no valid JSON after the repair"):
            client.complete_json([Message(role="user", content="input")],
                                 purpose="bounded", schema_hint="{}")
        assert len(calls) == 2
        assert _cache_files(tmp_path) == []

        # The same request must go to the network again instead of replaying the last bad response.
        assert client.complete_json([Message(role="user", content="input")],
                                    purpose="bounded", schema_hint="{}") == {"a": 1, "b": 2}
    finally:
        client.close()
    assert len(calls) == 3
    assert len(_cache_files(tmp_path)) == 1


def test_failed_repair_also_evicts_both_cached_bodies(tmp_path):
    client, calls = _json_client(tmp_path, ["not JSON", "still not JSON"])
    try:
        with pytest.raises(LLMError, match="no valid JSON after the repair"):
            client.complete_json([Message(role="user", content="input")],
                                 purpose="p", schema_hint="{}")
    finally:
        client.close()
    assert len(calls) == 2
    assert _cache_files(tmp_path) == []


def _transport_client(tmp_path, responses, *, attempts=3, gate=None):
    payloads = []

    def respond(request):
        payloads.append(json.loads(request.content))
        status, headers = responses.pop(0)
        return httpx.Response(status, headers=headers, json={"ok": True})

    client = LLMClient(
        base_url="http://fixture/v1", api_key="unused", model="fixture",
        settings=LLMSettings(), cache_dir=tmp_path / "cache",
        error_dir=tmp_path / "errors", max_infra_retries=attempts,
        request_gate=gate,
    )
    client._client.close()
    client._client = httpx.Client(transport=httpx.MockTransport(respond))
    return client, payloads


def test_429_retries_same_payload_without_spending_ordinary_attempt(tmp_path):
    gate = AdaptiveRequestGate(ceiling=2, initial=2, max_rate_limit_wait_s=2)
    client, payloads = _transport_client(
        tmp_path, [(429, {"Retry-After": "0"}), (200, {})], attempts=1, gate=gate,
    )
    try:
        assert client._post({"same": ["payload"]}, "request-key") == {"ok": True}
    finally:
        client.close()
    streamed = {"same": ["payload"], "stream": True, "stream_options": {"include_usage": True}}
    assert payloads == [streamed, streamed]
    assert gate.snapshot()["rate_limits"] == 1


def test_retryable_non_429_uses_exact_ordinary_attempt_budget(monkeypatch, tmp_path):
    monkeypatch.setattr("pmem.llm.client.time.sleep", lambda _delay: None)
    gate = AdaptiveRequestGate(ceiling=1)
    client, payloads = _transport_client(
        tmp_path, [(503, {}), (503, {}), (503, {})], attempts=3, gate=gate,
    )
    try:
        with pytest.raises(LLMError, match="3 ordinary transport attempts failed"):
            client._post({"value": 1}, "request-key")
    finally:
        client.close()
    assert len(payloads) == 3


@pytest.mark.parametrize("status", [400, 401])
def test_non_retryable_client_errors_fail_immediately(tmp_path, status):
    gate = AdaptiveRequestGate(ceiling=1)
    client, payloads = _transport_client(tmp_path, [(status, {})], attempts=3, gate=gate)
    try:
        with pytest.raises(LLMError, match=f"HTTP {status}"):
            client._post({"value": 1}, "request-key")
    finally:
        client.close()
    assert len(payloads) == 1


def test_concurrent_requests_still_obey_rps_after_429_cooldown(tmp_path):
    gate = AdaptiveRequestGate(ceiling=4, initial=4)
    pacer = RequestPacer(requests_per_second=2)
    gate.acquire()
    gate.observe(429, retry_after="2")
    barrier = threading.Barrier(3)
    starts = []

    def respond(request):
        starts.append(time.monotonic())
        return httpx.Response(200, json={"ok": True})

    def work(index):
        client, _ = _transport_client(tmp_path / str(index), [], gate=gate)
        client._before_request = pacer.wait
        client._client.close()
        client._client = httpx.Client(transport=httpx.MockTransport(respond))
        try:
            barrier.wait(timeout=5)
            assert client._post({"value": index}, str(index)) == {"ok": True}
        finally:
            client.close()

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(work, range(3)))
    starts.sort()
    assert len(starts) == 3
    assert min(b - a for a, b in zip(starts, starts[1:])) >= 0.48
    assert gate.snapshot()["active"] == 0


def test_interrupted_pacing_returns_acquired_capacity(tmp_path):
    gate = AdaptiveRequestGate(ceiling=1)
    client, payloads = _transport_client(tmp_path, [], gate=gate)

    def interrupt():
        assert gate.snapshot()["active"] == 1
        raise KeyboardInterrupt()

    client._before_request = interrupt
    try:
        with pytest.raises(KeyboardInterrupt):
            client._post({}, "interrupted")
    finally:
        client.close()
    assert not payloads
    assert gate.snapshot()["active"] == 0


def _sse(*events):
    lines = [f"data: {json.dumps(event)}" for event in events] + ["data: [DONE]"]
    return httpx.Response(200, headers={"content-type": "text/event-stream"},
                          content="\n\n".join(lines).encode())


def _stream_client(tmp_path, responses):
    sent = []

    def respond(request):
        sent.append(json.loads(request.content))
        return responses[min(len(sent) - 1, len(responses) - 1)]()

    client = LLMClient(
        base_url="http://fixture/v1", api_key="unused", model="fixture",
        settings=LLMSettings(), cache_dir=tmp_path / "cache", error_dir=tmp_path / "errors",
    )
    client._client.close()
    client._client = httpx.Client(transport=httpx.MockTransport(respond))
    return client, sent


def test_streamed_tool_calls_are_reassembled_and_cached_under_the_logical_request(tmp_path):
    def stream():
        return _sse(
            {"id": "r1", "choices": [{"delta": {"role": "assistant", "content": "Chec"}}]},
            {"choices": [{"delta": {"content": "king."}}]},
            {"choices": [{"delta": {"tool_calls": [
                {"index": 0, "id": "c0", "type": "function",
                 "function": {"name": "item_check", "arguments": '{"item'}}]}}]},
            {"choices": [{"delta": {"tool_calls": [
                {"index": 1, "id": "c1", "function": {"name": "items_list", "arguments": "{}"}},
                {"index": 0, "function": {"arguments": '_id": "x"}'}}]}}]},
            {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
            {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3}},
        )

    client, sent = _stream_client(tmp_path, [stream])
    try:
        result = client.chat(system="s", turns=(), purpose="live")
        assert result.content == "Checking."
        assert [(call.call_id, call.name, call.arguments) for call in result.tool_calls] == [
            ("c0", "item_check", {"item_id": "x"}), ("c1", "items_list", {})]
        assert sent[0]["stream"] is True and sent[0]["stream_options"] == {"include_usage": True}
        assert client.calls[-1].prompt_tokens == 7

        # The cache is keyed by the logical request (stream=False), so the second call does not hit the network.
        cached = json.loads(_cache_files(tmp_path)[0].read_text())
        assert cached["request"]["stream"] is False
        assert client.chat(system="s", turns=(), purpose="live") == result
        assert len(sent) == 1
    finally:
        client.close()


def test_stream_cut_before_finish_is_retried(tmp_path, monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)
    cut = lambda: _sse({"choices": [{"delta": {"content": '{"a": '}}]})  # noqa: E731
    whole = lambda: _sse({"choices": [{"delta": {"content": '{"a": 1}'}, "finish_reason": "stop"}]})  # noqa: E731
    client, sent = _stream_client(tmp_path, [cut, whole])
    try:
        assert client.complete([Message(role="user", content="x")], purpose="p") == '{"a": 1}'
        assert len(sent) == 2
    finally:
        client.close()


def test_concurrent_identical_requests_share_one_response(tmp_path):
    """Two arms issuing the same writer request get one sample, not two."""
    calls = []
    entered = threading.Event()

    def respond(request):
        calls.append(request)
        entered.set()
        time.sleep(0.2)
        return httpx.Response(200, json={"choices": [{"message": {"content": f"sample {len(calls)}"},
                                                      "finish_reason": "stop"}], "usage": {}})

    clients = []
    for _ in range(2):
        client = LLMClient(base_url="http://fixture/v1", api_key="unused", model="fixture",
                           settings=LLMSettings(), cache_dir=tmp_path / "cache",
                           error_dir=tmp_path / "errors")
        client._client.close()
        client._client = httpx.Client(transport=httpx.MockTransport(respond))
        clients.append(client)
    results = [None, None]

    def ask(index):
        results[index] = clients[index].complete([Message(role="user", content="same")], purpose="writer")

    first = threading.Thread(target=ask, args=(0,))
    first.start()
    entered.wait()
    ask(1)
    first.join()
    assert len(calls) == 1 and results == ["sample 1", "sample 1"]
    assert clients[1].calls[-1].cached
    for client in clients:
        client.close()
