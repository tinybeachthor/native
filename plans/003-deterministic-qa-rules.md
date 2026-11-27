# 003 — Deterministic QA rules and repair loop

Status: proposed · Date: 2026-11-27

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
  - Address form consistency (configured `tú`), no mixing with `usted`.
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

## Calibration

- Run every rule over Firefox human references for all four locales. A rule that
  fires on > 2% of human references is either wrong or must be a warning.
- Seeded-error challenge items measure recall.
- Thresholds (similarity, length ratio, chrF band) are stored in
  `locales/<locale>.yaml` with the dataset revision they were calibrated on.

## Steps

1. Issue model + rule registry + runner; structural rules (A) with fixtures.
2. Preservation (B) and typography (C) with auto-fixes.
3. Locale config files and variant rules (D).
4. Hunspell + LanguageTool integration with rendered plural variants (E).
5. Embeddings + cross-locale checks (F, G), calibrated on Firefox references.
6. Repair loop in the pipeline.
