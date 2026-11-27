# 004 — Termbase, do-not-translate list and learning

Status: proposed · Date: 2026-11-27

## Goal

A version-controlled corpus of:

1. **Do-not-translate (DNT)** items — product names, brands, code identifiers,
   keyboard keys (where locale keeps them), units.
2. **Predetermined translations** — a source term with its mandated translation per
   locale, optionally with grammatical metadata.
3. **Suggestions** — candidates for (1) and (2) mined from translation history, which
   a human accepts or rejects.

## Data model

Files in `termbase/` (YAML, one file per domain), loaded into an in-memory index.
The snapshot hash of all accepted entries is part of every translation cache key
(plan 001), so changing the termbase invalidates exactly the affected translations.

```yaml
- id: bookmark
  source: bookmark            # en-US lemma
  pos: noun
  match: lemma                # exact | lemma | regex
  case_sensitive: false
  note: "Saved link in the browser, not a paper bookmark."
  translations:
    en-GB: bookmark
    es-ES: marcador
    es-MX: marcador
    sk-SK:
      lemma: záložka
      gender: feminine
  status: accepted            # accepted | suggested | rejected
  source_of_truth: manual     # manual | pontoon | mined
- id: firefox
  source: Firefox
  dnt: true
  fluent_term: -brand-short-name   # prefer the Fluent term over the literal
  translations:
    sk-SK:
      forms: { nom: Firefox, gen: Firefoxu, dat: Firefoxu, acc: Firefox, loc: Firefoxe, ins: Firefoxom }
      gender: masculine
```

### Bridge to Fluent terms

Where an entry has inflected forms and/or gender, the termbase can **generate Fluent
term definitions** per locale (`-brand-short-name` with a `$case` selector and
`.gender` attribute). Messages then reference the term instead of embedding the
literal, so the "context-scoped value" lives in one place and the translator only has
to choose the case. A rule in plan 003 (`ftl.terms`) checks the chosen case exists.

## Enforcement

1. **Matching** — for each source message, find termbase entries by exact match,
   lemma match (`simplemma` or spaCy for en), or regex. Matches inside placeables are
   ignored.
2. **Prompt injection** — only the matched entries (not the whole termbase) go into
   the prompt as a compact table per target locale; this keeps prompts small and
   cache keys precise.
3. **Validation** — `keep.dnt`, `term.mandated`, `x.terms` (plan 003). For sk/es,
   the check accepts inflected forms by lemmatising the target (or matching listed
   `forms`).

## Learning / suggestions

All mining runs offline (`native termbase suggest`) and writes to
`termbase/suggestions/<date>.yaml` with evidence; nothing is auto-accepted.

### DNT candidates

- Tokens left unchanged across **all** target locales in ≥ N translated messages
  (strong signal: if es, sk and en-GB all keep it, it's probably a name).
- Code-like patterns (camelCase, ALL_CAPS, dotted identifiers, extensions, URLs).
- Capitalised multi-word names not at sentence start, appearing ≥ N times.
- Evidence: counts per locale, example message IDs.

### Translation-pair candidates

1. **Term extraction (source)** — n-grams (1–4) filtered by POS patterns (noun
   phrases), ranked by frequency × C-value; stop-word filtered.
2. **Alignment** — word alignment between source and each target
   (`simalign` with a multilingual encoder, or `eflomal`); collect the aligned target
   span per occurrence and lemmatise it.
3. **Consistency statistic** — if source term *X* maps to target lemma *Y* in ≥ 80%
   of ≥ 5 occurrences ⇒ suggest `X → Y`.
4. **Inconsistency report** — if *X* maps to *Y1* and *Y2* with no dominant choice ⇒
   report for review (this is also a QA finding about the existing corpus).
5. **LLM-assisted extraction (optional)** — ask Claude for terminology candidates with
   structured output for a batch of messages; cached; treated as low-confidence
   suggestions that still need the statistical evidence above to rank high.

### Feedback from production

- Every human edit to a `needs_review` translation is diffed; repeated substitutions
  (same source term, same replacement) become suggestions.
- Repair-loop failures on `term.mandated` that a human resolves by changing the
  *termbase* (not the translation) are logged as termbase corrections.

## Evaluation

- Seed: import Mozilla Pontoon terminology for the four locales as a gold reference
  (`source_of_truth: pontoon`).
- Hold out half of the gold terms; mine suggestions from the Firefox corpus; report
  precision@k / recall against the held-out half.
- Measure termbase effect on the benchmark: term accuracy and chrF/COMET with vs
  without termbase injection (plan 002 arms).

## CLI

```
native termbase list [--locale sk-SK] [--status suggested]
native termbase add bookmark --es-ES marcador --sk-SK záložka
native termbase suggest --from data/firefox --min-count 5
native termbase review termbase/suggestions/2026-11-27.yaml   # accept/reject interactively
native termbase export-ftl --locale sk-SK > terms.ftl           # generated Fluent terms
```

## Steps

1. YAML schema + loader + snapshot hash; DNT and mandated-term validation rules.
2. Matching (exact + lemma) and prompt injection.
3. Fluent term generation for entries with forms/gender.
4. Pontoon terminology import as gold.
5. DNT mining, then alignment-based pair mining + inconsistency report.
6. Review CLI and evaluation report.
