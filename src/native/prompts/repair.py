"""Repair prompt: ask for corrected entries after QA found errors (plan 003).

History:

* ``repair-v1`` — the original request restricted to the failing locales, then each
  failing locale's previous entry and its QA errors.

The system prompt is the translation system prompt unchanged, so server-side prompt
caching covers repair rounds too. The prompt quotes the issue details, so the issue
list is part of the cache key: a re-run with the same QA rules replays the same rounds.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from native.prompts import translate
from native.prompts.translate import TranslationInput, output_schema, render_user
from native.providers import Prompt
from native.qa import Issue

VERSION = "repair-v1"


def render_repair_user(
    inp: TranslationInput,
    previous: Mapping[str, str | None],
    issues: Mapping[str, Sequence[Issue]],
) -> str:
    locales = tuple(code for code in inp.locales if code in issues)
    out = [render_user(replace(inp, locales=locales)).rstrip("\n"), ""]
    out.append(
        "Your previous answer failed automated checks. Return a corrected entry for: "
        f"{', '.join(locales)}. Fix every problem listed; keep everything else as it was."
    )
    for code in locales:
        out += ["", f"{code}, previous entry:"]
        text = previous.get(code)
        if text and text.strip():
            out += ["```ftl", text.rstrip("\n"), "```"]
        else:
            out.append("(none)")
        out.append("Problems:")
        out += [f"- {issue}" for issue in issues[code]]
    return "\n".join(out) + "\n"


def build_repair_prompt(
    inp: TranslationInput,
    previous: Mapping[str, str | None],
    issues: Mapping[str, Sequence[Issue]],
) -> Prompt:
    """``previous``: raw model output per locale; ``issues``: the errors to fix, per
    failing locale (only those locales are requested)."""
    locales = tuple(code for code in inp.locales if code in issues)
    return Prompt(
        version=f"{translate.VERSION}+{VERSION}",
        system=translate.system_text(),
        user=render_repair_user(inp, previous, issues),
        schema=output_schema(locales),
    )
