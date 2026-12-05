"""Run the QA rules over human references: how often does each rule misfire? (plan 003)

Rates are per *applicable* entry. Over the whole corpus a plural rule could reject every
plural message and still look harmless, because few messages have plurals.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from native.bench.corpus import Corpus
from native.qa import RULES, Rule, Severity

MAX_RATE = 0.02
"""An error rule that fires on more of the references it applies to must be fixed or
become a warning (CLAUDE.md)."""


@dataclass
class RuleStats:
    rule: Rule
    locale: str
    applicable: int = 0
    fired: list[tuple[str, str]] = field(default_factory=list)
    """(entry key, first detail) of every reference the rule fired on."""

    @property
    def rate(self) -> float:
        return len(self.fired) / self.applicable if self.applicable else 0.0

    @property
    def over_limit(self) -> bool:
        return self.rule.severity is Severity.ERROR and self.rate > MAX_RATE


def calibrate(corpus: Corpus, locales: Sequence[str]) -> list[RuleStats]:
    stats = {
        (r.id, code): RuleStats(r, code) for r in RULES if r.check is not None for code in locales
    }
    for code in locales:
        for entry in corpus.pairs(code):
            validation = corpus.validate(entry, code)
            for rule_id in validation.applicable:
                stats[(rule_id, code)].applicable += 1
            first: dict[str, str] = {}
            for issue in validation.issues:
                first.setdefault(issue.rule_id, issue.detail)
            for rule_id, detail in first.items():
                stats[(rule_id, code)].fired.append((entry.key, detail))
    return list(stats.values())


def rejected(stats: Iterable[RuleStats], locale: str) -> set[str]:
    """Keys of references that at least one error rule rejects."""
    return {
        key
        for s in stats
        if s.locale == locale and s.rule.severity is Severity.ERROR
        for key, _ in s.fired
    }
