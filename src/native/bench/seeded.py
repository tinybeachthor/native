"""Seeded errors: damage human translations on purpose and see if QA notices (plan 002).

Each mutation breaks one thing and names the rule that must report it. This measures
recall on the mechanical errors the rules were written for, not on unforeseen ones.
Mutations edit the AST, never FTL text.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field

from fluent.syntax import ast, visitor

from native.bench.corpus import Corpus, Entry
from native.fluent import Unit, UnitKind, extract_contract, plain_text, serialize_entry
from native.locales import get_locale
from native.qa import validate_text

Mutate = Callable[[ast.Message | ast.Term, Unit, str], bool]
"""Damage the (cloned) entry in place; False if the mutation doesn't apply to it."""


def _walk(node: ast.BaseNode, kind: type) -> list:
    found = []

    class Collect(visitor.Visitor):
        def generic_visit(self, n):
            if isinstance(n, kind):
                found.append(n)
            super().generic_visit(n)

    Collect().visit(node)
    return found


def _replace_placeables(entry, matches: Callable[[ast.Expression], bool]) -> int:
    """Turn every matching placeable into plain text."""
    count = 0
    for pattern in _walk(entry, ast.Pattern):
        for i, element in enumerate(pattern.elements):
            if isinstance(element, ast.Placeable) and matches(element.expression):
                pattern.elements[i] = ast.TextElement("xyz")
                count += 1
    return count


def rename_variable(entry, unit: Unit, locale: str) -> bool:
    names = sorted(extract_contract(unit).variable_names)
    if not names or unit.kind is UnitKind.TERM:
        return False
    for ref in _walk(entry, ast.VariableReference):
        if ref.id.name == names[0]:
            ref.id.name = f"{names[0]}X"
    return True


def drop_variable(entry, unit: Unit, locale: str) -> bool:
    contract = extract_contract(unit)
    plain = [v.name for v in contract.variables if not v.as_selector and not v.functions]
    return bool(plain) and bool(
        _replace_placeables(
            entry, lambda e: isinstance(e, ast.VariableReference) and e.id.name == plain[0]
        )
    )


def drop_function(entry, unit: Unit, locale: str) -> bool:
    changed = False
    for placeable in _walk(entry, ast.Placeable):
        call = placeable.expression
        if isinstance(call, ast.FunctionReference) and call.arguments.positional:
            placeable.expression = call.arguments.positional[0]
            changed = True
    selectors = [s.selector for s in _walk(entry, ast.SelectExpression)]
    used_as_selector = any(
        isinstance(s, ast.FunctionReference) and s.arguments.positional for s in selectors
    )
    return changed and not used_as_selector


def unknown_function(entry, unit: Unit, locale: str) -> bool:
    calls = [c for c in _walk(entry, ast.FunctionReference) if c.id.name in ("NUMBER", "DATETIME")]
    for call in calls:
        call.id.name = "FORMAT"
    return bool(calls)


def drop_term(entry, unit: Unit, locale: str) -> bool:
    return bool(_replace_placeables(entry, lambda e: isinstance(e, ast.TermReference)))


def wrong_case(entry, unit: Unit, locale: str) -> bool:
    for ref in _walk(entry, ast.TermReference):
        for arg in ref.arguments.named if ref.arguments else ():
            if arg.name.name == "case":
                arg.value = ast.StringLiteral("abl")
                return True
    return False


def drop_attribute(entry, unit: Unit, locale: str) -> bool:
    if unit.kind is UnitKind.TERM or len(entry.attributes) + (entry.value is not None) < 2:
        return False
    return bool(entry.attributes) and entry.attributes.pop() is not None


def _plural_selects(entry, unit: Unit) -> Iterator[ast.SelectExpression]:
    variables = {s.variable for s in extract_contract(unit).plural_selects}
    for select in _walk(entry, ast.SelectExpression):
        names = {r.id.name for r in _walk(select.selector, ast.VariableReference)}
        if names & variables:
            yield select


def key_is_exactly_covered(key: ast.Identifier | ast.NumberLiteral, select) -> bool:
    exact = {v.key.value for v in select.variants if isinstance(v.key, ast.NumberLiteral)}
    return isinstance(key, ast.Identifier) and key.name == "one" and "1" in exact


def drop_plural_category(entry, unit: Unit, locale: str) -> bool:
    required = get_locale(locale).plurals.required
    for select in _plural_selects(entry, unit):
        for variant in select.variants:
            key = variant.key
            if key_is_exactly_covered(key, select):
                continue  # [1] next to [one]: dropping [one] changes nothing
            if not variant.default and isinstance(key, ast.Identifier) and key.name in required:
                select.variants.remove(variant)
                return True
    return False


def wrong_plural_category(entry, unit: Unit, locale: str) -> bool:
    for select in _plural_selects(entry, unit):
        for variant in select.variants:
            if not variant.default and isinstance(variant.key, ast.Identifier):
                variant.key.name = "two"  # valid CLDR, but not in any of our locales
                return True
    return False


def change_select_key(entry, unit: Unit, locale: str) -> bool:
    others = [s for s in extract_contract(unit).selects if s.kind == "other"]
    if not others or unit.kind is UnitKind.TERM:  # a term's $case select has its own rule
        return False
    for select in _walk(entry, ast.SelectExpression):
        keys = [v.key.name for v in select.variants if isinstance(v.key, ast.Identifier)]
        if tuple(keys) == others[0].keys:
            next(v for v in select.variants if not v.default).key.name = "xyz"
            return True
    return False


def drop_closing_tag(entry, unit: Unit, locale: str) -> bool:
    for tag in extract_contract(unit).markup:
        if tag.startswith("</"):
            for element in reversed(_walk(entry, ast.TextElement)):
                if tag in element.value:
                    element.value = element.value.replace(tag, "", 1)
                    return True
    return False


def wrong_accesskey(entry, unit: Unit, locale: str) -> bool:
    if entry.value is None and all(a.id.name != "label" for a in entry.attributes):
        return False
    for attribute in entry.attributes:
        if attribute.id.name == "accesskey" and plain_text(attribute.value):
            attribute.value = ast.Pattern([ast.TextElement("§")])
            return True
    return False


MUTATIONS: dict[str, tuple[Mutate, str]] = {
    f.__name__: (f, rule)
    for f, rule in (
        (rename_variable, "ftl.variables"),
        (drop_variable, "ftl.variables"),
        (drop_function, "ftl.functions"),
        (unknown_function, "ftl.render"),
        (drop_term, "ftl.terms"),
        (wrong_case, "ftl.term.arguments"),
        (drop_attribute, "ftl.attributes"),
        (drop_plural_category, "ftl.plural.coverage"),
        (wrong_plural_category, "ftl.plural.categories"),
        (change_select_key, "ftl.select"),
        (drop_closing_tag, "ftl.markup"),
        (wrong_accesskey, "ftl.accesskey"),
    )
}


@dataclass
class RecallStats:
    mutation: str
    rule_id: str
    locale: str
    seeded: int = 0
    missed: list[tuple[str, str]] = field(default_factory=list)
    """(entry key, damaged FTL) of every seeded error the rule did not report."""

    @property
    def recall(self) -> float:
        return 1 - len(self.missed) / self.seeded if self.seeded else 0.0


def _order(entry: Entry) -> str:
    return hashlib.sha256(entry.key.encode()).hexdigest()


def measure(corpus: Corpus, locales: Sequence[str], per_mutation: int = 200) -> list[RecallStats]:
    """Seed up to ``per_mutation`` errors of each kind per locale into references that
    the target rule does not already reject."""
    out = []
    for code in locales:
        entries = sorted(corpus.pairs(code), key=_order)
        for name, (mutate, rule_id) in MUTATIONS.items():
            stats = RecallStats(name, rule_id, code)
            for entry in entries:
                if stats.seeded >= per_mutation:
                    break
                reference = entry.targets[code]
                damaged = reference.entry.clone()
                if not mutate(damaged, reference, code):
                    continue
                if any(i.rule_id.startswith(rule_id) for i in corpus.validate(entry, code).issues):
                    continue
                stats.seeded += 1
                text = serialize_entry(damaged)
                found = validate_text(
                    entry.source,
                    code,
                    text,
                    corpus.terms[code],
                    corpus.term_attribute_values.get(entry.source.id, {}),
                )
                # ftl.term.arguments.unused counts: the term has no cases to choose from.
                if not any(i.rule_id.startswith(rule_id) for i in found.issues):
                    stats.missed.append((entry.key, text))
            out.append(stats)
    return out
