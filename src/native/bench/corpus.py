"""Firefox corpus: en-US source entries paired with human translations (plan 002).

Entries are paired by file and ID, because IDs are only unique within a file. Terms are
pooled per locale: Firefox loads the brand files into every bundle.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from native.bench.fetch import DATA
from native.fluent import Unit, UnitKind, parse_file
from native.locales import TARGET_LOCALES, get_locale
from native.qa import Validation, validate_unit
from native.terms import term_attribute_values


@dataclass(frozen=True)
class Entry:
    file: str
    source: Unit
    targets: dict[str, Unit]
    """Human translation by locale code; locales without one are absent."""

    @property
    def key(self) -> str:
        return f"{self.file}:{self.source.id}"


@dataclass(frozen=True)
class Corpus:
    entries: tuple[Entry, ...]
    terms: dict[str, dict[str, Unit]]
    """Human term definitions by locale and ID."""
    term_attribute_values: dict[str, dict[str, tuple[str, ...]]]
    """Allowed values per term attribute, from the en-US source."""

    def validate(self, entry: Entry, locale: str) -> Validation:
        """Run the QA rules on the human translation."""
        return validate_unit(
            entry.source,
            locale,
            entry.targets[locale],
            self.terms[locale],
            self.term_attribute_values.get(entry.source.id, {}),
        )

    def pairs(self, locale: str) -> Iterator[Entry]:
        return (e for e in self.entries if locale in e.targets)


def _load(root: Path) -> dict[tuple[str, str], Unit]:
    units = {}
    for path in sorted(root.rglob("*.ftl")):
        for unit in parse_file(path):
            units[(path.relative_to(root).as_posix(), unit.id)] = unit
    return units


def load_firefox(directory: Path = DATA / "firefox") -> Corpus:
    if not (directory / "source").exists():
        raise FileNotFoundError(f"{directory} not found; run `native bench fetch` first")
    source = _load(directory / "source")
    targets = {
        code: _load(directory / "targets" / get_locale(code).mozilla_code)
        for code in TARGET_LOCALES
    }
    entries = tuple(
        Entry(
            file,
            unit,
            {code: units[(file, uid)] for code, units in targets.items() if (file, uid) in units},
        )
        for (file, uid), unit in source.items()
    )
    terms = {
        code: {uid: u for (_, uid), u in units.items() if u.kind is UnitKind.TERM}
        for code, units in targets.items()
    }
    return Corpus(entries, terms, term_attribute_values(list(source.values())))
