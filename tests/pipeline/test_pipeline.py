import json

import anthropic
import pytest

from native.fluent import parse_file, parse_resource
from native.locales import TARGET_LOCALES
from native.pipeline import RunAbortedError, Status, translate_units
from native.providers import CachedProvider, ProviderError, ResponseCache
from native.terms import term_attribute_values

from ..conftest import FIXTURES
from ..fakes import FakeProvider, api_error, echo_source, locales_of, source_of

UNITS = parse_file(FIXTURES / "browser.ftl")
SK = {u.id: u.source for u in parse_file(FIXTURES / "sk-terms.ftl")}

# Locales where the English source itself passes every structural rule (en and es share
# the plural categories one/other, and have no term case forms), so echoing it is valid.
ECHO_LOCALES = ("en-GB", "es-ES", "es-MX")
REPAIR_MARKER = "Your previous answer failed automated checks."


def run(respond=echo_source, cache=None, locales=ECHO_LOCALES, concurrency=1, **kwargs):
    fake = FakeProvider(respond)
    provider = CachedProvider(fake, cache if cache is not None else ResponseCache())
    result = translate_units(UNITS, locales, provider, concurrency=concurrency, **kwargs)
    return result, fake


def unit(result, unit_id):
    return next(u for u in result.units if u.unit_id == unit_id)


def calls_for(fake, unit_id, repair=None):
    calls = [c for c in fake.calls if f"Translate the Fluent entry `{unit_id}`" in c["user"]]
    if repair is not None:
        calls = [c for c in calls if (REPAIR_MARKER in c["user"]) is repair]
    return calls


def slovak(payload):
    """Echo the source, but give Slovak the hand-written sk-terms.ftl entries."""
    out = echo_source(payload)
    if "sk-SK" in out:
        entry_id = source_of(payload).split(" =", 1)[0]
        out["sk-SK"] = SK.get(entry_id, out["sk-SK"])
    return out


def test_echo_translation_succeeds_for_every_entry():
    result, fake = run()
    assert all(u.ok for u in result.units)
    assert [u.unit_id for u in result.units] == [u.id for u in UNITS]
    assert len(fake.calls) == len(UNITS)
    assert all(r.status is Status.OK for u in result.units for r in u.locales.values())


def test_resource_keeps_source_order():
    result, _ = run()
    text = result.resource("es-ES")
    assert text.index("-brand-short-name =") < text.index("newtab-welcome =")
    assert text.index("newtab-welcome =") < text.index("last-synced =")


def test_terms_are_translated_first_and_given_as_context():
    result, fake = run(slovak, locales=("es-ES", "sk-SK"))
    assert "`-brand-short-name`" in fake.calls[0]["user"]
    assert unit(result, "-brand-short-name").locales["sk-SK"].accepted
    (update,) = calls_for(fake, "update-restart")
    assert (
        "Term definitions in sk-SK:\n```ftl\n-brand-short-name =\n    { $case ->"
        in (update["user"])
    )
    (welcome,) = calls_for(fake, "newtab-welcome")
    assert "Term definitions" not in welcome["user"]


def test_rejected_term_is_not_context():
    def missing_cases(payload):
        out = echo_source(payload)
        if "entry `-brand-short-name`" in payload["user"]:
            out["sk-SK"] = (
                "-brand-short-name =\n    { $case ->\n       *[nom] Firefox\n"
                "        [gen] Firefoxu\n    }\n    .gender = masculine\n"
            )
        return out

    result, fake = run(missing_cases, locales=("sk-SK",))
    term = unit(result, "-brand-short-name").locales["sk-SK"]
    assert term.status is Status.NEEDS_REVIEW
    assert [i.rule_id for i in term.errors] == ["ftl.term.cases"]
    assert "-brand-short-name =" not in result.resource("sk-SK")
    (update,) = calls_for(fake, "update-restart")
    assert "Term definitions" not in update["user"]


def test_term_without_cases_is_accepted_with_a_warning():
    result, fake = run(locales=("sk-SK",))
    term = unit(result, "-brand-short-name").locales["sk-SK"]
    assert term.status is Status.WARNINGS
    assert [i.rule_id for i in term.warnings] == ["ftl.term.no-cases"]
    (update,) = calls_for(fake, "update-restart")
    assert "Term definitions in sk-SK" in update["user"]


def test_second_run_is_fully_cached_and_identical():
    cache = ResponseCache()
    first, _ = run(slovak, cache=cache, locales=TARGET_LOCALES)
    second, fake = run(slovak, cache=cache, locales=TARGET_LOCALES)
    assert fake.calls == []
    assert all(u.cached for u in second.units)
    assert [u.locales for u in second.units] == [u.locales for u in first.units]
    assert second.usage == {}
    assert second.total_usage == first.total_usage == first.usage


def test_concurrent_run_matches_sequential():
    sequential, _ = run(slovak, locales=TARGET_LOCALES, concurrency=1)
    concurrent, _ = run(slovak, locales=TARGET_LOCALES, concurrency=4)
    assert concurrent.report() == sequential.report()


def test_missing_id_is_added_without_a_repair_request():
    def respond(payload):
        out = echo_source(payload)
        if "`newtab-welcome`" not in payload["user"]:
            return out
        return {code: text.split(" = ", 1)[1] for code, text in out.items()}

    result, fake = run(respond)
    u = unit(result, "newtab-welcome")
    assert len(fake.calls) == len(UNITS)
    assert calls_for(fake, "newtab-welcome", repair=True) == []
    for locale in ECHO_LOCALES:
        r = u.locales[locale]
        assert (r.status, r.attempts, r.round) == (Status.WARNINGS, 1, 0)
        assert [i.rule_id for i in r.issues] == ["ftl.id.added"]
        assert r.ftl.startswith("newtab-welcome = ")


def test_wrong_id_is_repaired():
    def wrong_id_once(payload):
        out = echo_source(payload)
        if "`newtab-welcome`" in payload["user"] and REPAIR_MARKER not in payload["user"]:
            out["es-ES"] = "something-else = Hola\n"
        return out

    result, fake = run(wrong_id_once)
    welcome = unit(result, "newtab-welcome")
    assert welcome.ok
    assert (welcome.locales["es-ES"].round, welcome.locales["es-ES"].attempts) == (1, 2)
    assert welcome.locales["es-MX"].attempts == 1
    (repair,) = calls_for(fake, "newtab-welcome", repair=True)
    assert locales_of(repair) == ["es-ES"]
    assert "es-ES, previous entry:\n```ftl\nsomething-else = Hola\n```" in repair["user"]
    assert (
        "- [ftl.id] the entry ID is 'something-else'; it must be 'newtab-welcome'"
        in (repair["user"])
    )


def test_repair_prompt_keeps_system_prompt_and_restricts_locales():
    result, fake = run(slovak, locales=TARGET_LOCALES)
    (first,) = calls_for(fake, "tabs-closed", repair=False)
    (repair,) = calls_for(fake, "tabs-closed", repair=True)
    assert repair["system"] == first["system"]
    assert locales_of(repair) == ["sk-SK"]
    assert "Translate the Fluent entry `tabs-closed` into: sk-SK." in repair["user"]
    assert (
        "[ftl.plural.coverage] the plural select on $count in the value is missing few"
        in (repair["user"])
    )
    # Echo never fixes it: the best candidate is kept and marked for review.
    closed = unit(result, "tabs-closed").locales["sk-SK"]
    # A repair that returns the same entry again is not retried: the same request would
    # be answered from the cache with the same entry.
    assert (closed.status, closed.attempts, closed.round) == (Status.NEEDS_REVIEW, 2, 0)
    assert "tabs-closed =" not in result.resource("sk-SK")
    assert "tabs-closed =" in result.resource("es-ES")


def test_repair_fixes_slovak_plural():
    def fix_on_repair(payload):
        out = echo_source(payload)
        if REPAIR_MARKER in payload["user"] and "`downloads-remaining`" in payload["user"]:
            out["sk-SK"] = SK["downloads-remaining"]
        return out

    result, _ = run(fix_on_repair, locales=("sk-SK",))
    downloads = unit(result, "downloads-remaining").locales["sk-SK"]
    assert (downloads.status, downloads.round) == (Status.OK, 1)
    assert "[few] Zostávajú { $count } stiahnutia" in result.resource("sk-SK")


def test_worse_repair_keeps_the_better_candidate():
    def worse(payload):
        out = echo_source(payload)
        if "`tabs-closed`" in payload["user"] and REPAIR_MARKER in payload["user"]:
            out["sk-SK"] = "tabs-closed = { $n }\n"  # three errors instead of one
        return out

    result, _ = run(worse, locales=("sk-SK",))
    closed = unit(result, "tabs-closed").locales["sk-SK"]
    assert closed.round == 0
    assert [i.rule_id for i in closed.errors] == ["ftl.plural.coverage"]


CLOSED_SK = """\
tabs-closed =
    { $count ->
        [one] Zatvorená jedna karta
        [few] Zatvorené { $count } karty
       *[other] Zatvorených { $count } kariet
    }
"""


def test_second_repair_round_after_partial_fix():
    def two_steps(payload):
        out = echo_source(payload)
        if "`tabs-closed`" in payload["user"] and REPAIR_MARKER in payload["user"]:
            if "{ $cnt }" in payload["user"]:  # round 2 quotes round 1's entry
                out["sk-SK"] = CLOSED_SK
            else:  # round 1: plural fixed, but a variable renamed
                out["sk-SK"] = CLOSED_SK.replace("{ $count } karty", "{ $cnt } karty")
        return out

    result, fake = run(two_steps, locales=("sk-SK",))
    rounds = calls_for(fake, "tabs-closed", repair=True)
    assert len(rounds) == 2
    assert "[ftl.variables] unknown variable { $cnt }" in rounds[1]["user"]
    closed = unit(result, "tabs-closed").locales["sk-SK"]
    assert (closed.status, closed.round, closed.attempts) == (Status.OK, 2, 3)


def test_no_repair_rounds():
    result, fake = run(locales=("sk-SK",), repair_rounds=0)
    assert len(fake.calls) == len(UNITS)
    assert not unit(result, "tabs-closed").ok


def test_invalid_fluent_is_needs_review():
    def broken(payload):
        out = echo_source(payload)
        out["es-ES"] = source_of(payload).split("=")[0] + "= { $count"
        return out

    result, fake = run(broken)
    for u in result.units:
        es = u.locales["es-ES"]
        assert es.status is Status.NEEDS_REVIEW
        assert es.ftl is None
        assert es.attempts == 2  # the repair repeated the same output: no second round
        assert es.errors[0].rule_id == "ftl.parse"
        assert es.errors[0].detail.startswith("invalid Fluent")
    assert result.resource("es-ES") == ""
    assert len(fake.calls) == 2 * len(UNITS)


def test_missing_locale_in_response():
    def partial(payload):
        return {code: source_of(payload) for code in locales_of(payload) if code != "en-GB"}

    result, _ = run(partial)
    for u in result.units:
        (issue,) = u.locales["en-GB"].issues
        assert (issue.rule_id, issue.detail) == ("ftl.parse", "no entry was returned")


def test_provider_error_marks_unit_failed():
    def refuse(payload):
        if "`newtab-welcome`" in payload["user"]:
            raise ProviderError("refused")
        return echo_source(payload)

    result, _ = run(refuse)
    failed = [u for u in result.units if not u.ok]
    assert [u.unit_id for u in failed] == ["newtab-welcome"]
    assert failed[0].error == "ProviderError: refused"
    assert "newtab-welcome =" not in result.resource("es-ES")


def test_provider_error_during_repair_keeps_candidates():
    def refuse_repair(payload):
        if REPAIR_MARKER in payload["user"]:
            raise ProviderError("refused")
        return echo_source(payload)

    result, _ = run(refuse_repair, locales=("es-ES", "sk-SK"))
    closed = unit(result, "tabs-closed")
    assert closed.repair_error == "repair round 1: ProviderError: refused"
    assert closed.locales["es-ES"].accepted
    assert closed.locales["sk-SK"].status is Status.NEEDS_REVIEW


def test_fatal_error_during_repair_aborts():
    def no_credit_on_repair(payload):
        if REPAIR_MARKER in payload["user"]:
            raise api_error(anthropic.BadRequestError, 400, CREDIT)
        return echo_source(payload)

    with pytest.raises(RunAbortedError, match="on downloads-remaining"):
        run(no_credit_on_repair, locales=("sk-SK",))


def test_usage_sums_uncached_calls():
    result, fake = run(slovak, locales=TARGET_LOCALES)
    calls = len(fake.calls)
    assert calls > len(UNITS)  # repair rounds count too
    assert result.usage == {"input_tokens": 10 * calls, "output_tokens": 5 * calls}


def test_report_is_json_serialisable():
    result, _ = run(slovak, locales=TARGET_LOCALES)
    report = json.loads(json.dumps(result.report()))
    assert report["qa_version"] == "qa-v3"
    assert report["summary"]["es-ES"] == {"ok": len(UNITS), "warnings": 0, "needs_review": 0}
    sk = report["summary"]["sk-SK"]
    assert sum(sk.values()) == len(UNITS) and sk["needs_review"] > 0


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
        translate_units(UNITS, ECHO_LOCALES, CachedProvider(fake, ResponseCache()), 1)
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


@pytest.mark.parametrize("concurrency", [1, 4])
def test_login_failure_aborts_run(concurrency):
    def logged_out(payload):
        raise anthropic.WorkloadIdentityError(
            "user_oauth refresh failed", status_code=400, body={"error": "invalid_grant"}
        )

    provider = CachedProvider(FakeProvider(logged_out), ResponseCache())
    with pytest.raises(RunAbortedError, match=r"WorkloadIdentityError \(400\) on -brand"):
        translate_units(UNITS, ECHO_LOCALES, provider, concurrency=concurrency)
