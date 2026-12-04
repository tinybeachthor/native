"""chrF++ between rendered translations (plan 002)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from sacrebleu.metrics import CHRF

from native.bench.corpus import Entry
from native.fluent import Unit, extract_contract
from native.fluent.render import render_unit, variable_types

_CHRF = CHRF(word_order=2)


def rendered_text(entry: Entry, unit: Unit, locale: str, terms: Mapping[str, Unit]) -> str:
    """Every distinct string a user can see, one per line, without access keys.

    Rendering puts both sides on an equal footing: ``[1]`` against ``[one]``, or a select
    against none, or attributes in another order, doesn't matter if the visible text is
    the same. Variable types come from the source and the reference only, so a
    hypothesis can't change the sample arguments it is scored on.
    """
    contracts = [extract_contract(entry.source), extract_contract(entry.targets[locale])]
    types = variable_types(contracts, entry.source.comment)
    order = ["value", *(f".{a}" for a in contracts[0].attributes)]
    renderings = [
        r for r in render_unit(unit, locale, types, list(terms.values())) if r.path != ".accesskey"
    ]
    renderings.sort(key=lambda r: order.index(r.path) if r.path in order else len(order))
    lines = [r.text for r in renderings]
    return "\n".join(dict.fromkeys(lines))


def corpus_chrf(hypotheses: Sequence[str], references: Sequence[str]) -> float:
    return _CHRF.corpus_score(list(hypotheses), [list(references)]).score
