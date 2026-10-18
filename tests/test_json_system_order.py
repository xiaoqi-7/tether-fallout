"""Strict provider message ordering, including the JSON repair request."""
import json

import httpx
import pytest

from pmem.config import LLMSettings
from pmem.llm.client import LLMClient, Message


@pytest.mark.parametrize('messages', [
    [Message(role='user', content='Extract this input.')],
    [Message(role='system', content='Extract facts.'), Message(role='user', content='Extract this input.')],
    [Message(role='system', content='Extract facts.'), Message(role='user', content='Extract this input.'),
     Message(role='system', content='Preserve sources.')],
])
def test_json_and_repair_use_one_leading_system(tmp_path, messages):
    requests = []

    def respond(request):
        payload = json.loads(request.content)
        turns = payload['messages']
        if turns[0]['role'] != 'system' or any(turn['role'] == 'system' for turn in turns[1:]):
            return httpx.Response(400, json={'message': 'System message must be at the beginning'})
        requests.append(payload)
        content = 'not json' if len(requests) == 1 else '{"facts": []}'
        return httpx.Response(200, json={'choices': [{'message': {'content': content}}],
                                        'usage': {'prompt_tokens': 10, 'completion_tokens': 5}})

    client = LLMClient(base_url='https://fixture.invalid/v1', api_key='test-only', model='test',
                       settings=LLMSettings(), cache_dir=tmp_path/'cache', error_dir=tmp_path/'errors')
    client._client.close()
    client._client = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        assert client.complete_json(messages, purpose='memory', schema_hint='{"facts": []}') == {'facts': []}
        assert len(requests) == 2
        original_systems = [message.content for message in messages if message.role == 'system']
        assert all(text in requests[0]['messages'][0]['content'] for text in original_systems)
        assert requests[0]['messages'][1:] == [message.model_dump() for message in messages if message.role != 'system']
        assert requests[1]['messages'][:-2] == requests[0]['messages']
        assert [turn['role'] for turn in requests[1]['messages'][-2:]] == ['assistant', 'user']
        assert [row['purpose'] for row in client.requests] == ['memory', 'memory.repair']
        assert sum(call.prompt_tokens for call in client.calls) == 20
    finally:
        client.close()
