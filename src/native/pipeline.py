"""Translation pipeline (M1): parse → contract → prompt → cached provider → parse output.

Terms are translated before messages, and each message's prompt includes the target
definitions of the terms it references (e.g. Slovak case forms). Those definitions are
therefore part of the message's cache key: re-translating a term re-translates the
messages that use it.

Validation beyond "the output parses and has the right ID" arrives with the QA rules
in M2 (plan 003).
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import anthropic
from fluent.syntax import ast

from native.fluent import (
    FluentParseError,
    SelectKind,
    Unit,
    UnitKind,
    extract_contract,
    parse_resource,
)
from native.prompts.translate import TranslationInput, build_prompt
from native.providers import CachedProvider, CacheMissError, ProviderError

# Errors that say nothing about one particular message: bad credentials, no credit,
# no access to the model, or a request shape the API rejects. Every message's request
# has the same shape, so the next one would fail identically — stop the run instead.
FATAL_API_ERRORS = (
    anthropic.AuthenticationError,
    anthropic.PermissionDeniedError,
    anthropic.NotFoundError,
    anthropic.BadRequestError,
)


class RunAbortedError(RuntimeError):
    """A fatal API error stopped the run; no results should be written."""

    def __init__(self, unit_id: str, cause: anthropic.APIStatusError):
        self.unit_id = unit_id
        self.cause = cause
        self.request_id = getattr(cause, "request_id", None)
        message = cause.message
        if isinstance(cause.body, dict) and isinstance(cause.body.get("error"), dict):
            message = cause.body["error"].get("message", message)
        super().__init__(
            f"{type(cause).__name__} ({cause.status_code}) on {unit_id}: {message}"
            + (f" [request_id={self.request_id}]" if self.request_id else "")
        )


@dataclass(frozen=True)
class LocaleResult:
    locale: str
    ftl: str | None
    """Canonical FTL of the translated entry, or None on error."""
    error: str | None = None


@dataclass(frozen=True)
class UnitResult:
    unit_id: str
    kind: UnitKind
    locales: dict[str, LocaleResult] = field(default_factory=dict)
    error: str | None = None
    """Provider-level error: no locale could be produced."""
    cached: bool = False
    model: str | None = None
    usage: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.error is None and all(r.error is None for r in self.locales.values())


@dataclass(frozen=True)
class TranslationRun:
    locales: tuple[str, ...]
    units: tuple[UnitResult, ...]

    def resource(self, locale: str) -> str:
        """FTL file for ``locale`` with every successful entry, in source order.

        Failed entries are left out so Fluent falls back to the source locale for them.
        """
        entries = [
            r.locales[locale].ftl
            for r in self.units
            if locale in r.locales and r.locales[locale].ftl is not None
        ]
        return "\n".join(entries)

    @property
    def usage(self) -> dict[str, int]:
        total: dict[str, int] = {}
        for unit in self.units:
            if unit.cached:
                continue
            for k, v in unit.usage.items():
                total[k] = total.get(k, 0) + v
        return total


def parse_translation(unit: Unit, locale: str, ftl: str) -> LocaleResult:
    """Check that model output is exactly one valid entry with the unit's ID."""
    try:
        parsed = parse_resource(ftl if ftl.endswith("\n") else ftl + "\n")
    except FluentParseError as err:
        return LocaleResult(locale, None, f"invalid Fluent: {err}")
    if len(parsed) != 1:
        return LocaleResult(locale, None, f"expected 1 entry, got {len(parsed)}")
    (entry,) = parsed
    if entry.id != unit.id:
        return LocaleResult(locale, None, f"entry ID {entry.id!r} != {unit.id!r}")
    return LocaleResult(locale, entry.source)


def term_attribute_values(units: Sequence[Unit]) -> dict[str, dict[str, tuple[str, ...]]]:
    """Allowed values for each term attribute: the source value plus every key that a
    select on that attribute (``{ -term.attr -> [key] … }``) uses anywhere in ``units``.

    Translations must keep these values verbatim, otherwise selects stop matching.
    """
    values: dict[str, dict[str, set[str]]] = {}
    for unit in units:
        if unit.kind is UnitKind.TERM:
            for attribute in unit.entry.attributes:
                text = _plain_text(attribute.value)
                bucket = values.setdefault(unit.id, {}).setdefault(attribute.id.name, set())
                if text:
                    bucket.add(text)
        for select in extract_contract(unit).selects:
            if select.kind is SelectKind.TERM_ATTRIBUTE:
                term_id, attr = select.selector.split(".", 1)
                values.setdefault(term_id, {}).setdefault(attr, set()).update(select.keys)
    return {
        term_id: {attr: tuple(sorted(keys)) for attr, keys in attrs.items()}
        for term_id, attrs in values.items()
    }


def _plain_text(pattern: ast.Pattern | None) -> str | None:
    if pattern is None or not all(isinstance(e, ast.TextElement) for e in pattern.elements):
        return None
    return "".join(e.value for e in pattern.elements).strip() or None


def _translate_unit(
    provider: CachedProvider,
    unit: Unit,
    locales: tuple[str, ...],
    term_defs: dict[str, dict[str, str]],
    attr_values: dict[str, dict[str, tuple[str, ...]]],
) -> UnitResult:
    contract = extract_contract(unit)
    referenced = sorted({t.id for t in contract.terms})
    term_context = {
        code: [term_defs[code][tid] for tid in referenced if tid in term_defs.get(code, {})]
        for code in locales
    }
    allowed = attr_values.get(unit.id, {}) if unit.kind is UnitKind.TERM else {}
    prompt = build_prompt(TranslationInput(unit, contract, locales, term_context, allowed))

    try:
        result = provider.complete(prompt)
        data = json.loads(result.text)["translations"]
    except FATAL_API_ERRORS:
        raise  # handled by _run_batch: aborts the whole run
    except (ProviderError, CacheMissError, anthropic.APIError) as err:
        return UnitResult(unit.id, unit.kind, error=f"{type(err).__name__}: {err}")
    except (json.JSONDecodeError, KeyError, TypeError) as err:
        return UnitResult(unit.id, unit.kind, error=f"malformed response: {err}")

    per_locale = {}
    for code in locales:
        if not isinstance(data.get(code), str):
            per_locale[code] = LocaleResult(code, None, "missing from response")
        else:
            per_locale[code] = parse_translation(unit, code, data[code])
    return UnitResult(
        unit.id,
        unit.kind,
        locales=per_locale,
        cached=result.cached,
        model=result.model,
        usage=result.usage,
    )


def _run_batch(
    provider: CachedProvider,
    units: Sequence[Unit],
    locales: tuple[str, ...],
    term_defs: dict[str, dict[str, str]],
    attr_values: dict[str, dict[str, tuple[str, ...]]],
    concurrency: int,
) -> list[UnitResult]:
    """Translate units; on the first fatal API error, start no new requests and abort."""
    aborted = threading.Event()
    first_error: list[tuple[str, anthropic.APIStatusError]] = []
    lock = threading.Lock()

    def one(unit: Unit) -> UnitResult | None:
        if aborted.is_set():
            return None
        try:
            return _translate_unit(provider, unit, locales, term_defs, attr_values)
        except FATAL_API_ERRORS as err:
            with lock:
                if not first_error:
                    first_error.append((unit.id, err))
            aborted.set()
            return None

    if concurrency <= 1:
        results = [one(u) for u in units]
    else:
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            results = list(pool.map(one, units))

    if first_error:
        unit_id, err = first_error[0]
        raise RunAbortedError(unit_id, err)
    return [r for r in results if r is not None]


def translate_units(
    units: Iterable[Unit],
    locales: Sequence[str],
    provider: CachedProvider,
    concurrency: int = 4,
) -> TranslationRun:
    """Translate units. Raises :class:`RunAbortedError` on a fatal API error."""
    units = list(units)
    locales = tuple(locales)

    terms = [u for u in units if u.kind is UnitKind.TERM]
    messages = [u for u in units if u.kind is UnitKind.MESSAGE]

    attr_values = term_attribute_values(units)
    term_results = _run_batch(provider, terms, locales, {}, attr_values, concurrency)
    term_defs: dict[str, dict[str, str]] = {code: {} for code in locales}
    for r in term_results:
        for code, loc in r.locales.items():
            if loc.ftl is not None:
                term_defs[code][r.unit_id] = loc.ftl

    message_results = _run_batch(provider, messages, locales, term_defs, attr_values, concurrency)

    by_id = {r.unit_id: r for r in (*term_results, *message_results)}
    return TranslationRun(locales, tuple(by_id[u.id] for u in units))


def translate_resource(
    text: str, locales: Sequence[str], provider: CachedProvider, concurrency: int = 4
) -> TranslationRun:
    return translate_units(parse_resource(text), locales, provider, concurrency)
