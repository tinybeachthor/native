"""Render Fluent entries with sample arguments (``fluent.runtime``).

QA rules use this to check that a translation formats without runtime errors for every
plural category of its locale, and later rules (spelling, grammar) check the rendered
strings. Everything here is deterministic: sample values are fixed (no clock), and the
order of argument sets follows the order of the locale's plural examples.
"""

from __future__ import annotations

import re
import warnings
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from fluent.runtime import FluentBundle, FluentResource

from native.fluent.contract import Contract, extract_contract
from native.fluent.parse import Unit, UnitKind
from native.locales import get_locale

# fluent.runtime ignores DATETIME() options such as ``day`` that browsers support.
warnings.filterwarnings("ignore", message="FluentDateType option .* is not yet supported")

# Functions Firefox adds to Fluent. The value only has to be fixed: "other" makes a select
# on PLATFORM() take its default variant.
_FUNCTIONS = {"PLATFORM": lambda: "other"}


class VarType(StrEnum):
    NUMBER = "number"
    STRING = "string"
    DATE = "date"


# Firefox documents variables in the entry comment: "$count (Number) - number of tabs".
_COMMENT_TYPE_RE = re.compile(r"^\s*\$([A-Za-z][\w-]*)\s*\((\w+)\)", re.M)
_COMMENT_TYPES = {
    "number": VarType.NUMBER,
    "string": VarType.STRING,
    "date": VarType.DATE,
    "datetime": VarType.DATE,
}

SAMPLE_STRING = "Example"
SAMPLE_DATE = datetime(2026, 1, 15, 9, 30)
_PROBE_ID = "native-render-probe"
_STUB_VALUE = "native-stub"


def variable_types(contracts: Iterable[Contract], comment: str | None = None) -> dict[str, VarType]:
    """Type of every variable used in ``contracts``.

    ``DATETIME()`` means a date. Otherwise a ``$name (Type)`` comment decides, then
    ``NUMBER()`` or a plural select on the variable means a number. Everything else is
    a string.
    """
    declared = {
        name: _COMMENT_TYPES[kind.lower()]
        for name, kind in _COMMENT_TYPE_RE.findall(comment or "")
        if kind.lower() in _COMMENT_TYPES
    }
    types: dict[str, VarType] = {}
    for contract in contracts:
        plural_vars = {s.variable for s in contract.plural_selects}
        for var in contract.variables:
            if "DATETIME" in var.functions:
                inferred = VarType.DATE  # even if the comment says Number (a timestamp)
            elif var.name in declared:
                inferred = declared[var.name]
            elif "NUMBER" in var.functions or var.name in plural_vars:
                inferred = VarType.NUMBER
            else:
                inferred = VarType.STRING
            # A number in one contract stays a number (a target may add a plural select).
            if types.get(var.name) is not VarType.NUMBER:
                types[var.name] = inferred
    return dict(sorted(types.items()))


def sample_numbers(locale: str) -> tuple[int | float, ...]:
    """Two integers and one decimal (where they exist) per plural category of ``locale``,
    from its CLDR examples.

    Decimals are floats: ``fluent.runtime`` picks the wrong plural category for
    ``Decimal`` arguments.
    """
    numbers: list[int | float] = []
    for _, examples in get_locale(locale).plurals.examples:
        ints = [int(t) for t in examples if t.isdigit()]
        decimals = [float(t) for t in examples if "." in t]
        numbers += [v for v in (*ints[:2], *decimals[:1]) if v not in numbers]
    return tuple(numbers)


def sample_arguments(types: Mapping[str, VarType], locale: str) -> list[dict[str, object]]:
    """Argument sets: a base set, then each number variable through every sample number."""
    numbers = sample_numbers(locale)
    base: dict[str, object] = {}
    for name, kind in types.items():
        if kind is VarType.NUMBER:
            base[name] = numbers[0]
        elif kind is VarType.DATE:
            base[name] = SAMPLE_DATE
        else:
            base[name] = SAMPLE_STRING
    sets = [base]
    for name, kind in types.items():
        if kind is not VarType.NUMBER:
            continue
        for value in numbers[1:]:
            sets.append({**base, name: value})
    return sets


@dataclass(frozen=True)
class Rendering:
    path: str
    """``value``, ``.label``, or for a term ``-id`` / ``-id(case: "gen")``."""
    args: tuple[tuple[str, str], ...]
    text: str
    errors: tuple[str, ...]

    def describe_args(self) -> str:
        return ", ".join(f"${k}={v}" for k, v in self.args) or "no arguments"


def _stubs(contract: Contract, known: set[str]) -> list[str]:
    """Placeholder definitions for referenced terms and messages we don't have."""
    attrs: dict[str, set[str]] = {}
    for term in contract.terms:
        attrs.setdefault(term.id, set())
        if term.attribute:
            attrs[term.id].add(term.attribute)
    for ref in contract.message_refs:
        name, _, attr = ref.partition(".")
        attrs.setdefault(name, set())
        if attr:
            attrs[name].add(attr)
    out = []
    for entry_id in sorted(attrs):
        if entry_id in known:
            continue
        lines = [f"{entry_id} = {entry_id.lstrip('-')}"]
        lines += [f"    .{a} = {_STUB_VALUE}" for a in sorted(attrs[entry_id])]
        out.append("\n".join(lines))
    return out


def _needed(unit: Unit, context: Sequence[Unit]) -> list[Unit]:
    """The context entries ``unit`` references, directly or through each other."""
    available = {c.id: c for c in context if c.id != unit.id}
    needed: dict[str, Unit] = {}
    queue = [unit]
    while queue:
        contract = extract_contract(queue.pop())
        refs = [t.id for t in contract.terms]
        refs += [r.partition(".")[0] for r in contract.message_refs]
        for ref in refs:
            if ref in available and ref not in needed:
                needed[ref] = available[ref]
                queue.append(available[ref])
    return [needed[i] for i in sorted(needed)]


def _bundle(unit: Unit, locale: str, context: Sequence[Unit], extra: str = "") -> FluentBundle:
    context = _needed(unit, context)
    known = {c.id for c in context} | {unit.id}
    contracts = [extract_contract(unit), *(extract_contract(c) for c in context)]
    stubs = [s for contract in contracts for s in _stubs(contract, known)]
    parts = [*(c.source for c in context), *dict.fromkeys(stubs), unit.source, extra]
    bundle = FluentBundle([locale], functions=_FUNCTIONS, use_isolating=False)
    bundle.add_resource(FluentResource("\n".join(parts) + "\n"))
    return bundle


def _term_probes(unit: Unit) -> list[str]:
    """Placeables that exercise a term: the bare reference and each parameter variant."""
    probes = [f"{{ {unit.id} }}"]
    for select in extract_contract(unit).selects:
        if select.path != "value" or select.depth != 0 or not select.variable:
            continue
        for key in select.keys:
            probes.append(f'{{ {unit.id}({select.variable}: "{key}") }}')
    return probes


def _format(bundle: FluentBundle, pattern, args: Mapping[str, object]) -> tuple[str, tuple]:
    try:
        text, errors = bundle.format_pattern(pattern, dict(args))
    except RecursionError:  # fluent.runtime only detects direct cycles between patterns
        return "", ("RecursionError: the entry references itself",)
    return text, tuple(dict.fromkeys(f"{type(e).__name__}: {e}" for e in errors))


def render_unit(
    unit: Unit,
    locale: str,
    types: Mapping[str, VarType],
    context: Sequence[Unit] = (),
) -> list[Rendering]:
    """Render every pattern of ``unit`` for every sample argument set.

    ``context`` holds other entries of the same locale (e.g. term definitions) that the
    unit may reference; anything else it references is stubbed, so missing context
    never shows up as a rendering error.
    """
    if unit.kind is UnitKind.TERM:
        probes = _term_probes(unit)
        probe_source = "\n".join(f"{_PROBE_ID}-{i} = {p}" for i, p in enumerate(probes))
        bundle = _bundle(unit, locale, context, probe_source)
        out = []
        for i, probe in enumerate(probes):
            text, errors = _format(bundle, bundle.get_message(f"{_PROBE_ID}-{i}").value, {})
            out.append(Rendering(probe.strip("{} "), (), text, errors))
        return out

    bundle = _bundle(unit, locale, context)
    message = bundle.get_message(unit.id)
    patterns = []
    if message.value is not None:
        patterns.append(("value", message.value))
    patterns += [(f".{name}", value) for name, value in message.attributes.items()]

    out = []
    for args in sample_arguments(types, locale):
        shown = tuple((k, _show(v)) for k, v in args.items())
        for path, pattern in patterns:
            text, errors = _format(bundle, pattern, args)
            out.append(Rendering(path, shown, text, errors))
    return out


def _show(value: object) -> str:
    return value.isoformat() if isinstance(value, datetime) else str(value)
