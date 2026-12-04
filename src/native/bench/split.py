"""Stratified dev/test split of the Firefox corpus, frozen as ID lists in the repo.

The split is a pure function of the pinned corpus: entries are ordered by a hash of
their key, never by chance.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from pathlib import Path

from native.bench.corpus import Corpus, Entry
from native.bench.fetch import DATASETS
from native.fluent import Contract, UnitKind, extract_contract
from native.locales import TARGET_LOCALES

SIZES = {"dev": 300, "test": 1000}
STRATA = ("plural", "select", "markup", "term", "attribute", "variable", "long", "plain")
LONG = 200


def stratum(entry: Entry, contract: Contract) -> str:
    """The first stratum that fits, rarest feature first."""
    if contract.plural_selects:
        return "plural"
    if contract.selects:
        return "select"
    if contract.markup:
        return "markup"
    if contract.terms:
        return "term"
    if contract.attributes:
        return "attribute"
    if contract.variables:
        return "variable"
    return "long" if len(entry.source.source) > LONG else "plain"


def _order(entry: Entry) -> str:
    return hashlib.sha256(f"split:{entry.key}".encode()).hexdigest()


def eligible(corpus: Corpus) -> list[Entry]:
    """Messages translated into every locale, one per ID, with something to translate."""
    out: dict[str, Entry] = {}
    for entry in sorted(corpus.entries, key=_order):
        if entry.source.kind is UnitKind.TERM or set(entry.targets) != set(TARGET_LOCALES):
            continue
        if entry.source.source == entry.targets["sk-SK"].source:
            continue  # shortcut keys, brand-only strings, code: nothing was translated
        out.setdefault(entry.source.id, entry)
    return list(out.values())


def make_split(corpus: Corpus) -> dict[str, list[str]]:
    """Entry keys per split, with the strata as equal as their sizes allow."""
    queues: dict[str, list[Entry]] = defaultdict(list)
    for entry in eligible(corpus):
        queues[stratum(entry, extract_contract(entry.source))].append(entry)
    split: dict[str, list[str]] = {}
    for name, size in SIZES.items():
        chosen: list[str] = []
        while len(chosen) < size and any(queues.values()):
            for s in STRATA:
                if queues[s] and len(chosen) < size:
                    chosen.append(queues[s].pop(0).key)
        split[name] = sorted(chosen)
    return split


def ids_path(name: str) -> Path:
    return DATASETS / f"firefox-{name}.ids"


def write_split(corpus: Corpus) -> None:
    for name, keys in make_split(corpus).items():
        ids_path(name).write_text("\n".join(keys) + "\n", encoding="utf-8")


def load_split(corpus: Corpus, name: str) -> list[Entry]:
    by_key = {e.key: e for e in corpus.entries}
    keys = ids_path(name).read_text(encoding="utf-8").split("\n")
    return [by_key[k] for k in keys if k]
