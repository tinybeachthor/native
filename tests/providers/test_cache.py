import pytest

from native.providers import (
    CachedProvider,
    CacheMissError,
    Prompt,
    ProviderError,
    ResponseCache,
    cache_key,
)

from ..fakes import FakeProvider

SCHEMA = {"type": "object", "properties": {"translations": {"required": ["sk-SK"]}}}


def prompt(user: str = "Source (en-US):\n```ftl\nhello = Hello\n```") -> Prompt:
    return Prompt(version="test-v1", system="sys", user=user, schema=SCHEMA)


def test_key_ignores_dict_order_but_not_content():
    assert cache_key("p", {"a": 1, "b": 2}) == cache_key("p", {"b": 2, "a": 1})
    assert cache_key("p", {"a": 1}) != cache_key("p", {"a": 2})
    assert cache_key("p", {"a": 1}) != cache_key("q", {"a": 1})


def test_sample_one_is_the_normal_key():
    assert cache_key("p", {"a": 1}, 1) == cache_key("p", {"a": 1})
    assert cache_key("p", {"a": 1}, 2) != cache_key("p", {"a": 1})
    assert cache_key("p", {"a": 1}, 2) != cache_key("p", {"a": 1}, 3)


def test_samples_are_separate_draws():
    fake = FakeProvider()
    cache = ResponseCache()
    CachedProvider(fake, cache).complete(prompt())
    second = CachedProvider(fake, cache, sample=2).complete(prompt())
    again = CachedProvider(fake, cache, sample=2).complete(prompt())
    assert len(fake.calls) == 2
    assert not second.cached
    assert again.cached


def test_same_prompt_calls_provider_once():
    fake = FakeProvider()
    provider = CachedProvider(fake, ResponseCache())
    first = provider.complete(prompt())
    second = provider.complete(prompt())
    assert len(fake.calls) == 1
    assert not first.cached
    assert second.cached
    assert second.text == first.text


def test_different_prompt_is_a_new_key():
    fake = FakeProvider()
    provider = CachedProvider(fake, ResponseCache())
    provider.complete(prompt())
    provider.complete(prompt("Source (en-US):\n```ftl\nbye = Bye\n```"))
    assert len(fake.calls) == 2


def test_cache_persists_on_disk(tmp_path):
    path = tmp_path / "cache.sqlite"
    CachedProvider(FakeProvider(), ResponseCache(path)).complete(prompt())

    fake = FakeProvider()
    result = CachedProvider(fake, ResponseCache(path)).complete(prompt())
    assert result.cached
    assert fake.calls == []


def test_offline_miss_raises():
    provider = CachedProvider(FakeProvider(), ResponseCache(), offline=True)
    with pytest.raises(CacheMissError):
        provider.complete(prompt())


def test_errors_are_not_cached():
    def fail(payload):
        raise ProviderError("refused")

    cache = ResponseCache()
    with pytest.raises(ProviderError):
        CachedProvider(FakeProvider(fail), cache).complete(prompt())
    assert len(cache) == 0
