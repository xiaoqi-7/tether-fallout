from pmem.config import LLMSettings
from pmem.llm.client import LLMClient
from pmem.transcript import ReplayTurn


def _client(tmp_path):
    return LLMClient(
        base_url="https://example.test",
        api_key="test",
        model="model-a",
        settings=LLMSettings(),
        cache_dir=tmp_path / "cache",
        error_dir=tmp_path / "errors",
    )


def test_chat_parses_content_and_tool_calls(tmp_path):
    client = _client(tmp_path)
    client._post = lambda payload, key: {
        "choices": [{
            "message": {
                "content": "Need to check first.",
                "tool_calls": [{
                    "id": "call-1",
                    "type": "function",
                    "function": {"name": "registry_lookup", "arguments": '{"fact_id":"f1"}'},
                }],
            }
        }],
        "usage": {"prompt_tokens": 4, "completion_tokens": 3},
    }
    result = client.chat(
        system="system",
        turns=(ReplayTurn(turn_id="u", role="user", content="Task"),),
        purpose="agent",
        seed=0,
    )
    assert result.content == "Need to check first."
    assert result.tool_calls[0].name == "registry_lookup"
    assert result.tool_calls[0].arguments == {"fact_id": "f1"}
    assert client.calls[-1].prompt_tokens == 4
    client.close()


def test_tools_are_part_of_chat_cache_key(tmp_path):
    client = _client(tmp_path)
    keys = []

    def post(payload, key):
        keys.append(key)
        return {"choices": [{"message": {"content": "Done", "tool_calls": []}}]}

    client._post = post
    turns = (ReplayTurn(turn_id="u", role="user", content="Task"),)
    client.chat(system="system", turns=turns, tools=(), purpose="agent", seed=0)
    client.chat(
        system="system",
        turns=turns,
        tools=({"type": "function", "function": {"name": "x"}},),
        purpose="agent",
        seed=0,
    )
    assert keys[0] != keys[1]
    client.close()
