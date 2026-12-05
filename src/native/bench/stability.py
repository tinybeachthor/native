"""Run-to-run stability: how much independent draws of the same arm differ (plan 002).

The response cache makes the service deterministic, so this measures what changes when
the cache is bypassed (a new prompt version, model or termbase), and how large a score
difference between arms must be before it is more than sampling noise.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations
from statistics import mean

from native.bench.corpus import Corpus, Entry
from native.bench.run import LocaleScore, hypotheses, run_units, score_run
from native.bench.score import corpus_chrf
from native.pipeline import TranslationRun


@dataclass(frozen=True)
class LocaleStability:
    locale: str
    entries: int
    identical: int
    """Entries whose final FTL is byte-identical in every sample."""
    pairwise_chrf: float
    """Mean chrF++ of one sample against another, over every ordered pair."""
    status_changes: int
    """Entries that pass QA in some samples and not in others."""
    scores: tuple[LocaleScore, ...]
    """One per sample, against the human references."""

    @property
    def chrf_range(self) -> tuple[float, float]:
        values = [s.chrf for s in self.scores]
        return min(values), max(values)


def compare(
    corpus: Corpus, entries: Sequence[Entry], runs: Sequence[TranslationRun], locale: str
) -> LocaleStability:
    """Compare two or more runs of the same entries, one per sample."""
    if len(runs) < 2:
        raise ValueError("Stability needs at least two samples")
    finals = [[r.locales[locale].ftl if locale in r.locales else None for r in run.units]
              for run in runs]  # fmt: skip
    identical = sum(len(set(column)) == 1 for column in zip(*finals, strict=True))
    accepted = [
        [locale in r.locales and r.locales[locale].accepted for r in run.units] for run in runs
    ]
    status_changes = sum(len(set(column)) > 1 for column in zip(*accepted, strict=True))
    hyps = [hypotheses(corpus, entries, run_units(run, locale), locale) for run in runs]
    pairwise = mean(
        corpus_chrf(hyps[a], hyps[b]) for i, j in combinations(range(len(runs)), 2)
        for a, b in ((i, j), (j, i))
    )  # fmt: skip
    return LocaleStability(
        locale,
        len(entries),
        identical,
        pairwise,
        status_changes,
        tuple(score_run(corpus, entries, run, locale) for run in runs),
    )
