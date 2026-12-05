from types import SimpleNamespace

import anthropic
import pytest

from native.providers import Prompt, ProviderError
from native.providers.claude import DEFAULT_MODEL, FALLBACK_BETA, ClaudeProvider

PROMPT = Prompt(version="v", system="sys", user="usr", schema={"type": "object"})


def response(stop_reason="end_turn", text='{"translations": {}}', stop_details=None):
    return SimpleNamespace(
        stop_reason=stop_reason,
        stop_details=stop_details,
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=text),
        ],
        model="claude-haiku-5-5",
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
    """Separate fakes for the GA and beta endpoints, to assert which one was used."""
    ga, beta = FakeMessages(resp), FakeMessages(resp)
    return SimpleNamespace(messages=ga, beta=SimpleNamespace(messages=beta)), ga, beta


def test_payload_has_no_sampling_parameters():
    payload = ClaudeProvider().payload(PROMPT)
    assert not {"temperature", "top_p", "top_k"} & payload.keys()


def test_default_payload_is_haiku_without_fallback():
    payload = ClaudeProvider().payload(PROMPT)
    assert payload["model"] == DEFAULT_MODEL == "claude-haiku-5-5"
    assert payload["output_config"] == {
        "effort": "low",
        "format": {"type": "json_schema", "schema": {"type": "object"}},
    }
    assert payload["system"][0]["text"] == "sys"
    assert payload["messages"] == [{"role": "user", "content": "usr"}]
    # Haiku 5.5 has no server-side refusal fallback.
    assert "betas" not in payload
    assert "fallbacks" not in payload


def test_fallback_is_on_for_models_that_support_it():
    payload = ClaudeProvider(model="claude-opus-5-5", effort="medium").payload(PROMPT)
    assert payload["model"] == "claude-opus-5-5"
    assert payload["output_config"]["effort"] == "medium"
    assert payload["betas"] == [FALLBACK_BETA]
    assert payload["fallbacks"] == "default"


def test_fallback_can_be_turned_off():
    payload = ClaudeProvider(model="claude-opus-5-5", refusal_fallback=False).payload(PROMPT)
    assert "betas" not in payload
    assert "fallbacks" not in payload


def test_fallback_on_unsupported_model_is_rejected():
    with pytest.raises(ValueError, match="does not support"):
        ClaudeProvider(model="claude-haiku-5-5", refusal_fallback=True)


def test_execute_returns_text_and_usage():
    client, ga, beta = fake_client(response())
    provider = ClaudeProvider(client=client)
    result = provider.execute(provider.payload(PROMPT))
    assert result.text == '{"translations": {}}'
    assert result.usage == {
        "input_tokens": 100,
        "output_tokens": 20,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 50,
    }
    assert ga.kwargs["model"] == "claude-haiku-5-5"
    assert beta.kwargs is None


def test_execute_uses_beta_endpoint_for_fallback():
    client, ga, beta = fake_client(response())
    provider = ClaudeProvider(model="claude-opus-5-5", client=client)
    provider.execute(provider.payload(PROMPT))
    assert beta.kwargs["fallbacks"] == "default"
    assert ga.kwargs is None


def test_refusal_raises():
    details = SimpleNamespace(category="cyber", explanation="nope")
    client, _, _ = fake_client(response(stop_reason="refusal", stop_details=details))
    provider = ClaudeProvider(client=client)
    with pytest.raises(ProviderError, match=r"refusal.*cyber"):
        provider.execute(provider.payload(PROMPT))


def test_truncation_raises():
    client, _, _ = fake_client(response(stop_reason="max_tokens"))
    provider = ClaudeProvider(client=client)
    with pytest.raises(ProviderError, match="max_tokens"):
        provider.execute(provider.payload(PROMPT))


def test_workers_share_one_client(monkeypatch):
    """Several clients would each refresh the same single-use login token."""
    import threading
    import time
    from concurrent.futures import ThreadPoolExecutor

    created = []

    def slow_client():
        time.sleep(0.02)
        created.append(object())
        return created[-1]

    monkeypatch.setattr(anthropic, "Anthropic", slow_client)
    provider = ClaudeProvider()
    barrier = threading.Barrier(8)

    def get(_):
        barrier.wait()
        return provider.client

    with ThreadPoolExecutor(8) as pool:
        clients = list(pool.map(get, range(8)))
    assert len(created) == 1
    assert all(c is created[0] for c in clients)
