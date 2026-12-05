"""Translation pipeline: parse → contract → prompt → cached provider → QA → repair.

Terms are translated before messages, and each message's prompt includes the target
definitions of the terms it references (e.g. Slovak case forms). Those definitions are
therefore part of the message's cache key: re-translating a term re-translates the
messages that use it.

Every translated entry is checked by the deterministic QA rules (plan 003). Locales
with errors are sent back to the model with the issue list, up to ``repair_rounds``
times; each round is its own cached request, so re-runs replay the same rounds. The
best candidate per locale is kept (fewest errors, then fewest warnings, then earliest);
one that still has errors is ``needs_review`` and left out of the output files.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import anthropic

from native.fluent import Unit, UnitKind, extract_contract, parse_resource
from native.prompts.repair import build_repair_prompt
from native.prompts.translate import TranslationInput, build_prompt
from native.providers import CachedProvider, CacheMissError, Prompt, ProviderError
from native.qa import QA_VERSION, Issue, Severity, Validation, validate_text
from native.terms import term_attribute_values

DEFAULT_REPAIR_ROUNDS = 2

# Errors that say nothing about one particular message: bad credentials, no credit,
# no access to the model, or a request shape the API rejects. Every message's request
# has the same shape, so the next one would fail identically — stop the run instead.
FATAL_API_ERRORS = (
    anthropic.AuthenticationError,
    anthropic.PermissionDeniedError,
    anthropic.NotFoundError,
    anthropic.BadRequestError,
    anthropic.WorkloadIdentityError,  # the login could not be refreshed
)

# Errors that fail one request but not the run.
_REQUEST_ERRORS = (ProviderError, CacheMissError, anthropic.APIError)
_RESPONSE_ERRORS = (json.JSONDecodeError, KeyError, TypeError)


class RunAbortedError(RuntimeError):
    """A fatal API error stopped the run; no results should be written."""

    def __init__(self, unit_id: str, cause: anthropic.AnthropicError):
        self.unit_id = unit_id
        self.cause = cause
        self.request_id = getattr(cause, "request_id", None)
        message = getattr(cause, "message", None) or str(cause)
        body = getattr(cause, "body", None)
        if isinstance(body, dict) and isinstance(body.get("error"), dict):
            message = body["error"].get("message", message)
        status = getattr(cause, "status_code", None)
        super().__init__(
            f"{type(cause).__name__} ({status}) on {unit_id}: {message}"
            + (f" [request_id={self.request_id}]" if self.request_id else "")
        )


class Status(StrEnum):
    OK = "ok"
    WARNINGS = "warnings"
    """Accepted, with warnings."""
    NEEDS_REVIEW = "needs_review"
    """Errors remain after repair (or nothing was produced); left out of the output."""


@dataclass(frozen=True)
class LocaleResult:
    locale: str
    ftl: str | None
    """Canonical FTL of the chosen candidate, or None if no candidate parsed."""
    issues: tuple[Issue, ...] = ()
    round: int = 0
    """Round that produced the chosen candidate: 0 = first translation, 1+ = repair."""
    attempts: int = 1
    """Candidates produced for this locale (1 + the repair rounds it took part in)."""

    @property
    def errors(self) -> tuple[Issue, ...]:
        return tuple(i for i in self.issues if i.severity is Severity.ERROR)

    @property
    def warnings(self) -> tuple[Issue, ...]:
        return tuple(i for i in self.issues if i.severity is Severity.WARNING)

    @property
    def status(self) -> Status:
        if self.ftl is None or self.errors:
            return Status.NEEDS_REVIEW
        return Status.WARNINGS if self.warnings else Status.OK

    @property
    def accepted(self) -> bool:
        return self.status is not Status.NEEDS_REVIEW

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "round": self.round,
            "attempts": self.attempts,
            "ftl": self.ftl,
            "issues": [i.to_dict() for i in self.issues],
        }


@dataclass(frozen=True)
class UnitResult:
    unit_id: str
    kind: UnitKind
    locales: dict[str, LocaleResult] = field(default_factory=dict)
    error: str | None = None
    """Provider-level error on the first request: no locale could be produced."""
    repair_error: str | None = None
    """Provider-level error on a repair request; the best earlier candidates are kept."""
    cached: bool = False
    """Every request for this unit was served from the cache."""
    model: str | None = None
    usage: dict[str, int] = field(default_factory=dict)
    """Token usage of the requests that were not served from the cache."""
    total_usage: dict[str, int] = field(default_factory=dict)
    """Token usage of every request, as recorded when it was first made."""
    requests: int = 0

    @property
    def ok(self) -> bool:
        return self.error is None and all(r.accepted for r in self.locales.values())

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.unit_id,
            "kind": self.kind.value,
            "error": self.error,
            "repair_error": self.repair_error,
            "cached": self.cached,
            "model": self.model,
            "requests": self.requests,
            "locales": {code: r.to_dict() for code, r in self.locales.items()},
        }


@dataclass(frozen=True)
class TranslationRun:
    locales: tuple[str, ...]
    units: tuple[UnitResult, ...]

    def resource(self, locale: str) -> str:
        """FTL file for ``locale`` with every accepted entry, in source order.

        Failed and ``needs_review`` entries are left out so Fluent falls back to the
        source locale for them.
        """
        entries = [
            r.locales[locale].ftl
            for r in self.units
            if locale in r.locales and r.locales[locale].accepted
        ]
        return "\n".join(entries)

    @property
    def usage(self) -> dict[str, int]:
        total: dict[str, int] = {}
        for unit in self.units:
            for k, v in unit.usage.items():
                total[k] = total.get(k, 0) + v
        return total

    @property
    def total_usage(self) -> dict[str, int]:
        total: dict[str, int] = {}
        for unit in self.units:
            for k, v in unit.total_usage.items():
                total[k] = total.get(k, 0) + v
        return total

    def status_counts(self, locale: str) -> dict[str, int]:
        counts = {s.value: 0 for s in Status}
        for unit in self.units:
            result = unit.locales.get(locale)
            counts[(result.status if result else Status.NEEDS_REVIEW).value] += 1
        return counts

    def report(self) -> dict[str, Any]:
        """Everything the run decided, for review and benchmarking (JSON-serialisable)."""
        return {
            "qa_version": QA_VERSION,
            "locales": list(self.locales),
            "summary": {code: self.status_counts(code) for code in self.locales},
            "units": [u.to_dict() for u in self.units],
        }


class _Requests:
    """Send one unit's prompts and keep account of usage and cache hits."""

    def __init__(self, provider: CachedProvider):
        self.provider = provider
        self.count = 0
        self.all_cached = True
        self.model: str | None = None
        self.usage: dict[str, int] = {}
        self.total_usage: dict[str, int] = {}

    def translations(self, prompt: Prompt) -> dict[str, Any]:
        result = self.provider.complete(prompt)
        self.count += 1
        self.model = self.model or result.model
        for k, v in result.usage.items():
            self.total_usage[k] = self.total_usage.get(k, 0) + v
        if not result.cached:
            self.all_cached = False
            for k, v in result.usage.items():
                self.usage[k] = self.usage.get(k, 0) + v
        data = json.loads(result.text)["translations"]
        if not isinstance(data, dict):
            raise TypeError(f"translations is {type(data).__name__}, not an object")
        return data


def _describe(err: Exception) -> str:
    if isinstance(err, _RESPONSE_ERRORS):
        return f"malformed response: {err}"
    return f"{type(err).__name__}: {err}"


@dataclass(frozen=True)
class _Candidate:
    round: int
    text: str | None
    """Raw model output, quoted back to the model in a repair round."""
    validation: Validation


def _best(locale: str, candidates: list[_Candidate]) -> LocaleResult:
    best = min(
        candidates,
        key=lambda c: (len(c.validation.errors), len(c.validation.warnings), c.round),
    )
    return LocaleResult(
        locale,
        best.validation.ftl,
        best.validation.issues,
        round=best.round,
        attempts=len(candidates),
    )


def translation_input(
    unit: Unit,
    locales: tuple[str, ...],
    term_defs: Mapping[str, Mapping[str, Unit]],
    attr_values: Mapping[str, Mapping[str, tuple[str, ...]]],
) -> TranslationInput:
    """Everything a unit's first-round prompt is built from.

    Shared with the benchmark's perturbation analysis (``bench/perturb.py``), which must
    build exactly the prompts the pipeline sends.
    """
    contract = extract_contract(unit)
    referenced = sorted({t.id for t in contract.terms})
    term_context = {
        code: [term_defs[code][tid].source for tid in referenced if tid in term_defs.get(code, {})]
        for code in locales
    }
    allowed = attr_values.get(unit.id, {}) if unit.kind is UnitKind.TERM else {}
    return TranslationInput(unit, contract, locales, term_context, allowed)


def _translate_unit(
    provider: CachedProvider,
    unit: Unit,
    locales: tuple[str, ...],
    term_defs: dict[str, dict[str, Unit]],
    attr_values: dict[str, dict[str, tuple[str, ...]]],
    repair_rounds: int,
) -> UnitResult:
    inp = translation_input(unit, locales, term_defs, attr_values)
    allowed = inp.term_attribute_values
    requests = _Requests(provider)

    def finish(**kwargs: Any) -> UnitResult:
        return UnitResult(
            unit.id,
            unit.kind,
            cached=requests.all_cached and requests.count > 0,
            model=requests.model,
            usage=requests.usage,
            total_usage=requests.total_usage,
            requests=requests.count,
            **kwargs,
        )

    def candidate(code: str, round_no: int, data: dict[str, Any]) -> _Candidate:
        text = data.get(code)
        text = text if isinstance(text, str) else None
        validation = validate_text(unit, code, text, term_defs.get(code, {}), allowed)
        return _Candidate(round_no, text, validation)

    try:
        data = requests.translations(build_prompt(inp))
    except FATAL_API_ERRORS:
        raise  # handled by _run_batch: aborts the whole run
    except (*_REQUEST_ERRORS, *_RESPONSE_ERRORS) as err:
        return finish(error=_describe(err))

    history = {code: [candidate(code, 0, data)] for code in locales}
    repair_error = None
    for round_no in range(1, repair_rounds + 1):
        failing = {
            code: tried[-1].validation.errors
            for code, tried in history.items()
            if tried[-1].validation.errors
        }
        if not failing:
            break
        previous = {code: history[code][-1].text for code in failing}
        try:
            data = requests.translations(build_repair_prompt(inp, previous, failing))
        except FATAL_API_ERRORS:
            raise
        except (*_REQUEST_ERRORS, *_RESPONSE_ERRORS) as err:
            repair_error = f"repair round {round_no}: {_describe(err)}"
            break
        for code in failing:
            history[code].append(candidate(code, round_no, data))
        if all(history[code][-1].text == history[code][-2].text for code in failing):
            break  # no progress: the next round's request would repeat this one exactly

    return finish(
        locales={code: _best(code, tried) for code, tried in history.items()},
        repair_error=repair_error,
    )


def _run_batch(
    provider: CachedProvider,
    units: Sequence[Unit],
    locales: tuple[str, ...],
    term_defs: dict[str, dict[str, Unit]],
    attr_values: dict[str, dict[str, tuple[str, ...]]],
    concurrency: int,
    repair_rounds: int,
) -> list[UnitResult]:
    """Translate units; on the first fatal API error, start no new requests and abort."""
    aborted = threading.Event()
    first_error: list[tuple[str, anthropic.AnthropicError]] = []
    lock = threading.Lock()

    def one(unit: Unit) -> UnitResult | None:
        if aborted.is_set():
            return None
        try:
            return _translate_unit(provider, unit, locales, term_defs, attr_values, repair_rounds)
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
    repair_rounds: int = DEFAULT_REPAIR_ROUNDS,
    known_terms: Mapping[str, Mapping[str, Unit]] | None = None,
) -> TranslationRun:
    """Translate, validate and repair units.

    ``known_terms`` are target-locale term definitions from outside ``units`` (by locale
    and ID); a term translated in this run takes precedence.

    Raises :class:`RunAbortedError` on a fatal API error.
    """
    units = list(units)
    locales = tuple(locales)

    terms = [u for u in units if u.kind is UnitKind.TERM]
    messages = [u for u in units if u.kind is UnitKind.MESSAGE]

    attr_values = term_attribute_values(units)
    term_results = _run_batch(provider, terms, locales, {}, attr_values, concurrency, repair_rounds)
    # Only accepted term translations become context (and QA input) for messages.
    term_defs = {code: dict((known_terms or {}).get(code, {})) for code in locales}
    for r in term_results:
        for code, loc in r.locales.items():
            if loc.accepted and loc.ftl is not None:
                (term_defs[code][r.unit_id],) = parse_resource(loc.ftl)

    message_results = _run_batch(
        provider, messages, locales, term_defs, attr_values, concurrency, repair_rounds
    )

    by_id = {r.unit_id: r for r in (*term_results, *message_results)}
    if len(by_id) != len(units):
        raise ValueError("unit IDs must be unique within a run")
    return TranslationRun(locales, tuple(by_id[u.id] for u in units))


def translate_resource(
    text: str,
    locales: Sequence[str],
    provider: CachedProvider,
    concurrency: int = 4,
    repair_rounds: int = DEFAULT_REPAIR_ROUNDS,
) -> TranslationRun:
    return translate_units(parse_resource(text), locales, provider, concurrency, repair_rounds)
