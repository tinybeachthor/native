# 002 — Benchmark and translation corpus

Status: proposed · Date: 2026-11-27

## What we need to measure

A generic MT benchmark only answers "is the prose good". This service also has to be
judged on things generic benchmarks ignore:

1. Translation quality against human references.
2. Fluent integrity: placeables, plurals, terms, attributes, markup.
3. Terminology adherence (DNT and mandated translations).
4. Locale-variant correctness (es-ES vs es-MX, en-US → en-GB).
5. Reproducibility / stability.
6. Precision and recall of the deterministic QA rules themselves.
7. Quality of learned termbase suggestions.
8. Cost and latency per message.

No single public dataset covers this, so the benchmark is a **suite** of three tiers.

## Tier 1 (primary): Mozilla Firefox localisation — real Fluent, exact locales

The best-fitting corpus by a wide margin.

- **Source**: [`mozilla-l10n/firefox-l10n-source`](https://github.com/mozilla-l10n/firefox-l10n-source)
  holds the `en-US` source strings.
- **Targets**: [`mozilla-l10n/firefox-l10n`](https://github.com/mozilla-l10n/firefox-l10n)
  holds per-locale folders, including `en-GB`, `es-ES`, `es-MX` and `sk`
  (confirm `sk` when downloading). License MPL-2.0.
- **Why it fits**:
  - It is **native Fluent** (`.ftl`) with variables, terms (`-brand-short-name`),
    select expressions, plurals, attributes (`.label`/`.accesskey`) and inline markup —
    exactly the placeholder problems we want to solve.
  - It has **exactly our four target locales** with human (community, reviewed)
    references, including the hard es-ES/es-MX split and en-GB.
  - Slovak localisation uses term case/gender variants, which stresses the
    "context scoped values" requirement.
  - Message IDs + comments give real context, like a production service would get.
  - Pontoon (Mozilla's l10n platform) has **per-locale terminology** and translation
    memory exports, giving us a gold reference for termbase learning (plan 004).
- **Caveats and mitigations**:
  - *Contamination*: these strings are almost certainly in LLM training data, which
    inflates reference-based scores. Mitigations: (a) a **time-split** held-out set of
    messages added to `firefox-l10n-source` after the model's training cutoff;
    (b) a second Mozilla project (Thunderbird, `thunderbird-l10n`) as a lower-exposure
    domain; (c) report reference-free QE alongside reference metrics.
  - Some locales lag the source; only use messages where the target is present and
    its source hasn't changed since (Pontoon/compare-locales status).
  - Some `.properties`/`.dtd` legacy files remain — use `.ftl` only.

Sampling plan for the prototype:
- **dev**: ~300 messages, stratified: plain text / variables / plurals / terms /
  attributes / markup / long descriptive text.
- **test**: ~1,000 messages, same strata, frozen once chosen (IDs committed in
  `bench/datasets/firefox-test.ids`).
- **time-split**: all messages newer than the model cutoff that have all four locales.

## Tier 2 (general-domain prose quality)

To check we're not overfitting to UI strings:

- **WMT24++** (`google/wmt24pp` on Hugging Face, Apache-2.0): English source,
  ~1k segments per pair across news/social/speech/literary domains, and it
  contains **`en→es_MX`** and **`en→sk_SK`** with professional references. Drop rows
  flagged `is_bad_source`.
- **FLORES+ devtest** (`openlanguagedata/flores_plus`): `eng_Latn → spa_Latn`
  (used as the `es-ES` proxy) and `→ slk_Latn`. Multi-parallel, so the same sentence
  exists in every target — useful for cross-locale consistency checks.
- **en-GB**: no standard MT benchmark exists for en-US → en-GB. Use the Firefox en-GB
  data plus the challenge set below.

## Tier 3: Challenge set (hand-built, in-repo)

A small, version-controlled set of FTL fixtures (`bench/challenge/*.ftl`, ~150
messages) where each item has an expected **property**, not just a reference string.
It doubles as the QA rule test-suite.

Categories:
- Plurals: en `one/other` → sk `one/few/many/other`; decimals; zero handling.
- Terms with case: `{ -brand-short-name }` in genitive/dative/locative contexts (sk).
- Gender agreement driven by term `.gender` attribute (es, sk).
- Variables in positions that force reordering ("{ $count } tabs from { $site }").
- Attributes + accesskeys.
- Markup (`<a data-l10n-name>`, `<strong>`) and escaped braces.
- DNT items: product names, code identifiers, file extensions, URLs, keyboard
  shortcuts (`Ctrl+Shift+T` → `Ctrl+Mayús+T` is *allowed* in es!).
- Mandated terminology (e.g. "bookmark" → "marcador", "záložka").
- Variant traps:
  - es-MX vs es-ES: *computadora/ordenador*, *celular/móvil*, *archivo* (both),
    *vosotros* forms forbidden in es-MX, *coger* avoided in es-MX.
  - en-GB: *color/colour*, *license (noun)/licence*, *trash/bin*, *-ize/-ise*,
    date order, "math/maths".
  - sk: diacritics, T/V address consistency, single-letter prepositions + NBSP,
    Slovak quotes „…“.
- Negation and number preservation (deterministic-detectable meaning errors).
- Deliberately bad translations (seeded errors) to measure QA rule recall.

## Metrics

| Area | Metric | Notes |
|---|---|---|
| Quality (reference) | **chrF++** (sacrebleu), **COMET** (`Unbabel/wmt22-comet-da`) | chrF is cheap and deterministic; COMET correlates better with humans. BLEU reported for continuity only. |
| Quality (reference-free) | **CometKiwi** (`Unbabel/wmt23-cometkiwi-da-xl` or `-xxl`) | Works on the time-split set and on production traffic where there's no reference. Check model license before use. |
| Fluent integrity | % messages passing all structural rules (plan 003) | Hard gate: target ≥ 99.5% after repair. |
| Terminology | Term accuracy = correct mandated terms / expected; DNT preservation rate | From challenge set + Pontoon termbase matches in Firefox data. |
| Variant correctness | Violations per 100 messages of variant rules (es-MX/es-ES, en-GB) | Plus pairwise chrF(es-ES, es-MX) to check they aren't identical copies or wildly different. |
| Stability | Exact-match rate and mean chrF between 5 uncached runs of the same request | Measures how much the cache is "hiding". |
| QA rules | Precision / recall of each rule on the seeded-error challenge items and on a manually labelled 100-message sample | Rules that fire too often get demoted to warnings. |
| Repair loop | % fixed by auto-fix, % fixed by re-prompt, % left `needs_review` | |
| Termbase learning | Precision@k of suggested terms vs Pontoon terminology; inconsistency findings confirmed by a human | Plan 004. |
| Cost / latency | Input/output tokens, $ per 1k messages, p50/p95 latency, cache hit rate | |

Human evaluation (later): MQM-style error annotation on 100 messages per locale for
the final prototype comparison; native speakers needed for sk and es-MX.

## Benchmark arms

- Baseline: source copied as-is (sanity floor for chrF/QA).
- Claude Haiku 5.5 (the default) at `effort: low` and `medium`, prompt v1, no termbase.
- Same + termbase injection.
- Same + validation/repair loop.
- Claude Sonnet 5.5 / Opus 5.5 arms for quality comparison (does the extra cost buy
  measurably better translations?).
- (optional) Local open-weight model with greedy decoding, for the determinism study.

## Harness

- `bench/datasets/` loaders that normalise everything into
  `{id, source_ftl, context, locale, reference_ftl | None, tags[]}`.
- `native bench run --suite firefox-dev --arm opus-low` writes JSONL results +
  a Markdown report into `bench/reports/<date>-<suite>-<arm>.md`.
- Raw data downloaded into `data/` (git-ignored) by `native bench fetch`, pinned to a
  commit SHA of each repo / dataset revision so reports are reproducible.
- Every LLM call goes through the cache, so re-running a report is free and exact.
- Before running the full test set, measure cost on dev and get an explicit go-ahead.

## Steps

1. `bench fetch` for Firefox (pinned SHAs) + FLORES+ + WMT24++.
2. Fluent loader that pairs source/target messages by file + ID and tags strata.
3. Build the challenge set (start with ~50 items, grow with each new rule).
4. Metric runners (sacrebleu, COMET, CometKiwi) behind a common interface.
5. Report generator + committed baseline report.
