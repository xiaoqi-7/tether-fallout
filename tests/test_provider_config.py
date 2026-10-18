"""Provider/model routing contracts using local HTTP endpoints only."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Thread

import pytest
import yaml

from pmem.execution import Clients
from pmem.llm.client import Message
from pmem.config import Configuration, Execution, load_file


class Endpoint:
    def __init__(self, label: str):
        self.label = label
        self.requests: list[dict] = []
        endpoint = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                endpoint.requests.append({"method": "GET", "path": self.path})
                self.send_response(500)
                self.end_headers()

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                endpoint.requests.append({
                    "method": "POST",
                    "path": self.path,
                    "authorization": self.headers.get("Authorization"),
                    "payload": payload,
                })
                body = json.dumps({
                    "choices": [{"message": {"content": endpoint.label}}],
                    "usage": {"prompt_tokens": 4, "completion_tokens": 1},
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/v1"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


def write_config(tmp_path: Path, endpoints: tuple[Endpoint, Endpoint]) -> Path:
    providers = {
        "first": {
            "base_url": endpoints[0].base_url,
            "api_key_env": "FIRST_KEY",
            "models": {"shared": {"id": "same-model", "settings": {
                "max_tokens": 77,
                "token_limit_field": "max_tokens",
                "enable_thinking": False,
                "thinking": None,
            }}},
        },
        "second": {
            "base_url": endpoints[1].base_url,
            "api_key_env": "SECOND_KEY",
            "models": {"shared": {"id": "same-model", "settings": {
                "max_tokens": 88,
                "token_limit_field": "max_completion_tokens",
                "thinking": {"type": "disabled"},
            }}},
        },
    }
    (tmp_path / "providers.yaml").write_text(yaml.safe_dump(providers), encoding="utf-8")
    (tmp_path / "credentials.env").write_text(
        "FIRST_KEY=first-secret\nSECOND_KEY=second-secret\n", encoding="utf-8"
    )
    config = tmp_path / "config.yaml"
    config.write_text(yaml.safe_dump({
        "providers": "providers.yaml",
        "env_file": "credentials.env",
        "llm": {"max_tokens": 999, "thinking": {"type": "default"}},
    }), encoding="utf-8")
    return config


def test_multi_provider_routing_settings_cache_and_no_billing_get(tmp_path):
    endpoints = (Endpoint("first-response"), Endpoint("second-response"))
    try:
        config = load_file(write_config(tmp_path, endpoints), Configuration)
        assert isinstance(config.providers, dict)
        assert config.env_file == (tmp_path / "credentials.env").resolve()
        clients = Clients(config, tmp_path / "output")

        first = clients("first/shared", "scenario/run")
        first_sibling = clients("first/shared", "scenario/sibling")
        second = clients("second/shared", "scenario/run")
        assert first._request_gate is first_sibling._request_gate
        assert first._request_gate is not second._request_gate
        first_sibling.close()
        message = [Message(role="user", content="same prompt")]
        assert first.complete(message, purpose="same") == "first-response"
        assert second.complete(message, purpose="same") == "second-response"
        first.close()
        second.close()

        first_request = endpoints[0].requests[0]
        second_request = endpoints[1].requests[0]
        assert first_request["method"] == second_request["method"] == "POST"
        assert first_request["path"] == second_request["path"] == "/v1/chat/completions"
        assert first_request["authorization"] == "Bearer first-secret"
        assert second_request["authorization"] == "Bearer second-secret"
        assert first_request["payload"]["model"] == second_request["payload"]["model"] == "same-model"
        assert first_request["payload"]["max_tokens"] == 77
        assert first_request["payload"]["enable_thinking"] is False
        assert "thinking" not in first_request["payload"]
        assert second_request["payload"]["max_completion_tokens"] == 88
        assert second_request["payload"]["thinking"] == {"type": "disabled"}
        assert all(request["method"] != "GET" for endpoint in endpoints for request in endpoint.requests)
        assert len(list((tmp_path / "output" / "plugins" / "scenario" / "cache").glob("*/*/*.json"))) == 2

        serialized = json.dumps(config.model_dump(mode="json"))
        artifacts = "\n".join(
            path.read_text(encoding="utf-8")
            for path in (tmp_path / "output").rglob("*.json")
        )
        assert "first-secret" not in serialized + artifacts
        assert "second-secret" not in serialized + artifacts
    finally:
        for endpoint in endpoints:
            endpoint.close()


def test_bad_selectors_fail_before_requests(tmp_path):
    endpoints = (Endpoint("first"), Endpoint("second"))
    try:
        config = load_file(write_config(tmp_path, endpoints), Configuration)
        clients = Clients(config, tmp_path / "output")
        with pytest.raises(ValueError, match="Unknown model"):
            clients("second/missing", "scenario/run")
        del clients.env["SECOND_KEY"]
        with pytest.raises(ValueError, match="SECOND_KEY"):
            clients("second/shared", "scenario/run")
        with pytest.raises(ValueError, match="provider/model"):
            clients("same-model", "scenario/run")
        with pytest.raises(ValueError, match="configured provider/model"):
            clients(None, "scenario/run")
        assert not endpoints[0].requests and not endpoints[1].requests
    finally:
        for endpoint in endpoints:
            endpoint.close()


def test_identical_payload_cache_is_endpoint_scoped_and_models_share_key(tmp_path):
    endpoints = (Endpoint("first-response"), Endpoint("second-response"))
    try:
        config = load_file(write_config(tmp_path, endpoints), Configuration)
        # Same model ID and settings: only the endpoint differs.
        assert isinstance(config.providers, dict)
        first_provider = config.providers["first"]
        shared = first_provider.models["shared"]
        config.providers["second"] = config.providers["second"].model_copy(
            update={"models": {"shared": shared}})
        first_provider.models["other"] = shared.model_copy(update={"id": "other-model"})
        clients = Clients(config, tmp_path / "output")
        responses = []
        for selector in ["first/shared", "second/shared", "first/other", "first/shared"]:
            client = clients(selector, "scenario/run")
            try:
                responses.append(client.complete([Message(role="user", content="identical")],
                                                 purpose="cache-isolation"))
            finally:
                client.close()
        assert responses == ["first-response", "second-response", "first-response", "first-response"]
        assert len(endpoints[0].requests) == 2  # final call replays this provider's own cache
        assert len(endpoints[1].requests) == 1
        assert endpoints[0].requests[0]["payload"] == endpoints[1].requests[0]["payload"]
        assert [request["payload"]["model"] for request in endpoints[0].requests] == ["same-model", "other-model"]
        assert all(request["authorization"] == "Bearer first-secret" for request in endpoints[0].requests)
    finally:
        for endpoint in endpoints:
            endpoint.close()


def test_stage_settings_keep_shared_admission_and_retry_cache_isolation(tmp_path):
    class WorkerExecution(Execution):
        workers: int

    endpoints = (Endpoint("first-response"), Endpoint("second-response"))
    opened = []
    try:
        config = load_file(write_config(tmp_path, endpoints), Configuration)
        assert isinstance(config.providers, dict)
        model = config.providers["first"].models["shared"]
        config.providers["first"].models["shared"] = model.model_copy(update={"settings": {}})
        config = config.model_copy(update={"execution": WorkerExecution(
            workers=3, requests_per_second=20)})
        factory = Clients(config, tmp_path / "output")
        text = factory("first/shared", "authoring/0001-000/text",
                       llm=config.llm.model_copy(update={"max_tokens": 4096}))
        history = factory("first/shared", "authoring/0001-000/history",
                          llm=config.llm.model_copy(update={"max_tokens": 2048}))
        retry = factory("first/shared", "authoring/0001-001/history",
                        llm=config.llm.model_copy(update={"max_tokens": 2048}))
        opened.extend([text, history, retry])
        assert text._request_gate is history._request_gate is retry._request_gate
        assert text._request_gate is not None
        assert text._request_gate.ceiling == 3
        assert text._before_request == history._before_request == factory._pacers["first"].wait
        assert factory._pacers["first"]._interval == 0.05
        message = [Message(role="user", content="same prompt")]
        for client in opened:
            assert client.complete(message, purpose="same") == "first-response"
        assert len(endpoints[0].requests) == 3
        assert [req["payload"]["max_tokens"] for req in endpoints[0].requests] == [4096, 2048, 2048]
        assert config.llm.max_tokens == 999
        assert all(not call.cached for client in opened for call in client.calls)
    finally:
        for client in opened:
            client.close()
        for endpoint in endpoints:
            endpoint.close()
