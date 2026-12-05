"""Issue model and rule registry for deterministic QA (plan 003)."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any

from native.fluent import Contract, Unit

QA_VERSION = "qa-v3"
"""Bump when a rule changes what it reports. ``qa-v2`` is the first version calibrated on
the Firefox references (``bench/reports/``); ``qa-v3`` adds ``ftl.id.added`` (a missing
``id =`` is put back, with a warning, instead of costing a repair request). Repair
prompts quote issue details, so a rule change naturally gives repair rounds new cache
keys."""


class Severity(StrEnum):
    ERROR = "error"
    """Blocks acceptance: the entry is repaired or marked ``needs_review``."""
    WARNING = "warning"
    """Logged and surfaced; the entry is still used."""


@dataclass(frozen=True)
class Issue:
    rule_id: str
    severity: Severity
    locale: str
    unit_id: str
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def __str__(self) -> str:
        return f"[{self.rule_id}] {self.detail}"


@dataclass(frozen=True)
class CheckInput:
    """Everything a rule may look at. Rules are pure functions of this."""

    source: Unit
    source_contract: Contract
    locale: str
    target: Unit
    target_contract: Contract
    term_defs: Mapping[str, Unit] = field(default_factory=dict)
    """Target-locale term definitions by ID (``-brand-short-name``), where known."""
    term_attribute_values: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """For a term: attribute name -> allowed values (keys that selectors match on)."""


Check = Callable[[CheckInput], Iterable[str]]


@dataclass(frozen=True)
class Rule:
    id: str
    severity: Severity
    description: str
    check: Check | None = None
    """None for rules applied while parsing the target (``ftl.parse``, ``ftl.id``)."""
    applies: Callable[[CheckInput], bool] | None = None
    """Whether the rule has anything to check; None means always. Only used to measure
    how often a rule fires, so it must be true whenever ``check`` can yield."""

    def issue(self, locale: str, unit_id: str, detail: str) -> Issue:
        return Issue(self.id, self.severity, locale, unit_id, detail)


RULES: list[Rule] = []
"""Every registered rule, in the order they run and report."""


def register(rule: Rule) -> Rule:
    if any(r.id == rule.id for r in RULES):
        raise ValueError(f"Duplicate QA rule {rule.id!r}")
    RULES.append(rule)
    return rule


def rule(
    rule_id: str,
    severity: Severity,
    description: str,
    applies: Callable[[CheckInput], bool] | None = None,
) -> Callable[[Check], Check]:
    """Register ``check`` as a rule. A check yields one human-readable detail per issue."""

    def decorate(check: Check) -> Check:
        register(Rule(rule_id, severity, description, check, applies))
        return check

    return decorate
