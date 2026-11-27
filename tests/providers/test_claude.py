from types import SimpleNamespace

import pytest

from native.providers import Prompt, ProviderError
from native.providers.claude import FALLBACK_BETA, ClaudeProvider

PROMPT = Prompt(version="v", system="sys", user="usr", schema={"type": "object"})


def response(stop_reason="end_turn", text='{"translations": {}}', stop_details=None):
    return SimpleNamespace(
        stop_reason=stop_reason,
        stop_details=stop_details,
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=text),
        ],
        model="claude-opus-5-5",
        usage=SimpleNamespace(
            input_tokens=100,
            output_tokens=20,
            cache_read_input_tokens=None,
            cache_creation_input_tokens=50,
        ),
        _request_id="req_test",
    )


class FakeMessages:
    def __init__(self, resp):
        self.resp = resp
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return self.resp


def fake_client(resp):
    messages = FakeMessages(resp)
    return SimpleNamespace(messages=messages, beta=SimpleNamespace(messages=messages)), messages


def test_payload_has_no_sampling_parameters():
    payload = ClaudeProvider().payload(PROMPT)
    assert not {"temperature", "top_p", "top_k"} & payload.keys()


def test_payload_shape():
    payload = ClaudeProvider(effort="medium").payload(PROMPT)
    assert payload["model"] == "claude-opus-5-5"
    assert payload["output_config"] == {
        "effort": "medium",
        "format": {"type": "json_schema", "schema": {"type": "object"}},
    }
    assert payload["system"][0]["text"] == "sys"
    assert payload["messages"] == [{"role": "user", "content": "usr"}]
    assert payload["betas"] == [FALLBACK_BETA]
    assert payload["fallbacks"] == "default"


def test_payload_without_fallback():
    payload = ClaudeProvider(refusal_fallback=False).payload(PROMPT)
    assert "betas" not in payload
    assert "fallbacks" not in payload


def test_execute_returns_text_and_usage():
    client, messages = fake_client(response())
    provider = ClaudeProvider(client=client)
    result = provider.execute(provider.payload(PROMPT))
    assert result.text == '{"translations": {}}'
    assert result.usage == {
        "input_tokens": 100,
        "output_tokens": 20,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 50,
    }
    assert messages.kwargs["fallbacks"] == "default"


def test_refusal_raises():
    details = SimpleNamespace(category="cyber", explanation="nope")
    client, _ = fake_client(response(stop_reason="refusal", stop_details=details))
    provider = ClaudeProvider(client=client)
    with pytest.raises(ProviderError, match=r"refusal.*cyber"):
        provider.execute(provider.payload(PROMPT))


def test_truncation_raises():
    client, _ = fake_client(response(stop_reason="max_tokens"))
    provider = ClaudeProvider(client=client)
    with pytest.raises(ProviderError, match="max_tokens"):
        provider.execute(provider.payload(PROMPT))
