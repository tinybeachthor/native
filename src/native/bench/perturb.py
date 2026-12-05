"""Context perturbations and what they cost (plan 005, experiment E1).

Question: when something *around* a message changes, how many translations are asked
for again, and how much do the new answers move?

Each message is translated in its own request, so its translation is replayed from the
cache unless the request itself changes. That makes the first half free and exact: build
every request before and after an edit and count the ones whose cache key differs
(:func:`survey`). Edits that never reach a prompt (a neighbouring message, an unrelated
termbase entry, the order of the file) cannot change anything. Edits that do reach one
can fan out: a group or resource comment is part of every prompt below it, a term
definition is part of every prompt that references it, and in a run that translates
terms too, one message's term-attribute select changes the *term's* prompt and, through
the term's new translation, every message that references it.

The second half needs the model. A *probe* is a neutral edit applied to every message
(a bug reference in the comment). Re-asking a changed request is a fresh draw, and
fresh draws of an identical request already differ (plan 002, ``bench stability``), so a
probe is only meaningful against a control: the same requests drawn again unchanged
(:func:`run_probe`, :func:`compare_probe`).
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from fluent.syntax import ast
from fluent.syntax.visitor import Visitor

from native.bench.corpus import Corpus, Entry
from native.bench.stability import LocaleStability, compare
from native.fluent import (
    SelectKind,
    Unit,
    UnitKind,
    extract_contract,
    parse_resource,
    serialize_entry,
)
from native.locales import TARGET_LOCALES
from native.pipeline import (
    DEFAULT_REPAIR_ROUNDS,
    TranslationRun,
    translate_units,
    translation_input,
)
from native.prompts.translate import build_prompt
from native.providers import CachedProvider, Prompt, Provider, cache_key
from native.terms import term_attribute_values

BUG_REF = "Bug 1234567"
REVIEW_NOTE = "Copy reviewed against the current style guide."
_UNRELATED_TERM = "-zz-unrelated-term = Unrelated\n"
_EXTRA_TERM_KEY = "neuter"
_TERM_MARK = "    .reviewed = yes\n"


@dataclass(frozen=True)
class RunInputs:
    """What a run is built from: the units, the file each came from, known term definitions."""

    units: tuple[Unit, ...]
    files: tuple[str, ...]
    """File of each unit, in the same order (``""`` when units are not from a corpus)."""
    known_terms: Mapping[str, Mapping[str, Unit]] = field(default_factory=dict)
    """Target-locale term definitions from outside ``units``, by locale and ID."""

    @classmethod
    def from_entries(
        cls, entries: Sequence[Entry], terms: Mapping[str, Mapping[str, Unit]]
    ) -> RunInputs:
        """A benchmark run: the entries' sources, with the human term definitions."""
        return cls(tuple(e.source for e in entries), tuple(e.file for e in entries), terms)

    @classmethod
    def from_units(cls, units: Sequence[Unit], file: str = "") -> RunInputs:
        """A production-style run: terms among ``units`` are translated first."""
        return cls(tuple(units), (file,) * len(units))


@dataclass(frozen=True)
class Perturbation:
    name: str
    summary: str
    apply: Callable[[RunInputs], tuple[RunInputs, str] | None]
    """New inputs and what was changed, or None if the inputs have nothing to edit."""
    probe: bool = False
    """A neutral edit applied to every message, usable in a paid measurement."""


def _append(text: str | None, line: str) -> str:
    return f"{text}\n{line}" if text else line


def _replace_units(inputs: RunInputs, edits: Mapping[int, Unit]) -> RunInputs:
    units = tuple(edits.get(i, u) for i, u in enumerate(inputs.units))
    return replace(inputs, units=units)


def _reorder(inputs: RunInputs):
    reversed_inputs = RunInputs(inputs.units[::-1], inputs.files[::-1], inputs.known_terms)
    return reversed_inputs, "units in reverse order"


def _unrelated_term(inputs: RunInputs):
    (term,) = parse_resource(_UNRELATED_TERM)
    codes = sorted({*inputs.known_terms, *TARGET_LOCALES})
    known = {code: {**inputs.known_terms.get(code, {}), term.id: term} for code in codes}
    return replace(inputs, known_terms=known), f"termbase gains `{term.id}`, which nothing uses"


def _edit_one_comment(inputs: RunInputs):
    messages = [i for i, u in enumerate(inputs.units) if u.kind is UnitKind.MESSAGE]
    if not messages:
        return None
    unit = inputs.units[messages[-1]]
    edited = replace(unit, comment=_append(unit.comment, BUG_REF))
    return _replace_units(
        inputs, {messages[-1]: edited}
    ), f"comment of the last message `{unit.id}`"


class _Selects(Visitor):
    def __init__(self) -> None:
        self.found: list[ast.SelectExpression] = []

    def visit_SelectExpression(self, node: ast.SelectExpression) -> None:
        self.found.append(node)
        self.generic_visit(node)


def _add_term_attribute_key(unit: Unit, key: str) -> Unit | None:
    """``unit`` with one more variant on its first term-attribute select, or None."""
    entry = unit.entry.clone()
    finder = _Selects()
    finder.visit(entry)
    for select in finder.found:
        selector = select.selector
        if isinstance(selector, ast.TermReference) and selector.attribute is not None:
            default = next(v for v in select.variants if v.default)
            variant = ast.Variant(ast.Identifier(key), default.value.clone(), False)
            select.variants.insert(select.variants.index(default), variant)
            (parsed,) = parse_resource(serialize_entry(entry))
            return replace(
                parsed,
                comment=unit.comment,
                group_comment=unit.group_comment,
                resource_comment=unit.resource_comment,
            )
    return None


def _edit_term_selector(inputs: RunInputs):
    for i, unit in enumerate(inputs.units):
        selects = extract_contract(unit).selects if unit.kind is UnitKind.MESSAGE else ()
        if any(s.kind is SelectKind.TERM_ATTRIBUTE for s in selects):
            edited = _add_term_attribute_key(unit, _EXTRA_TERM_KEY)
            if edited is not None:
                detail = f"`{unit.id}` gains a `[{_EXTRA_TERM_KEY}]` variant on a term attribute"
                return _replace_units(inputs, {i: edited}), detail
    return None


def _largest(counts: Counter):
    return counts.most_common(1)[0][0]  # ties: the first one met


def _group_comment(inputs: RunInputs):
    groups = Counter(
        (file, unit.group_comment)
        for unit, file in zip(inputs.units, inputs.files, strict=True)
        if unit.group_comment
    )
    if not groups:
        return None
    file, group = _largest(groups)
    edits = {
        i: replace(u, group_comment=_append(u.group_comment, REVIEW_NOTE))
        for i, (u, f) in enumerate(zip(inputs.units, inputs.files, strict=True))
        if (f, u.group_comment) == (file, group)
    }
    label = group.splitlines()[0][:40]
    return _replace_units(
        inputs, edits
    ), f"the largest group comment (“{label}”, {len(edits)} units)"


def _resource_comment(inputs: RunInputs):
    files = Counter(
        file for unit, file in zip(inputs.units, inputs.files, strict=True) if unit.resource_comment
    )
    if not files:
        return None
    file = _largest(files)
    edits = {
        i: replace(u, resource_comment=_append(u.resource_comment, REVIEW_NOTE))
        for i, (u, f) in enumerate(zip(inputs.units, inputs.files, strict=True))
        if f == file and u.resource_comment
    }
    return _replace_units(inputs, edits), f"the resource comment of {file or 'the file'}"


def term_fanout(inputs: RunInputs) -> list[tuple[str, int]]:
    """Terms by how many messages reference them, most first."""
    uses: Counter = Counter()
    for unit in inputs.units:
        if unit.kind is UnitKind.MESSAGE:
            uses.update({t.id for t in extract_contract(unit).terms})
    return sorted(uses.items(), key=lambda kv: (-kv[1], kv[0]))


def _edit_term_definition(inputs: RunInputs):
    defined = {u.id for u in inputs.units if u.kind is UnitKind.TERM}
    defined |= {tid for defs in inputs.known_terms.values() for tid in defs}
    candidates = [(tid, n) for tid, n in term_fanout(inputs) if tid in defined]
    if not candidates:
        return None
    term_id, uses = candidates[0]

    def edited(unit: Unit) -> Unit:
        return replace(unit, source=unit.source.rstrip("\n") + "\n" + _TERM_MARK)

    unit_edits = {
        i: edited(u)
        for i, u in enumerate(inputs.units)
        if u.kind is UnitKind.TERM and u.id == term_id
    }
    known = {
        code: {tid: edited(d) if tid == term_id else d for tid, d in defs.items()}
        for code, defs in inputs.known_terms.items()
    }
    after = replace(_replace_units(inputs, unit_edits), known_terms=known)
    return after, f"definition of `{term_id}`, the most-referenced term ({uses} messages)"


def _bug_ref(inputs: RunInputs):
    edits = {
        i: replace(u, comment=_append(u.comment, BUG_REF))
        for i, u in enumerate(inputs.units)
        if u.kind is UnitKind.MESSAGE
    }
    if not edits:
        return None
    return _replace_units(inputs, edits), f"every message's comment gains “{BUG_REF}”"


def _comment_space(inputs: RunInputs):
    def spaced(comment: str) -> str:
        return "\n".join(f"{line} " for line in comment.splitlines())

    edits = {
        i: replace(u, comment=spaced(u.comment))
        for i, u in enumerate(inputs.units)
        if u.kind is UnitKind.MESSAGE and u.comment
    }
    if not edits:
        return None
    return _replace_units(inputs, edits), f"trailing space on every line of {len(edits)} comments"


PERTURBATIONS: dict[str, Perturbation] = {
    p.name: p
    for p in (
        Perturbation("reorder", "The file's entries in another order", _reorder),
        Perturbation(
            "unrelated-term", "A termbase entry that no message references", _unrelated_term
        ),
        Perturbation(
            "edit-one-comment", "One message's own comment gains a line", _edit_one_comment
        ),
        Perturbation(
            "edit-term-selector",
            "One message adds a variant on a term attribute (allowed attribute values change)",
            _edit_term_selector,
        ),
        Perturbation(
            "group-comment", "The comment of the largest `##` group gains a line", _group_comment
        ),
        Perturbation(
            "resource-comment",
            "The `###` resource comment of the largest file gains a line",
            _resource_comment,
        ),
        Perturbation(
            "edit-term-definition",
            "The definition of the most-referenced term changes",
            _edit_term_definition,
        ),
        Perturbation(
            "bug-ref",
            "Every message's comment gains a bug reference (probe)",
            _bug_ref,
            probe=True,
        ),
        Perturbation(
            "comment-space",
            "Every comment line gets a trailing space (probe)",
            _comment_space,
            probe=True,
        ),
    )
}
PROBES = tuple(name for name, p in PERTURBATIONS.items() if p.probe)


# --- requests and their cache keys ------------------------------------------------------


@dataclass(frozen=True)
class Request:
    key: str
    prompt: Prompt


def requests(inputs: RunInputs, locales: Sequence[str], provider: Provider) -> dict[str, Request]:
    """The first-round request of every unit, as :func:`translate_units` would build it.

    Terms among the units are translated first, so a message's prompt contains their
    *translations*, which are unknown without calling the model. A term's translation is
    stood in for by its own request key: if the term's request changes, its definition in
    every referencing prompt is assumed to change too (an upper bound on the cascade).
    """
    locales = tuple(locales)
    attr_values = term_attribute_values(inputs.units)
    term_defs = {code: dict(inputs.known_terms.get(code, {})) for code in locales}
    out: dict[str, Request] = {}

    def request(unit: Unit, defs: Mapping[str, Mapping[str, Unit]]) -> Request:
        prompt = build_prompt(translation_input(unit, locales, defs, attr_values))
        return Request(cache_key(provider.name, provider.payload(prompt)), prompt)

    for unit in inputs.units:
        if unit.kind is UnitKind.TERM:
            out[unit.id] = request(unit, {})  # as in translate_units: terms see no definitions
    for unit in inputs.units:
        if unit.kind is UnitKind.TERM:
            for code in locales:
                standin = f"{unit.source.rstrip()}\n# request {out[unit.id].key}\n"
                term_defs[code][unit.id] = replace(unit, source=standin)
    for unit in inputs.units:
        if unit.kind is UnitKind.MESSAGE:
            out[unit.id] = request(unit, term_defs)
    return out


def _fingerprint(unit: Unit) -> tuple:
    return unit.id, unit.source, unit.comment, unit.group_comment, unit.resource_comment


def _edited(before: RunInputs, after: RunInputs) -> int:
    """Units whose own text or comments changed, plus term definitions that changed."""
    old = {u.id: _fingerprint(u) for u in before.units}
    units = sum(old.get(u.id) != _fingerprint(u) for u in after.units)
    terms = {
        tid
        for code, defs in after.known_terms.items()
        for tid, d in defs.items()
        if (b := before.known_terms.get(code, {}).get(tid)) is None or b.source != d.source
    }
    return units + len(terms)


@dataclass(frozen=True)
class Blast:
    name: str
    detail: str
    units: int
    """Requests in the run."""
    edited: int = 0
    """Units edited directly (or term definitions changed)."""
    rekeyed: tuple[str, ...] = ()
    """Units whose request now has another cache key, so would be asked again."""
    applicable: bool = True

    @property
    def share(self) -> float:
        return len(self.rekeyed) / self.units if self.units else 0.0


def survey(
    inputs: RunInputs,
    locales: Sequence[str],
    provider: Provider,
    names: Sequence[str] | None = None,
) -> list[Blast]:
    """How many requests each perturbation re-keys. Free: no model is called."""
    base = requests(inputs, locales, provider)
    blasts = []
    for name in names or PERTURBATIONS:
        applied = PERTURBATIONS[name].apply(inputs)
        if applied is None:
            blasts.append(
                Blast(name, "nothing to edit in these inputs", len(base), applicable=False)
            )
            continue
        after, detail = applied
        new = requests(after, locales, provider)
        rekeyed = tuple(uid for uid, r in new.items() if uid in base and base[uid].key != r.key)
        blasts.append(Blast(name, detail, len(base), _edited(inputs, after), rekeyed))
    return blasts


# --- the paid half: probe against control ------------------------------------------------


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a proportion."""
    if n == 0:
        return 0.0, 1.0
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


@dataclass(frozen=True)
class ProbePlan:
    """The requests a probe changes, and nothing else.

    Requests the probe leaves alone replay from the cache identically, so they say nothing
    about sensitivity and are left out of all three arms.
    """

    probe: str
    detail: str
    total: int
    """Entries before leaving out the unchanged ones."""
    entries: tuple[Entry, ...]
    before_units: tuple[Unit, ...]
    after_units: tuple[Unit, ...]
    known_terms: Mapping[str, Mapping[str, Unit]]
    before_prompts: tuple[Prompt, ...]
    after_prompts: tuple[Prompt, ...]


def plan_probe(
    corpus: Corpus,
    entries: Sequence[Entry],
    probe: str,
    locales: Sequence[str],
    provider: Provider,
) -> ProbePlan | None:
    """The requests ``probe`` changes, or None if it edits nothing in these entries."""
    if probe not in PROBES:
        raise ValueError(f"{probe!r} is not a probe; choose one of {', '.join(PROBES)}")
    before = RunInputs.from_entries(entries, corpus.terms)
    applied = PERTURBATIONS[probe].apply(before)
    if applied is None:
        return None
    after, detail = applied
    old, new = requests(before, locales, provider), requests(after, locales, provider)
    changed = [i for i, e in enumerate(entries) if old[e.source.id].key != new[e.source.id].key]
    if not changed:
        return None
    ids = [entries[i].source.id for i in changed]
    return ProbePlan(
        probe,
        detail,
        len(entries),
        tuple(entries[i] for i in changed),
        tuple(before.units[i] for i in changed),
        tuple(after.units[i] for i in changed),
        before.known_terms,
        tuple(old[uid].prompt for uid in ids),
        tuple(new[uid].prompt for uid in ids),
    )


ProviderFor = Callable[[int], CachedProvider]
"""A cached provider for draw number N (1 is the normal cache entry)."""


def pending(plan: ProbePlan, provider_for: ProviderFor) -> dict[str, list[Prompt]]:
    """First-round requests of each arm that the cache cannot answer (repairs not counted)."""
    arms = {
        "unchanged, draw 1": (1, plan.before_prompts),
        "unchanged, draw 2": (2, plan.before_prompts),
        "perturbed, draw 1": (1, plan.after_prompts),
    }
    out = {}
    for arm, (sample, prompts) in arms.items():
        provider = provider_for(sample)
        out[arm] = [p for p in prompts if provider.cache.get(provider.key(p)) is None]
    return out


@dataclass(frozen=True)
class ProbeRuns:
    first: TranslationRun
    """The requests as they are, draw 1 (the normal cache entries)."""
    redraw: TranslationRun
    """The same requests, an independent draw 2: the control."""
    perturbed: TranslationRun
    """The perturbed requests."""

    def incomplete(self) -> bool:
        return any(
            u.error is not None or u.repair_error is not None
            for run in (self.first, self.redraw, self.perturbed)
            for u in run.units
        )


def run_probe(
    plan: ProbePlan,
    provider_for: ProviderFor,
    locales: Sequence[str],
    repair_rounds: int = DEFAULT_REPAIR_ROUNDS,
    concurrency: int = 4,
) -> ProbeRuns:
    """Raises :class:`native.pipeline.RunAbortedError` on a fatal API error."""

    def go(units: Sequence[Unit], sample: int) -> TranslationRun:
        return translate_units(
            units, locales, provider_for(sample), concurrency, repair_rounds,
            known_terms=plan.known_terms,
        )  # fmt: skip

    return ProbeRuns(go(plan.before_units, 1), go(plan.before_units, 2), go(plan.after_units, 1))


@dataclass(frozen=True)
class ProbeLocale:
    locale: str
    control: LocaleStability
    """Draw 1 against draw 2 of the unchanged requests."""
    perturbed: LocaleStability
    """Draw 1 against the perturbed requests."""

    @property
    def entries(self) -> int:
        return self.control.entries

    @property
    def separated(self) -> bool:
        """The two identical-rate intervals do not overlap."""
        a = wilson(self.control.identical, self.entries)
        b = wilson(self.perturbed.identical, self.entries)
        return a[1] < b[0] or b[1] < a[0]


def compare_probe(corpus: Corpus, plan: ProbePlan, runs: ProbeRuns, locale: str) -> ProbeLocale:
    return ProbeLocale(
        locale,
        compare(corpus, plan.entries, [runs.first, runs.redraw], locale),
        compare(corpus, plan.entries, [runs.first, runs.perturbed], locale),
    )
