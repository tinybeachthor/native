"""Benchmark tests on a small synthetic corpus; the real one is not in the repository."""

import pytest
from typer.testing import CliRunner

from native.bench import report
from native.bench.calibrate import calibrate, rejected
from native.bench.corpus import load_firefox
from native.bench.fetch import DATASETS, firefox_checkouts
from native.bench.run import cost, prompt_sizes, score_run, score_source_copy, translate
from native.bench.score import corpus_chrf, rendered_text
from native.bench.seeded import MUTATIONS, measure
from native.bench.split import eligible, make_split, stratum
from native.cli import app
from native.fluent import extract_contract, parse_resource, serialize_entry
from native.locales import TARGET_LOCALES
from native.providers import CachedProvider, ResponseCache

from ..conftest import FIXTURES
from ..fakes import FakeProvider, locales_of

SOURCE = (FIXTURES / "browser.ftl").read_text()
TARGETS = {
    "en-GB": SOURCE,
    "es-ES": SOURCE.replace("Welcome to your new tab", "Bienvenido a su nueva pestaña"),
    "es-MX": "newtab-welcome = Te damos la bienvenida\n",
    "sk": (FIXTURES / "sk-browser.ftl").read_text(),
}


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    root = tmp_path_factory.mktemp("firefox")
    for folder, text in (("source", SOURCE), *((f"targets/{k}", v) for k, v in TARGETS.items())):
        path = root / folder / "browser" / "browser.ftl"
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
    return load_firefox(root)


def test_missing_corpus_says_how_to_get_it(tmp_path):
    with pytest.raises(FileNotFoundError, match="native bench fetch"):
        load_firefox(tmp_path)


def test_checkouts_are_pinned_to_commits():
    for checkout in firefox_checkouts().values():
        assert len(checkout.commit) == 40


def test_corpus_pairs_by_file_and_id(corpus):
    assert len(corpus.entries) == 15
    assert corpus.entries[0].key == "browser/browser.ftl:-brand-short-name"
    assert len(list(corpus.pairs("es-MX"))) == 1
    assert "-brand-short-name" in corpus.terms["sk-SK"]


def test_calibration_counts_applicable_references(corpus):
    stats = {(s.rule.id, s.locale): s for s in calibrate(corpus, ["en-GB", "sk-SK"])}
    coverage = stats[("ftl.plural.coverage", "sk-SK")]
    assert coverage.fired == []
    assert 0 < coverage.applicable < 15
    assert stats[("ftl.term.cases", "en-GB")].applicable == 0
    assert rejected(stats.values(), "sk-SK") == set()


def test_over_limit_only_for_error_rules(corpus):
    (first, *_) = [s for s in calibrate(corpus, ["sk-SK"]) if s.rule.id == "ftl.variables"]
    first.fired = [("k", "d")] * 5
    assert first.over_limit
    (warning, *_) = [s for s in calibrate(corpus, ["sk-SK"]) if s.rule.id == "ftl.accesskey"]
    warning.fired = [("k", "d")] * 5
    assert not warning.over_limit


def test_every_seeded_error_is_caught(corpus):
    stats = {s.mutation: s for s in measure(corpus, ["sk-SK"])}
    assert set(stats) == set(MUTATIONS)
    for s in stats.values():
        assert s.seeded > 0, s.mutation
        assert s.missed == [], s.mutation


def test_split_is_deterministic_and_disjoint(corpus):
    split = make_split(corpus)
    assert split == make_split(corpus)
    assert not set(split["dev"]) & set(split["test"])
    # Only messages with all four translations, and something actually translated.
    assert [e.source.id for e in eligible(corpus)] == ["newtab-welcome"]


def test_committed_splits_are_disjoint():
    dev, test = (
        set((DATASETS / f"firefox-{n}.ids").read_text().split("\n")) - {""} for n in ("dev", "test")
    )
    assert (len(dev), len(test)) == (300, 1000)
    assert not dev & test


def test_stratum(corpus):
    found = {e.source.id: stratum(e, extract_contract(e.source)) for e in corpus.entries}
    assert found["downloads-remaining"] == "plural"
    assert found["shortcut-hint"] == "select"
    assert found["update-restart"] == "term"
    assert found["newtab-welcome"] == "plain"


def test_rendered_text_ignores_form_and_access_keys(corpus):
    entries = {e.source.id: e for e in corpus.entries}
    bookmark = entries["bookmark-menu-item"]
    text = rendered_text(bookmark, bookmark.targets["sk-SK"], "sk-SK", corpus.terms["sk-SK"])
    assert text == "Pridať do záložiek\nPridať túto stránku do záložiek (Example)"
    reordered = bookmark.targets["sk-SK"].entry.clone()
    reordered.attributes.reverse()
    (unit,) = parse_resource(serialize_entry(reordered))
    assert rendered_text(bookmark, unit, "sk-SK", corpus.terms["sk-SK"]) == text
    assert corpus_chrf([text], [text]) == pytest.approx(100)
    assert corpus_chrf([""], [text]) == 0


def test_source_copy_baseline(corpus):
    entries = [e for e in corpus.entries if e.source.id.startswith(("downloads", "newtab"))]
    english = score_source_copy(corpus, entries, "en-GB")
    assert (english.chrf, english.accepted) == (pytest.approx(100), 2)
    slovak = score_source_copy(corpus, entries, "sk-SK")
    assert slovak.chrf < 50
    assert slovak.rules == {"ftl.plural.coverage": 1}


def test_scored_run_uses_human_terms_and_counts_repairs(corpus):
    entries = [e for e in corpus.entries if e.source.id in ("update-restart", "tabs-closed")]
    references = {e.source.id: e.targets["sk-SK"].source for e in entries}

    def respond(payload):
        uid = "update-restart" if "`update-restart`" in payload["user"] else "tabs-closed"
        text = references[uid]
        if uid == "tabs-closed" and "failed automated checks" not in payload["user"]:
            text = text.replace("        [few] { $count } karty sa zatvorili\n", "")
        return {code: text for code in locales_of(payload)}

    fake = FakeProvider(respond)
    run = translate(corpus, entries, ["sk-SK"], CachedProvider(fake, ResponseCache()), 2, 1)
    (update,) = [c for c in fake.calls if "`update-restart`" in c["user"]]
    assert "Term definitions in sk-SK" in update["user"]
    score = score_run(corpus, entries, run, "sk-SK")
    assert (score.first_pass, score.accepted) == (1, 2)
    assert score.chrf == pytest.approx(100)
    assert "| sk-SK | 2 | 100.0 | 1 (50.0%) | 2 (100.0%) |" in report.run_report(
        "s", "a", [score], {}
    )


def test_stability_compares_independent_samples(corpus):
    from native.bench.stability import compare

    entries = [e for e in corpus.entries if e.source.id in ("update-restart", "tabs-closed")]
    references = {e.source.id: e.targets["sk-SK"].source for e in entries}
    draws = iter(range(100))

    def respond(payload):
        uid = "update-restart" if "`update-restart`" in payload["user"] else "tabs-closed"
        text = references[uid]
        if uid == "update-restart" and next(draws) > 0:  # a different wording each draw
            text = text.replace("Reštartujte", "Spustite znova")
        return {code: text for code in locales_of(payload)}

    fake = FakeProvider(respond)
    cache = ResponseCache()
    runs = [
        translate(corpus, entries, ["sk-SK"], CachedProvider(fake, cache, sample=n), 2, 1)
        for n in (1, 2)
    ]
    assert len(fake.calls) == 4  # sample 2 is a new draw, not a cache hit
    result = compare(corpus, entries, runs, "sk-SK")
    assert (result.identical, result.status_changes) == (1, 0)
    assert result.pairwise_chrf < 100
    low, high = result.chrf_range
    assert high == pytest.approx(100) and low < high
    text = report.stability_report("s", "a", [result], {})
    assert "| sk-SK | 2 | 1 (50.0%) |" in text
    with pytest.raises(ValueError):
        compare(corpus, entries, runs[:1], "sk-SK")


def test_cost_and_prompt_sizes(corpus):
    usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000}
    assert cost(usage, "claude-haiku-5-5") == pytest.approx(0.6)
    assert cost({"cache_read_input_tokens": 1_000_000}, "claude-haiku-5-5") == pytest.approx(0.01)
    assert prompt_sizes(corpus, corpus.entries[1:2], TARGET_LOCALES)["requests"] == 1


def test_calibration_report(corpus):
    stats = calibrate(corpus, ["sk-SK"])
    text = report.calibration_report(stats, {"sk-SK": 15}, measure(corpus, ["sk-SK"]))
    assert "| sk-SK | 15 | 0 | 0.000% |" in text
    assert "| drop_closing_tag | `ftl.markup` | 1/1 |" in text


@pytest.mark.parametrize("args", [["--suite", "nope"], ["--arm", "nope"]])
def test_run_rejects_unknown_names(args):
    assert CliRunner().invoke(app, ["bench", "run", *args]).exit_code == 2


def test_paid_run_asks_first(corpus, monkeypatch):
    from native.bench import cli, split
    from native.providers.claude import ClaudeProvider

    def no_calls(self, payload):
        raise AssertionError("called the API without confirmation")

    monkeypatch.setattr(ClaudeProvider, "execute", no_calls)
    monkeypatch.setattr(cli, "_corpus", lambda: corpus)
    complete = [e for e in corpus.entries if set(e.targets) == set(TARGET_LOCALES)]
    monkeypatch.setattr(split, "load_split", lambda c, n: complete)
    result = CliRunner().invoke(app, ["bench", "run", "--arm", "haiku-low"], input="n\n")
    assert result.exit_code == 1
    assert "roughly $" in result.stdout
    result = CliRunner().invoke(app, ["bench", "run", "--arm", "haiku-low", "--estimate"])
    assert result.exit_code == 0
