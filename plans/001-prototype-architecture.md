# 001 — Prototype architecture

Status: in progress (M0–M2 done, M3 started) · Date: 2026-11-27

## Goal

An on-demand translation service that takes Fluent (`.ftl`) messages authored in
`en-US` and produces translations for `en-GB`, `es-ES`, `es-MX` and `sk-SK` that are:

1. **Reproducible** — the same input (source, context, termbase, prompt, model) always
   yields the same output.
2. **Checked by deterministic rules** — structure, placeholders, plurals, terminology,
   grammar, locale conventions and cross-locale consistency are verified by code, not
   by asking the LLM whether it did a good job.
3. **Context-aware for placeholders** — Fluent variables, terms, select expressions and
   plural categories survive translation and are adapted to the target grammar
   (e.g. Slovak `one/few/many/other`, grammatical case on terms).
4. **Terminology-controlled** — a termbase of do-not-translate (DNT) items and mandated
   translations is enforced, and new entries are suggested from translation history.

Non-goals for the prototype: UI, multi-tenant auth, formats other than Fluent,
languages beyond the four targets, human review workflow beyond a CLI.

## Key constraint: "temperature 0" is not available on Claude

The original idea was to run the LLM at temperature 0 for deterministic output.
On the current Claude API, sampling parameters (`temperature`, `top_p`, `top_k`) are
rejected on current models, and even where temperature 0 was accepted it never
guaranteed bit-identical output (batching and floating point non-determinism on the
serving side). So determinism has to be a **property of the system**, not of the
model call:

| Mechanism | What it gives us |
|---|---|
| Content-addressed translation cache | Identical request ⇒ identical stored answer, forever. The LLM is only called on a cache miss. |
| Request fingerprint | `sha256(source_ftl, message_id, comment/context, target_locale, termbase_snapshot_hash, prompt_version, model_id, effort)` — any change is an explicit new key. |
| Structured outputs | JSON schema constrained response (`output_config.format`) removes formatting variance. |
| Deterministic post-processing | Auto-fixes (whitespace, quotes, NBSP, spelling maps) are pure functions. |
| Deterministic candidate selection | If N candidates are generated, pick by QA score, ties broken by stable ordering. |
| Stability metric | Benchmark measures run-to-run agreement on cache misses (see plan 002). |
| Pluggable provider | `Provider` interface so a local open-weight model with greedy decoding + batch-invariant inference can be compared for true bitwise determinism. |

Default provider: Claude via the official `anthropic` Python SDK, model
`claude-haiku-5-5`, adaptive thinking, explicit `effort` (start at `low`, sweep in
the benchmark), structured outputs. More capable models (`claude-sonnet-5-5`,
`claude-opus-5-5`) are benchmark arms; the benchmark decides whether the default
should move up. Haiku 5.5 has no server-side refusal fallback, so a safety decline
fails that unit instead of being retried on another model.

## Pipeline

```
          ┌──────────────┐
 .ftl ──▶ │ 1. Parse     │  fluent.syntax AST, extract per-message units + comments
          └──────┬───────┘
                 ▼
          ┌──────────────┐
          │ 2. Analyse   │  placeables, select expressions, plural selectors,
          │              │  term refs, attributes, markup; termbase matches
          └──────┬───────┘
                 ▼
          ┌──────────────┐   hit
          │ 3. Cache     │ ─────▶ result
          └──────┬───────┘
                 ▼ miss
          ┌──────────────┐
          │ 4. Translate │  LLM, structured output: target FTL message per locale,
          │              │  with required placeables + target plural categories +
          │              │  relevant termbase entries in the prompt
          └──────┬───────┘
                 ▼
          ┌──────────────┐
          │ 5. Validate  │  deterministic rules (plan 003): structural, terminology,
          │              │  locale conventions, grammar/spelling, similarity,
          │              │  cross-locale consistency
          └──────┬───────┘
                 ▼
          ┌──────────────┐
          │ 6. Repair    │  auto-fix pure-rule issues; otherwise re-prompt with the
          │              │  issue list (max 2 rounds); else mark `needs_review`
          └──────┬───────┘
                 ▼
          ┌──────────────┐
          │ 7. Store     │  cache + translation memory + issue log
          └──────┬───────┘
                 ▼
          ┌──────────────┐
          │ 8. Learn     │  offline: termbase suggestions (plan 004)
          └──────────────┘
```

All four target locales of one message are translated together in one request so the
model (and the validator) can see them side by side; `es-MX` and `es-ES` in particular
are produced as deliberate variants of each other, and `en-GB` as a localisation of
`en-US` rather than a translation.

## Fluent handling (placeholders done properly)

Fluent is the canonical format because it already models what plain substitution
can't:

- **Variables** `{ $count }`, `{ $user }` — must be preserved exactly; never translated.
- **Terms** `{ -brand-short-name }` — shared, reusable values defined per locale.
  In Slovak a term can carry case forms:
  ```ftl
  -brand-short-name =
      { $case ->
         *[nom] Firefox
          [gen] Firefoxu
          [dat] Firefoxu
      }
  ```
  and a message references `{ -brand-short-name(case: "gen") }`. The translator must
  pick the right case for the sentence; the validator checks the case key exists.
- **Term attributes** for grammatical gender: `-brand-name = Foo` with
  `.gender = masculine`, used in select expressions for agreement in es/sk.
- **Select expressions / plurals** `{ $count -> [one] … *[other] … }` — source has
  `en` categories (`one`, `other`); targets need their own CLDR categories
  (`sk`: `one`, `few`, `many`, `other`). The translator is told the target categories;
  the validator checks them against CLDR data.
- **Attributes** `.label`, `.title`, `.accesskey`, `.aria-label` — each translated,
  accesskey must be a character in the translated label.
- **Inline markup** (`<a data-l10n-name="link">`) — preserved and balanced.

How the message is presented to the LLM: the raw FTL source of the message plus a
machine-generated "contract" (required variables, terms with available case/gender
attributes, target plural categories, attributes, markup). The response is FTL per
locale; it is parsed with `fluent.syntax` and checked against the contract.
Rendering with `fluent.runtime` using sample arguments (one value per plural
category, e.g. `sk`: 1, 2, 5, 1.5) produces concrete strings for grammar/spelling
checks.

## Proposed stack (prototype)

- Python 3.12+, `uv` for env/deps, `pytest`, `ruff`.
- `anthropic` SDK; `fluent.syntax`, `fluent.runtime`; `babel` (CLDR plural rules);
  `language_tool_python` against a local LanguageTool server; Hunspell dictionaries;
  `sacrebleu`, `unbabel-comet` (eval only); a multilingual sentence-embedding model
  (e.g. LaBSE) for similarity; SQLite for cache / TM / issue log.
- CLI first (`typer`), thin HTTP API (`fastapi`) once the core is stable.

## Proposed repository layout

```
src/native/
  fluent/        parse, contract extraction, render with sample args
  providers/     Provider interface, Claude provider, cache wrapper
  prompts/       versioned prompt templates (prompt_version is part of the cache key)
  qa/            deterministic rules, one module per rule family (plan 003)
  termbase/      model, matching, enforcement, suggestion mining (plan 004)
  pipeline.py    orchestration: analyse → cache → translate → validate → repair
  cli.py
locales/         per-locale config: plural categories, address form, typography
termbase/        versioned termbase files (YAML)
bench/           benchmark harness, dataset loaders, reports (plan 002)
data/            downloaded corpora (git-ignored)
tests/
plans/
```

## Milestones

1. **M0 — Skeleton** ✅: repo layout, uv project, CI-able `pytest`, Fluent parse +
   contract extraction with unit tests on hand-written FTL fixtures.
   `native inspect` prints contracts. Rendering with sample args (`fluent.runtime`)
   moves to M2, where the QA rules first need it.
2. **M1 — Translate one message** ✅: Claude provider with structured output, cache,
   prompt v3; CLI `native translate file.ftl -l …`. Live run on the fixture: all
   entries valid Fluent; findings feed the QA rules (plan 003) and termbase (plan 004).
   Terms are translated before messages and their target definitions are passed as
   context (and so are part of the message cache key). Refusal fallback
   (`fallbacks: "default"`) is sent only for models that support it (not the
   Haiku 5.5 default); the served model is recorded in the cache.
3. **M2 — Structural QA** ✅: plan 003 structural rules (20 rules, `qa-v1`), rendering
   with sample arguments per plural category (`fluent.runtime`), repair loop
   (`repair-v1`, up to 2 rounds), per-run QA report, and `native check` for existing
   translations. The cached v3 fixture output passes every rule (one warning: the
   uninflected Slovak brand); the v1 responses fail on translated `.gender` values and
   missing Slovak case forms, as intended. Calibration against Firefox references
   waits for the corpus loader in M3.
4. **M3 — Benchmark v0**: Firefox subset + challenge set loaders, chrF/COMET/QA-pass
   metrics, stability metric (plan 002). Done so far: pinned corpus, rule calibration
   (`qa-v2`), seeded errors, dev/test split, chrF++, source-copy baseline, runner,
   first Haiku dev run (plan 002). Open: arm comparison, stability, COMET, challenge set, Tier 2, time-split.
5. **M4 — Locale + linguistic QA**: locale conventions, LanguageTool/Hunspell,
   similarity and cross-locale checks.
6. **M5 — Termbase**: enforcement, DNT, Fluent term generation (plan 004).
7. **M6 — Learning**: suggestion mining from TM and from the Firefox corpus; evaluate
   suggestions against Pontoon terminology.
8. **M7 — Service**: HTTP API wrapping the pipeline.

Each milestone ends with a benchmark run committed to `bench/reports/` so regressions
are visible.

## Open questions

- ~~Address form in es-ES~~: formal `usted`, like Firefox (decided 2026-11-29, prompt
  v4). This plan first claimed Firefox uses `tú` in both Spanish locales; the corpus
  says only es-MX does (plan 002, findings).
- ~~Slovak address form~~: formal `vy`, confirmed. ~~en-GB spelling~~: `-ise`, confirmed.
- Budget for benchmark runs (cost per full run must be measured in M3 before scaling up).
