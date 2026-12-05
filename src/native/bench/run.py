"""Run one benchmark arm on a split and score it (plan 002)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from native.bench.corpus import Corpus, Entry
from native.bench.score import corpus_chrf, rendered_text
from native.bench.split import STRATA, stratum
from native.fluent import Unit, extract_contract, parse_resource
from native.pipeline import DEFAULT_REPAIR_ROUNDS, TranslationRun, translate_units
from native.prompts.translate import TranslationInput, build_prompt
from native.providers import CachedProvider
from native.qa import validate_unit

# US$ per million tokens: input, output (prompts up to 100K tokens).
PRICES = {"claude-haiku-5-5": (0.10, 0.50)}
CACHE_WRITE, CACHE_READ = 1.25, 0.10
"""Price of prompt-cache tokens relative to input tokens."""


@dataclass(frozen=True)
class LocaleScore:
    locale: str
    entries: int
    chrf: float
    chrf_by_stratum: dict[str, float]
    first_pass: int
    """Entries whose first translation had no QA errors."""
    accepted: int
    """Entries without QA errors after repair."""
    rules: dict[str, int]
    """Issues left after repair, by rule."""


def hypotheses(
    corpus: Corpus, entries: Sequence[Entry], units: Sequence[Unit | None], locale: str
) -> list[str]:
    """Rendered text of each translation; a missing one renders as empty."""
    terms = corpus.terms[locale]
    return [
        rendered_text(e, u, locale, terms) if u is not None else ""
        for e, u in zip(entries, units, strict=True)
    ]


def run_units(run: TranslationRun, locale: str) -> list[Unit | None]:
    """Each entry's best candidate in ``locale``, including ``needs_review`` ones."""
    units: list[Unit | None] = []
    for result in run.units:
        loc = result.locales.get(locale)
        units.append(parse_resource(loc.ftl)[0] if loc is not None and loc.ftl else None)
    return units


def _score(
    entries: Sequence[Entry],
    locale: str,
    units: Sequence[Unit | None],
    corpus: Corpus,
    first_pass: int,
    accepted: int,
    rules: Counter,
) -> LocaleScore:
    terms = corpus.terms[locale]
    refs = [rendered_text(e, e.targets[locale], locale, terms) for e in entries]
    hyps = hypotheses(corpus, entries, units, locale)
    strata = [stratum(e, extract_contract(e.source)) for e in entries]
    by_stratum = {}
    for name in STRATA:
        picked = [i for i, s in enumerate(strata) if s == name]
        if picked:
            by_stratum[name] = corpus_chrf([hyps[i] for i in picked], [refs[i] for i in picked])
    return LocaleScore(
        locale, len(entries), corpus_chrf(hyps, refs), by_stratum, first_pass, accepted,
        dict(sorted(rules.items())),
    )  # fmt: skip


def score_source_copy(corpus: Corpus, entries: Sequence[Entry], locale: str) -> LocaleScore:
    """Baseline: the untranslated source."""
    rules: Counter = Counter()
    accepted = 0
    for e in entries:
        result = validate_unit(e.source, locale, e.source, corpus.terms[locale])
        accepted += not result.errors
        rules.update(i.rule_id for i in result.issues)
    units = [e.source for e in entries]
    return _score(entries, locale, units, corpus, accepted, accepted, rules)


def translate(
    corpus: Corpus,
    entries: Sequence[Entry],
    locales: Sequence[str],
    provider: CachedProvider,
    repair_rounds: int = DEFAULT_REPAIR_ROUNDS,
    concurrency: int = 4,
) -> TranslationRun:
    """Translate with the human term definitions as context, like a termbase would."""
    units = [e.source for e in entries]
    return translate_units(
        units, locales, provider, concurrency, repair_rounds, known_terms=corpus.terms
    )


def score_run(
    corpus: Corpus, entries: Sequence[Entry], run: TranslationRun, locale: str
) -> LocaleScore:
    """Score every best candidate, including ``needs_review`` ones; a locale with no
    parseable candidate scores as empty."""
    rules: Counter = Counter()
    first_pass = accepted = 0
    for result in run.units:
        loc = result.locales.get(locale)
        if loc is None:
            rules["(no response)"] += 1
            continue
        accepted += loc.accepted
        first_pass += loc.accepted and loc.attempts == 1
        rules.update(i.rule_id for i in loc.issues)
    return _score(entries, locale, run_units(run, locale), corpus, first_pass, accepted, rules)


def cost(usage: dict[str, int], model: str) -> float:
    """US$ for a run's token usage."""
    price_in, price_out = PRICES[model]
    tokens_in = (
        usage.get("input_tokens", 0)
        + CACHE_WRITE * usage.get("cache_creation_input_tokens", 0)
        + CACHE_READ * usage.get("cache_read_input_tokens", 0)
    )
    return (tokens_in * price_in + usage.get("output_tokens", 0) * price_out) / 1e6


def prompt_sizes(corpus: Corpus, entries: Sequence[Entry], locales: Sequence[str]) -> dict:
    """Characters the first round sends and the references a good answer resembles."""
    user = output = 0
    system = ""
    for e in entries:
        contract = extract_contract(e.source)
        ids = sorted({t.id for t in contract.terms})
        context = {
            c: [corpus.terms[c][i].source for i in ids if i in corpus.terms[c]] for c in locales
        }
        prompt = build_prompt(TranslationInput(e.source, contract, tuple(locales), context, {}))
        system = prompt.system
        user += len(prompt.user)
        output += sum(len(e.targets[c].source) for c in locales)
    return {"requests": len(entries), "system": len(system), "user": user, "output": output}
