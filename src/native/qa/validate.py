"""Run the QA rules on one translated entry."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from native.fluent import FluentParseError, Unit, extract_contract, parse_resource
from native.qa.model import RULES, CheckInput, Issue, Severity
from native.qa.structural import ID, PARSE


@dataclass(frozen=True)
class Validation:
    locale: str
    unit_id: str
    target: Unit | None
    """The parsed translation, or None if it isn't one valid entry with the right ID."""
    issues: tuple[Issue, ...]
    applicable: tuple[str, ...] = ()
    """IDs of the rules that had something to check."""

    @property
    def ftl(self) -> str | None:
        return self.target.source if self.target is not None else None

    @property
    def errors(self) -> tuple[Issue, ...]:
        return tuple(i for i in self.issues if i.severity is Severity.ERROR)

    @property
    def warnings(self) -> tuple[Issue, ...]:
        return tuple(i for i in self.issues if i.severity is Severity.WARNING)


def validate_unit(
    source: Unit,
    locale: str,
    target: Unit,
    term_defs: Mapping[str, Unit] | None = None,
    term_attribute_values: Mapping[str, tuple[str, ...]] | None = None,
) -> Validation:
    """Run every rule on a parsed translation of ``source``."""
    inp = CheckInput(
        source=source,
        source_contract=extract_contract(source),
        locale=locale,
        target=target,
        target_contract=extract_contract(target),
        term_defs=dict(term_defs or {}),
        term_attribute_values=dict(term_attribute_values or {}),
    )
    issues = [
        rule.issue(locale, source.id, detail)
        for rule in RULES
        if rule.check is not None
        for detail in rule.check(inp)
    ]
    applicable = tuple(
        r.id for r in RULES if r.check is not None and (r.applies is None or r.applies(inp))
    )
    return Validation(locale, source.id, target, tuple(issues), applicable)


def validate_text(
    source: Unit,
    locale: str,
    text: str | None,
    term_defs: Mapping[str, Unit] | None = None,
    term_attribute_values: Mapping[str, tuple[str, ...]] | None = None,
) -> Validation:
    """Parse model output for ``source`` and validate it."""

    def fail(rule, detail: str) -> Validation:
        return Validation(locale, source.id, None, (rule.issue(locale, source.id, detail),))

    if text is None or not text.strip():
        return fail(PARSE, "no entry was returned")
    try:
        units = parse_resource(text if text.endswith("\n") else text + "\n")
    except FluentParseError as err:
        details = "; ".join(f"line {i.line}: {i.code} {i.message}" for i in err.issues)
        return fail(PARSE, f"invalid Fluent ({details})")
    if len(units) != 1:
        return fail(PARSE, f"expected exactly one entry, got {len(units)}")
    (target,) = units
    if target.id != source.id:
        return fail(ID, f"the entry ID is {target.id!r}; it must be {source.id!r}")
    return validate_unit(source, locale, target, term_defs, term_attribute_values)
