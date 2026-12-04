"""Translation prompt.

History (the cache keeps every response with its prompt version):

* ``translate-v1`` — initial prompt.
* ``translate-v2`` — term attributes (e.g. ``.gender``) are grammatical metadata with an
  allowed value list, never translated; terms get ``$case`` variants in locales that
  configure ``term_cases`` (Slovak); stricter Slovak formality guidance.
* ``translate-v3`` — example numbers for every plural category of every locale (from
  CLDR), and the plural rules also apply to plural selects the model adds itself.
* ``translate-v4`` — es-ES addresses the user formally (usted), as the Firefox corpus
  does; Slovak formality and en-GB ``-ise`` are confirmed, no longer marked "verify".

Everything here must be a pure function of its inputs: the rendered text is part of the
cache key, so a timestamp, set iteration order or random ID would break determinism.
Changing the template text means bumping ``VERSION``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from native.fluent import Contract, Unit, UnitKind, target_contract
from native.locales import SOURCE_LOCALE, TARGET_LOCALES, get_locale
from native.providers import Prompt

VERSION = "translate-v4"

_SYSTEM_HEAD = f"""\
You are a professional software localiser translating user-interface strings written \
in Fluent (.ftl), Mozilla's localisation format. The source locale is {SOURCE_LOCALE}.

For each requested target locale, return one complete Fluent entry: the same ID \
followed by the translated value and attributes, in valid Fluent syntax.

Fluent rules:
1. Keep the entry ID and every attribute name exactly. Translate the values of message \
attributes such as .label and .tooltiptext. Do not add comments.
2. Variables such as {{ $count }} must appear exactly as in the source; never \
translate or rename them. You may move them to fit the target grammar.
3. Keep every term reference such as {{ -brand-short-name }}. If the target-locale \
term definition provided below has case variants, pass the case the sentence needs, \
e.g. {{ -brand-short-name(case: "gen") }}. Only use case values that the definition \
provides.
4. Plural selects: use the plural categories listed as required for that locale, \
optionally the listed optional ones, and no others. Keep exact numeric keys such as \
[0] from the source. Mark exactly one default variant with *, normally *[other]. \
Each category covers exactly the numbers shown for it under the locale conventions \
below; inflect each variant for those numbers. The same applies to a plural select \
you add yourself because a number needs one in the target language.
5. Other selects (on string variables or term attributes) keep the source keys and \
default.
6. Keep inline markup tags and their data-l10n-name attributes exactly; translate the \
text inside them.
7. An .accesskey value must be a single character that appears in the translated \
.label.
8. Keep function calls such as NUMBER() and DATETIME() and their options unchanged.
9. Use the comments and message ID as context for meaning. Match the length and \
register of the source; these are UI strings.
10. Terms (IDs starting with -) define values that messages reuse. A term's \
attributes, such as .gender, are grammatical metadata that selectors match on and are \
never displayed: their value must be one of the allowed English identifiers listed \
in the request, chosen to fit the translated term's grammar in that locale. Never \
translate these values.
11. When the request lists case forms for a locale, define that locale's term value \
as a select on $case with exactly the listed keys, the first one as default, each \
variant holding the correctly inflected form.

Return JSON matching the schema: an object "translations" mapping each locale code to \
its Fluent entry as a string. Use real newlines and Fluent indentation for multiline \
entries.
"""


def system_text() -> str:
    parts = [_SYSTEM_HEAD, "Locale conventions:"]
    for code in TARGET_LOCALES:
        locale = get_locale(code)
        parts.append(f"\n{code} ({locale.name}):")
        parts.append(f"- Plural categories: {locale.plurals.describe()}")
        parts.extend(f"- {line}" for line in locale.guidance)
    return "\n".join(parts) + "\n"


@dataclass(frozen=True)
class TranslationInput:
    unit: Unit
    contract: Contract
    locales: tuple[str, ...]
    term_context: Mapping[str, Sequence[str]] = field(default_factory=dict)
    """Per target locale: FTL definitions of terms the unit references."""
    term_attribute_values: Mapping[str, Sequence[str]] = field(default_factory=dict)
    """For a term unit: attribute name -> allowed values (keys selectors match on)."""


def _describe_contract(contract: Contract) -> list[str]:
    lines = []
    if contract.variables:
        descs = []
        for v in contract.variables:
            extra = [*v.functions, *(["selector"] if v.as_selector else [])]
            descs.append(f"${v.name}" + (f" ({', '.join(extra)})" if extra else ""))
        lines.append("Variables: " + ", ".join(descs))
    if contract.terms:
        lines.append("Term references: " + ", ".join(sorted({t.id for t in contract.terms})))
    if contract.message_refs:
        lines.append("Message references: " + ", ".join(contract.message_refs))
    if contract.attributes:
        lines.append("Attributes: " + ", ".join(f".{a}" for a in contract.attributes))
    if contract.markup:
        lines.append("Markup: " + " ".join(contract.markup))
    return lines


def _describe_plurals(contract: Contract, locales: Sequence[str]) -> list[str]:
    # target_contract() lists plural requirements in the same order as plural_selects.
    per_locale = {code: target_contract(contract, code).plurals for code in locales}
    lines = []
    for i, select in enumerate(contract.plural_selects):
        lines.append(f"Plural select on {select.selector} (in {select.path}):")
        for code in locales:
            req = per_locale[code][i]
            optional = f"; optional: {', '.join(req.optional)}" if req.optional else ""
            lines.append(f"  {code}: required: {', '.join(req.required)}{optional}")
    return lines


def _describe_term_rules(inp: TranslationInput) -> list[str]:
    lines = []
    if inp.term_attribute_values:
        lines.append("Term attributes (grammatical metadata, never translated):")
        for attr, values in sorted(inp.term_attribute_values.items()):
            lines.append(f"  .{attr}: one of {', '.join(values)}")
        lines.append("")
    cases = [(code, get_locale(code).term_cases) for code in inp.locales]
    cases = [(code, keys) for code, keys in cases if keys]
    if cases:
        lines.append("Case forms (define the term value as a select on $case):")
        for code, keys in cases:
            lines.append(f"  {code}: keys {', '.join(keys)}; default *[{keys[0]}]")
        lines.append("")
    return lines


def render_user(inp: TranslationInput) -> str:
    unit = inp.unit
    out = [f"Translate the Fluent entry `{unit.id}` into: {', '.join(inp.locales)}.", ""]

    context = [c for c in (unit.resource_comment, unit.group_comment, unit.comment) if c]
    if context:
        out += ["Context comments:", *(f"> {line}" for c in context for line in c.splitlines())]
        out.append("")

    out += [f"Source ({SOURCE_LOCALE}):", "```ftl", unit.source.rstrip("\n"), "```", ""]

    contract_lines = _describe_contract(inp.contract) + _describe_plurals(inp.contract, inp.locales)
    if contract_lines:
        out += ["Must preserve:", *contract_lines, ""]

    if unit.kind is UnitKind.TERM:
        out += _describe_term_rules(inp)

    for code in inp.locales:
        terms = inp.term_context.get(code) or ()
        if terms:
            out += [f"Term definitions in {code}:", "```ftl"]
            out += [t.rstrip("\n") for t in terms]
            out += ["```", ""]

    return "\n".join(out).rstrip("\n") + "\n"


def output_schema(locales: Sequence[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "translations": {
                "type": "object",
                "properties": {code: {"type": "string"} for code in locales},
                "required": list(locales),
                "additionalProperties": False,
            }
        },
        "required": ["translations"],
        "additionalProperties": False,
    }


def build_prompt(inp: TranslationInput) -> Prompt:
    return Prompt(
        version=VERSION,
        system=system_text(),
        user=render_user(inp),
        schema=output_schema(inp.locales),
    )
