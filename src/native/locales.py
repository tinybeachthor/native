"""Locale configuration.

Static, human-edited settings live in ``locales/<code>.yaml`` at the repository root
(override with ``NATIVE_LOCALES_DIR``). Plural categories are not configured by hand:
they come from CLDR via Babel, so they can't drift from what Fluent runtimes use.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
from pathlib import Path

import yaml
from babel import Locale as BabelLocale

SOURCE_LOCALE = "en-US"
TARGET_LOCALES = ("en-GB", "es-ES", "es-MX", "sk-SK")

CLDR_PLURAL_CATEGORIES = frozenset({"zero", "one", "two", "few", "many", "other"})

# Integers people actually count with in UI strings. A category reached only outside
# this range (es "many" = 1 000 000, sk "many" = decimals) is optional for translators;
# Fluent falls back to the default variant for it.
_COMMON_INTEGERS = range(0, 1001)

# Numbers used to illustrate each category in prompts. Decimals avoid "1.0", whose
# category differs between locales in ways that only confuse a translator.
_EXAMPLE_INTEGERS = (*range(0, 1001), 1_000_000, 2_000_000)
_EXAMPLE_DECIMALS = ("0.5", "1.5", "2.5")
_MAX_INTEGER_EXAMPLES = 6

# Decimals with one to two visible fraction digits, as NUMBER(…, maximumFractionDigits: 1)
# and friends render them.
_DECIMALS = tuple(Decimal(f"{i}.{f}") for i in range(0, 101) for f in ("1", "5", "25"))


@dataclass(frozen=True)
class PluralCategories:
    all: tuple[str, ...]
    """Every CLDR cardinal category for the locale, in canonical order."""
    required: tuple[str, ...]
    """Categories reached by common integers — a plural select must cover these."""
    optional: tuple[str, ...]
    """Valid categories that are not required (large numbers, decimals)."""
    examples: tuple[tuple[str, tuple[str, ...]], ...] = ()
    """``(category, example numbers)`` in canonical order, e.g. ``("few", ("2", "3", "4"))``.
    A trailing ``"…"`` means more integers fall into the category."""
    decimal: tuple[str, ...] = ()
    """Categories reached by numbers with visible fraction digits (sk: ``many``)."""

    def describe(self) -> str:
        """One line for prompts: ``one = 1; few = 2, 3, 4; many = 0.5, 1.5, …``."""
        return "; ".join(f"{cat} = {', '.join(nums)}" for cat, nums in self.examples)


@dataclass(frozen=True)
class LocaleConfig:
    code: str
    """BCP 47 code used throughout the project, e.g. ``sk-SK``."""
    name: str
    mozilla_code: str
    """Code used by Mozilla repositories (``sk`` for Slovak)."""
    plurals: PluralCategories
    guidance: tuple[str, ...] = ()
    """Locale conventions rendered into the translation prompt."""
    term_cases: tuple[str, ...] = ()
    """Case keys a term definition must provide (``$case`` select); first is default."""

    @property
    def cldr_code(self) -> str:
        return self.code.replace("-", "_")


def _ordered(categories: set[str]) -> tuple[str, ...]:
    order = ("zero", "one", "two", "few", "many", "other")
    return tuple(c for c in order if c in categories)


def plural_categories(code: str) -> PluralCategories:
    rule = BabelLocale.parse(code.replace("-", "_")).plural_form
    every = set(rule.tags) | {"other"}  # Babel leaves out the implicit "other"
    required = {rule(n) for n in _COMMON_INTEGERS}
    return PluralCategories(
        all=_ordered(every),
        required=_ordered(required),
        optional=_ordered(every - required),
        examples=tuple((cat, _examples(rule, cat)) for cat in _ordered(every)),
        decimal=_ordered({rule(d) for d in _DECIMALS}),
    )


def _examples(rule, category: str) -> tuple[str, ...]:
    ints = [n for n in _EXAMPLE_INTEGERS if rule(n) == category]
    shown = [str(n) for n in ints[:_MAX_INTEGER_EXAMPLES]]
    if len(ints) > _MAX_INTEGER_EXAMPLES:
        shown.append("…")
    shown += [d for d in _EXAMPLE_DECIMALS if rule(Decimal(d)) == category]
    return tuple(shown)


def locales_dir() -> Path:
    override = os.environ.get("NATIVE_LOCALES_DIR")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[2] / "locales"


@cache
def get_locale(code: str) -> LocaleConfig:
    path = locales_dir() / f"{code}.yaml"
    if not path.exists():
        raise KeyError(f"Unknown locale {code!r}: no {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if data.get("code") != code:
        raise ValueError(f"{path} declares code {data.get('code')!r}, expected {code!r}")
    return LocaleConfig(
        code=code,
        name=data["name"],
        mozilla_code=data.get("mozilla_code", code),
        plurals=plural_categories(code),
        guidance=tuple(data.get("guidance") or ()),
        term_cases=tuple(data.get("term_cases") or ()),
    )


def from_mozilla_code(mozilla_code: str) -> LocaleConfig:
    """Map a Mozilla locale folder name (``sk``) to our locale (``sk-SK``)."""
    for code in (SOURCE_LOCALE, *TARGET_LOCALES):
        config = get_locale(code)
        if config.mozilla_code == mozilla_code:
            return config
    raise KeyError(f"No configured locale for Mozilla code {mozilla_code!r}")
