"""Extract the *contract* of a Fluent message: everything a translation must preserve.

The contract is derived from the source (en-US) AST and is used twice:

* rendered into the translation prompt, so the model knows which variables, terms,
  attributes, markup and plural categories it has to produce;
* compared against the parsed translation by the structural QA rules (plan 003).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any

from fluent.syntax import ast
from fluent.syntax.serializer import serialize_expression

from native.fluent.parse import Unit, UnitKind
from native.locales import CLDR_PLURAL_CATEGORIES, get_locale


class SelectKind(StrEnum):
    PLURAL = "plural"
    """Selector is a number-like variable and keys are CLDR plural categories."""
    TERM_ATTRIBUTE = "term_attribute"
    """Selector is a term attribute, e.g. ``-brand-name.gender``."""
    OTHER = "other"
    """Any other select, e.g. on a string variable such as ``$platform``."""


@dataclass(frozen=True)
class VariableUse:
    name: str
    """Variable name without the ``$``."""
    functions: tuple[str, ...] = ()
    """Functions the variable is passed to (``NUMBER``, ``DATETIME``), sorted."""
    as_selector: bool = False


@dataclass(frozen=True)
class TermUse:
    id: str
    """Term ID including the dash, e.g. ``-brand-short-name``."""
    attribute: str | None = None
    arguments: tuple[tuple[str, str], ...] = ()
    """Named arguments, e.g. ``(("case", "gen"),)``."""


@dataclass(frozen=True)
class SelectInfo:
    path: str
    """``value`` or ``.attribute-name`` the select expression lives in."""
    selector: str
    """Selector as FTL, e.g. ``$count`` or ``NUMBER($n)`` or ``-brand.gender``."""
    kind: SelectKind
    keys: tuple[str, ...]
    default: str
    depth: int
    """Nesting depth: 0 for a top-level select, 1 for a select inside a variant, …"""
    variable: str | None = None
    """Variable the selector reads: ``count`` for ``$count`` and ``NUMBER($count, …)``."""
    shows_variable: bool = False
    """Some variant displays ``variable``, so its wording must agree with the number."""
    decimals: bool = False
    """Selector is ``NUMBER()`` with fraction-digit options, so it can see decimals."""


@dataclass(frozen=True)
class Contract:
    id: str
    kind: UnitKind
    has_value: bool
    attributes: tuple[str, ...]
    variables: tuple[VariableUse, ...]
    terms: tuple[TermUse, ...]
    message_refs: tuple[str, ...]
    selects: tuple[SelectInfo, ...]
    markup: tuple[str, ...]
    """Inline markup tags in order of appearance, normalised (see ``_normalise_tag``)."""

    @property
    def variable_names(self) -> frozenset[str]:
        return frozenset(v.name for v in self.variables)

    @property
    def plural_selects(self) -> tuple[SelectInfo, ...]:
        return tuple(s for s in self.selects if s.kind is SelectKind.PLURAL)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PluralRequirement:
    path: str
    variable: str | None
    selector: str
    required: tuple[str, ...]
    optional: tuple[str, ...]


@dataclass(frozen=True)
class TargetContract:
    """A source contract specialised for one target locale."""

    locale: str
    contract: Contract
    plurals: tuple[PluralRequirement, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --- extraction -----------------------------------------------------------------------

_TAG_RE = re.compile(r"<(/?)([A-Za-z][\w-]*)((?:\s[^<>]*?)?)\s*(/?)>")
_L10N_NAME_RE = re.compile(r"""data-l10n-name\s*=\s*(["'])(.*?)\1""")


def _normalise_tag(match: re.Match[str]) -> str:
    """Keep only what a translation must preserve: tag name and ``data-l10n-name``."""
    closing, name, attrs, self_closing = match.groups()
    if closing:
        return f"</{name.lower()}>"
    l10n = _L10N_NAME_RE.search(attrs or "")
    attr = f' data-l10n-name="{l10n.group(2)}"' if l10n else ""
    return f"<{name.lower()}{attr}{' /' if self_closing else ''}>"


# Firefox strings also contain text that only looks like a tag, such as "<anonymous>" or
# "<no label>", which translators rightly translate.
_HTML_ELEMENTS = frozenset(
    """a abbr b bdi bdo br button cite code dd del details dfn div dl dt em h1 h2 h3 h4 h5 h6
    hr i img input ins kbd label li mark ol option p pre q s samp select small span strong
    sub summary sup table tbody td th thead time tr u ul var wbr""".split()  # noqa: SIM905
)


def _is_markup(match: re.Match[str]) -> bool:
    name = match.group(2).lower()
    # Custom elements contain a dash; a data-l10n-name marks any element as markup.
    return name in _HTML_ELEMENTS or "-" in name or bool(_L10N_NAME_RE.search(match.group(3) or ""))


def markup_tags(text: str) -> list[str]:
    """Normalised inline markup tags in ``text``, in order."""
    return [_normalise_tag(m) for m in _TAG_RE.finditer(text) if _is_markup(m)]


def _variant_key(key: ast.Identifier | ast.NumberLiteral) -> str:
    return key.name if isinstance(key, ast.Identifier) else key.value


class _Collector:
    def __init__(self) -> None:
        self.variables: dict[str, tuple[set[str], bool]] = {}
        self.terms: set[TermUse] = set()
        self.message_refs: set[str] = set()
        self.selects: list[SelectInfo] = []
        self.markup: list[str] = []

    def _add_variable(self, name: str, function: str | None = None, selector: bool = False):
        functions, as_selector = self.variables.get(name, (set(), False))
        if function:
            functions.add(function)
        self.variables[name] = (functions, as_selector or selector)

    # Patterns ------------------------------------------------------------------------

    def pattern(self, pattern: ast.Pattern | None, path: str, depth: int) -> None:
        if pattern is None:
            return
        for element in pattern.elements:
            if isinstance(element, ast.TextElement):
                self.markup.extend(markup_tags(element.value))
            else:
                self.expression(element.expression, path, depth)

    # Expressions ---------------------------------------------------------------------

    def expression(self, expr: ast.Expression, path: str, depth: int) -> None:
        match expr:
            case ast.Placeable():
                self.expression(expr.expression, path, depth)
            case ast.SelectExpression():
                self.select(expr, path, depth)
            case ast.VariableReference():
                self._add_variable(expr.id.name)
            case ast.FunctionReference():
                self.call_arguments(expr.arguments, path, depth, function=expr.id.name)
            case ast.TermReference():
                self.terms.add(
                    TermUse(
                        id=f"-{expr.id.name}",
                        attribute=expr.attribute.name if expr.attribute else None,
                        arguments=self.named_arguments(expr.arguments),
                    )
                )
                if expr.arguments:
                    self.call_arguments(expr.arguments, path, depth)
            case ast.MessageReference():
                ref = expr.id.name + (f".{expr.attribute.name}" if expr.attribute else "")
                self.message_refs.add(ref)
            case ast.StringLiteral() | ast.NumberLiteral():
                pass
            case _:  # pragma: no cover - defensive, the AST is closed
                raise TypeError(f"Unexpected Fluent expression: {type(expr).__name__}")

    def call_arguments(
        self, args: ast.CallArguments, path: str, depth: int, function: str | None = None
    ) -> None:
        for arg in args.positional:
            if isinstance(arg, ast.VariableReference):
                self._add_variable(arg.id.name, function=function)
            else:
                self.expression(arg, path, depth)
        # Named argument values are literals by the Fluent grammar.

    @staticmethod
    def named_arguments(args: ast.CallArguments | None) -> tuple[tuple[str, str], ...]:
        if not args:
            return ()
        return tuple(sorted((a.name.name, _literal_text(a.value)) for a in args.named))

    def select(self, expr: ast.SelectExpression, path: str, depth: int) -> None:
        selector = expr.selector
        variable: str | None = None
        number_like = False
        decimals = False

        if isinstance(selector, ast.VariableReference):
            variable = selector.id.name
            number_like = True
            self._add_variable(variable, selector=True)
        elif isinstance(selector, ast.FunctionReference):
            positional = selector.arguments.positional
            first = positional[0] if positional else None
            if selector.id.name == "NUMBER" and isinstance(first, ast.VariableReference):
                variable = first.id.name
                number_like = True
                decimals = _shows_fraction_digits(selector.arguments)
                self._add_variable(variable, function="NUMBER", selector=True)
            else:
                self.expression(selector, path, depth)
        else:
            self.expression(selector, path, depth)

        keys = tuple(_variant_key(v.key) for v in expr.variants)
        default = next(_variant_key(v.key) for v in expr.variants if v.default)
        named_keys = {k for k, v in zip(keys, expr.variants, strict=True) if _is_identifier(v)}

        if isinstance(selector, ast.TermReference) and selector.attribute:
            kind = SelectKind.TERM_ATTRIBUTE
        elif number_like and named_keys <= CLDR_PLURAL_CATEGORIES:
            kind = SelectKind.PLURAL
        else:
            kind = SelectKind.OTHER

        self.selects.append(
            SelectInfo(
                path=path,
                selector=serialize_expression(selector),
                kind=kind,
                keys=keys,
                default=default,
                depth=depth,
                variable=variable,
                shows_variable=any(_displays(v.value, variable) for v in expr.variants),
                decimals=decimals,
            )
        )
        for variant in expr.variants:
            self.pattern(variant.value, path, depth + 1)


def _displays(pattern: ast.Pattern, variable: str | None) -> bool:
    """Whether ``pattern`` can show ``variable``, directly or formatted."""

    def shows(expr: ast.Expression) -> bool:
        match expr:
            case ast.Placeable():
                return shows(expr.expression)
            case ast.VariableReference():
                return expr.id.name == variable
            case ast.FunctionReference():
                return any(shows(arg) for arg in expr.arguments.positional)
            case ast.SelectExpression():
                return any(_displays(v.value, variable) for v in expr.variants)
        return False

    return any(shows(e.expression) for e in pattern.elements if isinstance(e, ast.Placeable))


_FRACTION_OPTIONS = ("minimumFractionDigits", "maximumFractionDigits")


def _shows_fraction_digits(args: ast.CallArguments) -> bool:
    for arg in args.named:
        if (
            arg.name.name in _FRACTION_OPTIONS
            and isinstance(arg.value, ast.NumberLiteral)
            and float(arg.value.value) > 0
        ):
            return True
    return False


def _literal_text(literal: ast.StringLiteral | ast.NumberLiteral) -> str:
    """Unescaped string value, or the number exactly as written (``1`` not ``1.0``)."""
    if isinstance(literal, ast.StringLiteral):
        return literal.parse()["value"]
    return literal.value


def _is_identifier(variant: ast.Variant) -> bool:
    return isinstance(variant.key, ast.Identifier)


def _patterns(entry: ast.Message | ast.Term) -> Iterator[tuple[str, ast.Pattern | None]]:
    yield "value", entry.value
    for attribute in entry.attributes:
        yield f".{attribute.id.name}", attribute.value


def extract_contract(unit: Unit) -> Contract:
    """Build the source contract for a unit."""
    collector = _Collector()
    for path, pattern in _patterns(unit.entry):
        collector.pattern(pattern, path, depth=0)

    return Contract(
        id=unit.id,
        kind=unit.kind,
        has_value=unit.entry.value is not None,
        attributes=tuple(a.id.name for a in unit.entry.attributes),
        variables=tuple(
            VariableUse(name=name, functions=tuple(sorted(functions)), as_selector=as_selector)
            for name, (functions, as_selector) in sorted(collector.variables.items())
        ),
        terms=tuple(sorted(collector.terms, key=lambda t: (t.id, t.attribute or "", t.arguments))),
        message_refs=tuple(sorted(collector.message_refs)),
        selects=tuple(collector.selects),
        markup=tuple(collector.markup),
    )


def target_contract(contract: Contract, locale: str) -> TargetContract:
    """Specialise a source contract for a target locale (plural categories etc.)."""
    target = get_locale(locale)
    plurals = tuple(
        PluralRequirement(
            path=s.path,
            variable=s.variable,
            selector=s.selector,
            required=target.plurals.required,
            optional=target.plurals.optional,
        )
        for s in contract.plural_selects
    )
    return TargetContract(locale=target.code, contract=contract, plurals=plurals)
