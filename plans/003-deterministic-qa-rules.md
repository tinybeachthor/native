# 003 — Deterministic QA rules and repair loop

Status: in progress (steps 1 and 6 done in M2; A calibrated in M3) · Date: 2026-11-27

## Principle

The LLM proposes; deterministic code disposes. Every check here is a pure function of
`(source message, target messages for all locales, termbase snapshot, locale config)`
and returns a list of issues:

```python
Issue(rule_id, severity: "error" | "warning", locale, message_id,
      span, detail, fix: AutoFix | None)
```

- `error` blocks acceptance; `warning` is logged and surfaced.
- `AutoFix` is a pure transformation that can be applied without the LLM.
- Issues without an auto-fix are fed back to the LLM as a repair prompt (max 2 rounds),
  then the message is marked `needs_review`.

Rules are versioned (`qa_version`), and their precision/recall is tracked by the
benchmark (plan 002). Rules live under `src/native/qa/<family>.py`, each with
fixtures in `tests/qa/`.

## Rule families

### A. Structural (Fluent) — all `error`

| ID | Check |
|---|---|
| `ftl.parse` | Target parses with `fluent.syntax`, no `Junk` entries. |
| `ftl.id` | Message/term ID unchanged. |
| `ftl.variables` | Set of `$variables` in target == set in source (no missing, no invented). |
| `ftl.terms` | Term references preserved; term arguments (`case:`) use keys that exist in the target locale's term definition. |
| `ftl.attributes` | Same attribute names as source. |
| `ftl.select.selector` | Each select expression keeps the same selector. |
| `ftl.plural.categories` | Plural variant keys ⊆ CLDR categories for the target locale (from `babel`); exactly one default `*[...]`; numeric keys (`[0]`) allowed only if in source. |
| `ftl.plural.coverage` | Integer-relevant categories present (sk: `one`, `few`, `other`; `many` warned if missing — decimals only). |
| `ftl.markup` | Inline HTML/markup tags and `data-l10n-name` values preserved and balanced. |
| `ftl.accesskey` | `.accesskey` is a single character found in the translated `.label`. |
| `ftl.render` | Message renders via `fluent.runtime` for every sample argument set without errors. |

Implemented in M2 (`src/native/qa/structural.py`, `qa_version` `qa-v1`), with these
additions and refinements from the first live runs:

| ID | Severity | Check |
|---|---|---|
| `ftl.value` | error | Value present exactly when the source has one. |
| `ftl.functions` | error | Variables keep their `NUMBER()` / `DATETIME()` call (options may change). |
| `ftl.messages` | error | Same message references as the source. |
| `ftl.term.arguments` | error | `case:` (any named term argument) is a key of the target term's select on that parameter; checked only when the term definition is known. |
| `ftl.select` | error | Non-plural selects keep selector, keys and default; a translation may *add* a plural select on a source variable (e.g. Slovak `{ $count } kariet`), nothing else. |
| `ftl.plural.decimals` | warning | A `NUMBER()` selector with fraction digits covers the locale's decimal categories (sk `many`). Integer counts don't need them, so this replaces the blanket "`many` missing" warning. |
| `ftl.plural.default` | warning | Plural default is `*[other]`. |
| `ftl.term.attributes` | error | Term attributes (`.gender`) keep one of the allowed English values — caught v1 translating `masculine` to `masculino` / `mužský`. |
| `ftl.term.cases` | error | In locales with `term_cases`, a term value is a `$case` select with exactly those keys, first as default. |
| `ftl.term.uninflected` | warning | All case forms identical (Slovak `Firefox` in every case). |

Not checked: the order of variables and markup (translations reorder them), and the
number of times a tag appears (an added plural select repeats it per variant).
`ftl.render` stubs referenced terms and messages that aren't available, so missing
context never shows up as a rendering error; it mostly catches unknown functions and
missing term attributes.

### B. Preservation — mostly `error`

| ID | Check |
|---|---|
| `keep.numbers` | Numbers, versions, percentages in source appear in target (locale-normalised: `1,5` vs `1.5` allowed per locale). |
| `keep.urls` | URLs, emails, file paths, `{ "{" }` escapes identical. |
| `keep.code` | Code-like tokens (`camelCase`, `snake_case`, `--flags`, file extensions) preserved. |
| `keep.dnt` | Every DNT termbase entry matched in source appears verbatim in target. |
| `term.mandated` | Mandated translation used (lemma-aware match for sk/es so inflected forms count). |
| `untranslated` | Target identical to source for non-DNT content, or language-ID (e.g. `lingua`) says target is English (not applicable to en-GB). |

### C. Form and typography — mostly auto-fixable

| ID | Check | Fix |
|---|---|---|
| `ws.edges` | Leading/trailing whitespace parity. | trim/pad |
| `ws.double` | No double spaces. | collapse |
| `punct.final` | Final punctuation parity (`.`, `:`, `…`, `?`, `!`). | warning only |
| `punct.es.inverted` | es: sentence ending `?`/`!` has opening `¿`/`¡`. | re-prompt |
| `punct.ellipsis` | Consistent ellipsis char per locale config. | replace |
| `quotes.locale` | Locale quote style (sk `„…“`, es `«…»` or `“…”` per config, en-GB `‘…’`/`“…”` per config). | replace |
| `sk.nbsp.prep` | NBSP after single-letter prepositions/conjunctions (`v`, `s`, `z`, `k`, `o`, `u`, `a`, `i`) — configurable. | insert |
| `case.title` | Capitalisation style: en-US Title Case UI labels → es/sk sentence case. | warning |
| `length.ratio` | Length ratio vs source within per-locale bounds (e.g. es 0.8–1.6, sk 0.7–1.5); tighter bound for strings tagged as constrained UI. | warning |

### D. Locale variant rules — `error` unless noted

Data-driven from `locales/<locale>.yaml` so linguists can extend them without code.

- **en-GB**
  - Spelling map US→GB (`color→colour`, `center→centre`, `license(n)→licence`,
    `-ize/-ise` per config, `-yze→-yse`, `-or→-our` list-based, `program→programme`
    except software). Auto-fix with word-boundary + case preservation.
  - Lexical map (`trash→bin`? only where termbase says so) — warning.
  - en-GB should be *near-identical* to en-US: edit distance beyond the spelling map
    ⇒ `warning` (likely the model paraphrased).
- **es-ES**
  - Lexical preferences (`ordenador`, `móvil`, …) — warning.
  - Address form consistency (configured `usted`), no mixing with `tú`.
- **es-MX**
  - Forbidden forms: `vosotros/vosotras`, `os` clitic, 2nd-person-plural verb endings
    (`-áis`, `-éis`, `-ís` on known verb list) — error.
  - Lexical preferences (`computadora`, `celular`, `carpeta`…), avoid `coger` — warning.
  - Must not be a verbatim copy of es-ES when es-ES contains an ES-only lexeme.
- **sk-SK**
  - Diacritics present (ASCII-only Slovak text with words that require diacritics ⇒
    error via Hunspell lookup).
  - T/V address consistency (configured form) — detect `ty/vy` pronouns and verb
    endings (`-š` vs `-te`) — error if mixed.

### E. Linguistic

- `spell` — Hunspell (`en_GB`, `es_ES`, `es_MX`, `sk_SK`) on rendered strings, ignoring
  DNT/termbase tokens and placeables. Warning (spellers have false positives on UI
  vocabulary; promote to error only for high-confidence dictionaries).
- `grammar` — LanguageTool (self-hosted, pinned version, so it's deterministic),
  run on every **rendered plural variant** (sk with 1/2/5/1.5) to catch agreement
  errors such as `5 záložky` vs `5 záložiek`. Rule allow/deny list per locale.
- `negation` — if source contains a negation marker (`not`, `n't`, `never`, `no`,
  `without`) the target must contain one for that locale (es `no`, `nunca`, `sin`, `ni`;
  sk `ne-` prefix, `nie`, `bez`, `nikdy`). Warning.

### F. Semantic similarity (deterministic model inference)

Embedding models run on CPU in eval mode with a pinned version are deterministic.

- `sim.source` — cosine(LaBSE(source), LaBSE(target)) below a per-locale threshold ⇒
  warning (threshold calibrated on Firefox references, e.g. 5th percentile).
- `qe.kiwi` — CometKiwi score below threshold ⇒ warning (optional; heavier model).

### G. Cross-locale consistency

Compare all targets of the same message with each other, not only with the source:

| ID | Check |
|---|---|
| `x.structure` | Same number of sentences / list items / select variants (modulo plural categories) across locales. |
| `x.numbers` | Same numbers across all locales. |
| `x.es-variants` | chrF(es-ES, es-MX) within calibrated band: too low ⇒ one of them drifted in meaning; differences must be explained by variant lexicon or address form (diff tokens not in the variant maps ⇒ warning). |
| `x.en-gb` | en-GB vs en-US diff restricted to spelling/lexical maps (see D). |
| `x.outlier` | If one locale fails `sim.source` and the others pass, flag that locale specifically. |
| `x.terms` | Where termbase gives translations for multiple locales, all locales used them (not just some). |

## Repair loop

```
issues = validate(all_locales)
apply auto-fixes → re-validate
while errors remain and round < 2:
    re-prompt with: original request + previous output + issue list (rule_id, span, detail)
    re-validate
if errors remain: status = needs_review (best candidate kept, issues stored)
```

The repair prompt only asks for the failing locales. Each round is a cache key of its
own (includes the issue list), so re-runs are reproducible.

As implemented in M2 (`repair-v1`, `src/native/prompts/repair.py`):

- The repair prompt is the original user prompt restricted to the failing locales,
  then each locale's previous raw output and its error list. The system prompt is the
  translation system prompt unchanged (server-side prompt caching).
- Only errors trigger a repair and are quoted; warnings are reported but not sent.
- A round that returns the same output for every failing locale ends the loop: the
  next request would be identical and would be answered from the cache.
- The kept candidate per locale has the fewest errors, then fewest warnings, then the
  earliest round. `needs_review` entries are left out of the output files (Fluent
  falls back to `en-US`) and kept with their issues in `<out>/<stem>.qa.json`.
- A non-fatal provider error during repair keeps the earlier candidates; a fatal one
  aborts the run like any other.
- Only accepted term translations are passed to messages as context and QA input.

## Calibration

- Run every rule over Firefox human references for all four locales. A rule that
  fires on > 2% of human references is either wrong or must be a warning.
- Seeded-error challenge items measure recall.
- Thresholds (similarity, length ratio, chrF band) are stored in
  `locales/<locale>.yaml` with the dataset revision they were calibrated on.

`native check SOURCE TARGET -l LOCALE` runs the rules on any translation file, which
is how the Firefox references will be checked in M3.

### Result (`qa-v2`, `bench/reports/calibration-qa-v2.md`)

`qa-v1` rejected 1.0–1.9% of the references per locale; `qa-v2` rejects at most 0.022%.
Rates are per entry a rule *applies* to (`Rule.applies`). The rules were adjusted on
the same references, so this is a fit, not a held-out result.

- Fixed: `PLATFORM()` is known; rendering errors the source shares are not reported;
  only HTML elements, custom elements and `data-l10n-name` tags count as markup; terms
  may add attributes; a single-variant source select may be dropped; `[1]` covers
  `one`; no plural agreement is required when the number isn't shown; `ftl.terms`
  ignores references that only serve as a selector; self-references no longer crash.
- `ftl.accesskey` is a **warning**: it fires on 11% of es-MX references. Those are
  English keys left in place (120 of 124 in `qa-v1`), so the references are wrong, not
  the rule, but the 2% limit has no exception. Warnings don't trigger repair.
- `ftl.term.cases` only checks `$case` selects that exist; a Slovak term without one is
  the warning `ftl.term.no-cases`. `ftl.term.arguments.unused` (warning) split off.
- Known blind spot: if the source select has only `*[other]` and shows the number, a
  missing `one` is not reported (en-GB references leave it out in 9% of plurals): 61
  of the 800 seeded plural errors. The other 18 that get through drop a Slovak `few`
  from a select that shows no number, and in all 18 `few` and `other` read the same.

### `qa-v3`: put a missing `id =` back (2026-12-04)

In all four dev runs the only first-try failure (17 of 1200 entries, always every
locale of one message) was the model returning the value of a one-line message without
`id =`. `validate_text` now tries `<id> = <text>` when the text does not parse, and
accepts it only if the parser reads one entry with the source's shape: the same ID, a
value exactly when the source has one, and the same attributes. Attributes without an
ID (`.label = x`) therefore still fail. The fix is reported as the warning
`ftl.id.added` (applied while parsing, like `ftl.parse`; not part of the calibration
tables), so it is visible but does not cost a repair request. The references
are unchanged: `calibration-qa-v3.md` equals v2.

## Steps

1. ✅ Issue model + rule registry + runner; structural rules (A) with fixtures.
2. Preservation (B) and typography (C) with auto-fixes.
3. Locale config files and variant rules (D).
4. Hunspell + LanguageTool integration with rendered plural variants (E).
5. Embeddings + cross-locale checks (F, G), calibrated on Firefox references.
6. ✅ Repair loop in the pipeline.
