"""Perturbation analysis (plan 005, experiment E1): free blast radius and the paid probe."""

from collections import Counter

import pytest
from typer.testing import CliRunner

from native.bench import report
from native.bench.corpus import load_firefox
from native.bench.perturb import (
    BUG_REF,
    PERTURBATIONS,
    PROBES,
    RunInputs,
    compare_probe,
    pending,
    plan_probe,
    requests,
    run_probe,
    survey,
    wilson,
)
from native.cli import app
from native.fluent import UnitKind, parse_file
from native.locales import TARGET_LOCALES
from native.pipeline import translate_units
from native.providers import CachedProvider, ResponseCache, cache_key

from ..conftest import FIXTURES
from ..fakes import FakeProvider, locales_of
from .test_bench import SOURCE, TARGETS

FAKE = FakeProvider()


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    root = tmp_path_factory.mktemp("firefox")
    for folder, text in (("source", SOURCE), *((f"targets/{k}", v) for k, v in TARGETS.items())):
        path = root / folder / "browser" / "browser.ftl"
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
    return load_firefox(root)


@pytest.fixture(scope="module")
def units():
    return parse_file(FIXTURES / "browser.ftl")


@pytest.fixture(scope="module")
def blasts(units):
    """Production-style run of the fixture: the term is translated along with the messages."""
    inputs = RunInputs.from_units(units, "browser.ftl")
    return {b.name: b for b in survey(inputs, TARGET_LOCALES, FAKE)}


def test_edits_that_never_reach_a_prompt_rekey_nothing(blasts):
    assert blasts["reorder"].rekeyed == ()
    assert blasts["unrelated-term"].rekeyed == ()
    assert blasts["unrelated-term"].edited == 1  # it was edited; no request noticed


def test_comment_edits_rekey_the_prompts_that_contain_them(units, blasts):
    assert blasts["edit-one-comment"].rekeyed == ("last-synced",)
    biggest = Counter(u.group_comment for u in units if u.group_comment).most_common(1)[0][1]
    assert len(blasts["group-comment"].rekeyed) == biggest > 1
    assert len(blasts["resource-comment"].rekeyed) == len(units)
    messages = [u for u in units if u.kind is UnitKind.MESSAGE]
    assert len(blasts["bug-ref"].rekeyed) == len(messages)
    assert len(blasts["comment-space"].rekeyed) == sum(1 for u in messages if u.comment)


def test_one_edit_can_reach_the_messages_that_use_a_term(blasts):
    # A new variant on a term attribute changes the term's allowed values, so the term is
    # translated again, and its new definition is in every prompt that references it.
    cascade = {"-brand-short-name", "update-restart", "brand-updated"}
    assert blasts["edit-term-selector"].edited == 1
    assert set(blasts["edit-term-selector"].rekeyed) == cascade
    assert set(blasts["edit-term-definition"].rekeyed) == cascade


def test_a_benchmark_run_has_fixed_terms_so_nothing_cascades(corpus):
    messages = [e for e in corpus.entries if e.source.kind is UnitKind.MESSAGE]
    inputs = RunInputs.from_entries(messages, corpus.terms)
    found = {b.name: b for b in survey(inputs, TARGET_LOCALES, FAKE)}
    assert found["edit-term-selector"].rekeyed == ("brand-updated",)
    assert set(found["edit-term-definition"].rekeyed) == {"update-restart", "brand-updated"}
    assert found["edit-term-definition"].edited == 1


def test_inputs_without_the_thing_to_edit_are_not_applicable(units):
    plain = [u for u in units if u.id == "newtab-welcome"]
    found = {b.name: b for b in survey(RunInputs.from_units(plain), TARGET_LOCALES, FAKE)}
    assert not found["edit-term-selector"].applicable
    assert not found["edit-term-definition"].applicable
    assert found["comment-space"].rekeyed == ("newtab-welcome",)  # the one comment there is


def test_request_keys_are_the_keys_the_pipeline_sends(units):
    """The analysis must build the prompts the pipeline builds, or its counts mean nothing."""
    fake = FakeProvider()
    provider = CachedProvider(fake, ResponseCache())
    translate_units(units, ["en-GB"], provider, concurrency=1, repair_rounds=0)
    sent = {cache_key(fake.name, payload) for payload in fake.calls}
    built = requests(RunInputs.from_units(units), ["en-GB"], fake)
    assert len(built) == len(units)
    # These two prompts hold the term's translation, which the analysis stands in for.
    standins = {"update-restart", "brand-updated"}
    exact = {r.key for uid, r in built.items() if uid not in standins}
    assert len(exact) == len(units) - len(standins)
    assert exact <= sent


def test_terms_are_requested_without_definitions_even_when_some_are_known():
    from native.fluent import parse_resource

    units = parse_resource("-brand = Fx\n-product = { -brand } Pro\n")
    known = {"sk-SK": {"-brand": units[0]}}
    fake = FakeProvider()
    provider = CachedProvider(fake, ResponseCache())
    translate_units(units, ["sk-SK"], provider, concurrency=1, repair_rounds=0, known_terms=known)
    sent = {cache_key(fake.name, payload) for payload in fake.calls}
    inputs = RunInputs(tuple(units), ("", ""), known)
    built = requests(inputs, ["sk-SK"], fake)
    assert {built["-brand"].key, built["-product"].key} <= sent
    assert "Term definitions" not in built["-product"].prompt.user


def test_wilson_interval():
    low, high = wilson(50, 100)
    assert (round(low, 3), round(high, 3)) == (0.404, 0.596)
    assert wilson(0, 0) == (0.0, 1.0)
    assert wilson(10, 10)[1] == 1.0 and wilson(0, 10)[0] == 0.0


def test_only_probes_can_be_measured(corpus):
    assert PROBES == ("bug-ref", "comment-space")  # keep in step with the CLI help
    assert not PERTURBATIONS["reorder"].probe
    with pytest.raises(ValueError, match="not a probe"):
        plan_probe(corpus, corpus.entries, "reorder", ["sk-SK"], FAKE)


def test_a_probe_leaves_out_requests_it_does_not_change(corpus):
    entries = [e for e in corpus.entries if e.source.id in ("update-restart", "tabs-closed")]
    plan = plan_probe(corpus, entries, "comment-space", ["sk-SK"], FAKE)
    assert [e.source.id for e in plan.entries] == ["tabs-closed"]  # update-restart has no comment
    assert plan.total == 2
    only_uncommented = [e for e in entries if e.source.id == "update-restart"]
    assert plan_probe(corpus, only_uncommented, "comment-space", ["sk-SK"], FAKE) is None


def _sentence_fake(corpus):
    """A model that answers with the human reference, and rewords one entry if it sees the edit."""
    references = {e.source.id: e.targets["sk-SK"].source for e in corpus.entries}

    def respond(payload):
        uid = next(i for i in references if f"`{i}`" in payload["user"])
        text = references[uid]
        if BUG_REF in payload["user"] and uid == "update-restart":
            text = text.replace("Reštartujte", "Spustite znova")
        return {code: text for code in locales_of(payload)}

    return FakeProvider(respond)


def test_a_probe_shows_a_model_that_reads_the_edit(corpus):
    entries = [e for e in corpus.entries if e.source.id in ("update-restart", "tabs-closed")]
    fake = _sentence_fake(corpus)
    cache = ResponseCache()

    def provider_for(sample):
        return CachedProvider(fake, cache, sample=sample)

    plan = plan_probe(corpus, entries, "bug-ref", ["sk-SK"], fake)
    assert len(plan.entries) == 2  # both gain a comment line
    todo = pending(plan, provider_for)
    assert {arm: len(p) for arm, p in todo.items()} == {
        "unchanged, draw 1": 2,
        "unchanged, draw 2": 2,
        "perturbed, draw 1": 2,
    }

    runs = run_probe(plan, provider_for, ["sk-SK"], repair_rounds=0, concurrency=1)
    assert not runs.incomplete()
    assert len(fake.calls) == 6  # three arms of two requests; nothing was a cache hit
    assert all(not v for v in pending(plan, provider_for).values())

    result = compare_probe(corpus, plan, runs, "sk-SK")
    assert result.entries == 2
    assert result.control.identical == 2  # the same request, drawn again, gave the same answer
    assert result.perturbed.identical == 1  # `update-restart` moved
    assert result.perturbed.pairwise_chrf < result.control.pairwise_chrf

    text = report.perturb_report("firefox-dev", "haiku-low", plan, [result], {})
    assert "perturbation `bug-ref`" in text
    assert "| sk-SK | 2 | 2 (100%;" in text
    assert "Requests changed: 2 of 2" in text


# --- CLI ----------------------------------------------------------------------------------


def test_blast_needs_exactly_one_input():
    runner = CliRunner()
    assert runner.invoke(app, ["bench", "blast"]).exit_code == 2
    both = ["bench", "blast", "--suite", "firefox-dev", "--ftl", str(FIXTURES / "browser.ftl")]
    assert runner.invoke(app, both).exit_code == 2
    assert runner.invoke(app, ["bench", "blast", "--ftl", "x", "--arm", "nope"]).exit_code == 2


def test_blast_on_a_file_is_free_and_writes_a_report(tmp_path, monkeypatch):
    from native.providers.claude import ClaudeProvider

    def no_calls(self, payload):
        raise AssertionError("blast must not call the API")

    monkeypatch.setattr(ClaudeProvider, "execute", no_calls)
    monkeypatch.setattr(report, "REPORTS", tmp_path)
    result = CliRunner().invoke(app, ["bench", "blast", "--ftl", str(FIXTURES / "browser.ftl")])
    assert result.exit_code == 0, result.output
    assert "reorder: 0/15 re-keyed (0 edited)" in result.stdout
    assert "edit-term-selector: 3/15 re-keyed (1 edited)" in result.stdout
    text = (tmp_path / "blast-radius-browser.md").read_text()
    assert "| `edit-term-selector` |" in text
    assert "| `-brand-short-name` | 2 |" in text


def test_blast_reports_unparseable_files(tmp_path):
    bad = tmp_path / "bad.ftl"
    bad.write_text("this is not fluent\n")
    result = CliRunner().invoke(app, ["bench", "blast", "--ftl", str(bad)])
    assert result.exit_code == 1


def test_perturb_rejects_unknown_names():
    runner = CliRunner()
    for args in (["--suite", "nope"], ["--arm", "nope"], ["--probe", "reorder"]):
        assert runner.invoke(app, ["bench", "perturb", *args]).exit_code == 2


def test_perturb_estimates_for_free_and_asks_before_spending(corpus, monkeypatch, tmp_path):
    from native.bench import cli, split
    from native.providers.claude import ClaudeProvider

    def no_calls(self, payload):
        raise AssertionError("called the API without confirmation")

    monkeypatch.setattr(ClaudeProvider, "execute", no_calls)
    monkeypatch.setattr(cli, "_corpus", lambda: corpus)
    complete = [e for e in corpus.entries if set(e.targets) == set(TARGET_LOCALES)]
    monkeypatch.setattr(split, "load_split", lambda c, n: complete)
    cache = tmp_path / "cache.sqlite"
    args = ["bench", "perturb", "--cache", str(cache)]

    estimate = CliRunner().invoke(app, [*args, "--estimate"])
    assert estimate.exit_code == 0, estimate.output
    assert "roughly $" in estimate.stdout
    assert "unchanged, draw 2: 1 of 1 not cached" in estimate.stdout
    assert not cache.exists()  # looking must not create the cache

    declined = CliRunner().invoke(app, args, input="n\n")
    assert declined.exit_code == 1
    assert "Run it?" in declined.stdout
