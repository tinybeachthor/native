import anthropic
import pytest

from native.fluent import parse_file, parse_resource
from native.locales import TARGET_LOCALES
from native.pipeline import RunAbortedError, term_attribute_values, translate_units
from native.providers import CachedProvider, ProviderError, ResponseCache

from ..conftest import FIXTURES
from ..fakes import FakeProvider, api_error, echo_source, locales_of, source_of

UNITS = parse_file(FIXTURES / "browser.ftl")


def run(respond=echo_source, cache=None, locales=TARGET_LOCALES, concurrency=1):
    fake = FakeProvider(respond)
    provider = CachedProvider(fake, cache if cache is not None else ResponseCache())
    return translate_units(UNITS, locales, provider, concurrency=concurrency), fake


def test_echo_translation_succeeds_for_every_entry():
    result, fake = run()
    assert all(u.ok for u in result.units)
    assert [u.unit_id for u in result.units] == [u.id for u in UNITS]
    assert len(fake.calls) == len(UNITS)


def test_resource_keeps_source_order():
    result, _ = run()
    text = result.resource("sk-SK")
    assert text.index("-brand-short-name =") < text.index("newtab-welcome =")
    assert text.index("newtab-welcome =") < text.index("last-synced =")


def test_terms_are_translated_first_and_given_as_context():
    def slovak_term(payload):
        out = echo_source(payload)
        if "Translate the Fluent entry `-brand-short-name`" in payload["user"]:
            out["sk-SK"] = (
                "-brand-short-name =\n    { $case ->\n       *[nom] Firefox\n"
                "        [gen] Firefoxu\n    }\n    .gender = masculine\n"
            )
        return out

    _, fake = run(slovak_term)
    assert "`-brand-short-name`" in fake.calls[0]["user"]
    (update,) = [c for c in fake.calls if "`update-restart`" in c["user"]]
    assert (
        "Term definitions in sk-SK:\n```ftl\n-brand-short-name =\n    { $case ->"
        in (update["user"])
    )
    (welcome,) = [c for c in fake.calls if "`newtab-welcome`" in c["user"]]
    assert "Term definitions" not in welcome["user"]


def test_second_run_is_fully_cached_and_identical():
    cache = ResponseCache()
    first, _ = run(cache=cache)
    second, fake = run(cache=cache)
    assert fake.calls == []
    assert all(u.cached for u in second.units)
    assert second.resource("es-MX") == first.resource("es-MX")
    assert second.usage == {}


def test_concurrent_run_matches_sequential():
    sequential, _ = run(concurrency=1)
    concurrent, _ = run(concurrency=4)
    for code in TARGET_LOCALES:
        assert concurrent.resource(code) == sequential.resource(code)


def test_wrong_id_is_a_locale_error():
    def wrong_id(payload):
        out = echo_source(payload)
        out["es-ES"] = "something-else = Hola\n"
        return out

    result, _ = run(wrong_id)
    unit = result.units[1]
    assert unit.locales["es-ES"].error == "entry ID 'something-else' != 'newtab-welcome'"
    assert unit.locales["es-MX"].error is None
    assert "something-else" not in result.resource("es-ES")


def test_invalid_fluent_is_a_locale_error():
    def broken(payload):
        out = echo_source(payload)
        out["sk-SK"] = source_of(payload).split("=")[0] + "= { $count"
        return out

    result, _ = run(broken)
    assert all(u.locales["sk-SK"].error.startswith("invalid Fluent") for u in result.units)
    assert result.resource("sk-SK") == ""


def test_missing_locale_in_response():
    def partial(payload):
        return {code: source_of(payload) for code in locales_of(payload) if code != "en-GB"}

    result, _ = run(partial)
    assert all(u.locales["en-GB"].error == "missing from response" for u in result.units)


def test_provider_error_marks_unit_failed():
    def refuse(payload):
        if "`newtab-welcome`" in payload["user"]:
            raise ProviderError("refused")
        return echo_source(payload)

    result, _ = run(refuse)
    failed = [u for u in result.units if not u.ok]
    assert [u.unit_id for u in failed] == ["newtab-welcome"]
    assert failed[0].error == "ProviderError: refused"
    assert "newtab-welcome =" not in result.resource("sk-SK")


def test_usage_sums_uncached_calls():
    result, _ = run()
    assert result.usage == {"input_tokens": 10 * len(UNITS), "output_tokens": 5 * len(UNITS)}


CREDIT = "Your credit balance is too low to access the Anthropic API."


@pytest.mark.parametrize("concurrency", [1, 4])
@pytest.mark.parametrize(
    ("cls", "status"),
    [
        (anthropic.BadRequestError, 400),
        (anthropic.AuthenticationError, 401),
        (anthropic.PermissionDeniedError, 403),
        (anthropic.NotFoundError, 404),
    ],
)
def test_fatal_api_error_aborts_run(cls, status, concurrency):
    def fail(payload):
        raise api_error(cls, status, CREDIT)

    fake = FakeProvider(fail)
    provider = CachedProvider(fake, ResponseCache())
    with pytest.raises(RunAbortedError) as excinfo:
        translate_units(UNITS, TARGET_LOCALES, provider, concurrency=concurrency)

    # At most one in-flight request per worker; nothing new starts after the failure.
    assert len(fake.calls) <= concurrency
    err = excinfo.value
    assert err.unit_id == "-brand-short-name"  # the term batch runs first
    assert str(err) == (
        f"{cls.__name__} ({status}) on -brand-short-name: {CREDIT} [request_id=req_test]"
    )


def test_fatal_error_in_message_batch_aborts():
    def fail_on_message(payload):
        if "`newtab-welcome`" in payload["user"]:
            raise api_error(anthropic.BadRequestError, 400, CREDIT)
        return echo_source(payload)

    fake = FakeProvider(fail_on_message)
    with pytest.raises(RunAbortedError, match="on newtab-welcome"):
        translate_units(UNITS, TARGET_LOCALES, CachedProvider(fake, ResponseCache()), 1)
    assert len(fake.calls) == 2  # the term, then the failing message; nothing after


def test_retryable_api_error_fails_only_that_unit():
    def overloaded(payload):
        if "`newtab-welcome`" in payload["user"]:
            raise api_error(anthropic.InternalServerError, 529, "Overloaded")
        return echo_source(payload)

    result, _ = run(overloaded)
    failed = [u.unit_id for u in result.units if not u.ok]
    assert failed == ["newtab-welcome"]


def test_term_attribute_values_include_selector_keys():
    assert term_attribute_values(UNITS) == {
        "-brand-short-name": {"gender": ("feminine", "masculine")}
    }


def test_term_attribute_values_from_selectors_without_definition():
    # A message may select on a term defined in another file.
    units = parse_resource("msg = { -other.gender ->\n    [neuter] a\n   *[feminine] b\n }\n")
    assert term_attribute_values(units) == {"-other": {"gender": ("feminine", "neuter")}}


def test_term_prompt_receives_allowed_attribute_values():
    _, fake = run()
    term_call = fake.calls[0]
    assert "`-brand-short-name`" in term_call["user"]
    assert "  .gender: one of feminine, masculine" in term_call["user"]
