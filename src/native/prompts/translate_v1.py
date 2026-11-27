"""Translation prompt, version 1.

Everything here must be a pure function of its inputs: the rendered text is part of the
cache key, so a timestamp, set iteration order or random ID would break determinism.
Changing the template text means bumping ``VERSION``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from native.fluent import Contract, Unit, target_contract
from native.locales import SOURCE_LOCALE, TARGET_LOCALES, get_locale
from native.providers import Prompt

VERSION = "translate-v1"

_SYSTEM_HEAD = f"""\
You are a professional software localiser translating user-interface strings written \
in Fluent (.ftl), Mozilla's localisation format. The source locale is {SOURCE_LOCALE}.

For each requested target locale, return one complete Fluent entry: the same ID \
followed by the translated value and attributes, in valid Fluent syntax.

Fluent rules:
1. Keep the entry ID and every attribute name exactly. Translate attribute values. \
Do not add comments.
2. Variables such as {{ $count }} must appear exactly as in the source; never \
translate or rename them. You may move them to fit the target grammar.
3. Keep every term reference such as {{ -brand-short-name }}. If the target-locale \
term definition provided below has case variants, pass the case the sentence needs, \
e.g. {{ -brand-short-name(case: "gen") }}. Only use case values that the definition \
provides.
4. Plural selects: use the plural categories listed as required for that locale, \
optionally the listed optional ones, and no others. Keep exact numeric keys such as \
[0] from the source. Mark exactly one default variant with *, normally *[other].
5. Other selects (on string variables or term attributes) keep the source keys and \
default.
6. Keep inline markup tags and their data-l10n-name attributes exactly; translate the \
text inside them.
7. An .accesskey value must be a single character that appears in the translated \
.label.
8. Keep function calls such as NUMBER() and DATETIME() and their options unchanged.
9. Use the comments and message ID as context for meaning. Match the length and \
register of the source; these are UI strings.

Return JSON matching the schema: an object "translations" mapping each locale code to \
its Fluent entry as a string. Use real newlines and Fluent indentation for multiline \
entries.
"""


def _system_text() -> str:
    parts = [_SYSTEM_HEAD, "Locale conventions:"]
    for code in TARGET_LOCALES:
        locale = get_locale(code)
        parts.append(f"\n{code} ({locale.name}):")
        parts.extend(f"- {line}" for line in locale.guidance)
    return "\n".join(parts) + "\n"


@dataclass(frozen=True)
class TranslationInput:
    unit: Unit
    contract: Contract
    locales: tuple[str, ...]
    term_context: Mapping[str, Sequence[str]] = field(default_factory=dict)
    """Per target locale: FTL definitions of terms the unit references."""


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
        system=_system_text(),
        user=render_user(inp),
        schema=output_schema(inp.locales),
    )
