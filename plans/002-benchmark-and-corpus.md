# 002 — Benchmark and translation corpus

Status: in progress (Tier 1 loader, calibration and runner done) · Date: 2026-11-27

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
| Stability | Exact-match rate and mean chrF++ between independent samples of the same arm (3 on dev: `native bench stability`) | Measures how much the cache is "hiding", and the noise floor for comparing arms. |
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

## Findings from the corpus (M3, 2026-11-29)

Pinned in `bench/datasets/firefox.yaml`; 13,423 source entries, no unparseable ones,
human translations for 100% (en-GB, sk), 98.5% (es-ES) and 93.6% (es-MX) of them.

- **en-GB is a weak reference**: 90% of entries equal en-US, so copying the source
  scores 99 chrF++. Judge en-GB by spelling rules (plan 003 D), not chrF.
- **Structural QA does not detect untranslated text**: English passes as Spanish for
  300/300 dev entries. Never report the QA pass rate without a quality metric.
- Address form: sk formal `vy` (678 entries with vy-pronouns, 2 with ty); es-MX `tú`
  (938 entries with tú/tu/ti, against 2 with usted); es-ES **formal** (974 entries with
  su/sus and 497 with formal imperatives, against 18 informal and 0 with tú/tu/ti).
- en-GB uses `-ise`, `colour`, `licence`, `centre`, `cancelled`, "dialogue".
- Slovak quotes: Firefox mostly uses “…” (148 lines) rather than the standard „…“ (10).
- Slovak terms: 10 of 35 have `$case` forms, always the six in `locales/sk-SK.yaml`.
- `ftl.plural.decimals` never applied and `ftl.term.attributes` had no allowed values to
  check (the source terms have no attributes), so neither is calibrated.

The split (`bench/datasets/firefox-{dev,test}.ids`) takes messages that have all four
translations and whose Slovak differs from the source, one per message ID, in equal
strata as far as they last (test has only 30 selects and 22 long texts). Messages get
the human term definitions as context. chrF++ compares rendered strings, so select
syntax doesn't count. References were in public for years and are likely in the
models' training data; the time-split is not built yet.

## First dev run (Haiku 5.5, effort low, `translate-v4`, 2026-11-29)

`bench/reports/firefox-dev-haiku-low.md`: 303 requests, $0.125 ($0.42 per 1,000
messages in four locales); the estimate was $0.18.

| | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|
| chrF++ (source copy) | 99.1 (99.1) | 81.3 (31.7) | 79.6 (31.4) | 69.4 (25.4) |
| Identical to the human text | 262 | 102 | 106 | 76 |

- QA: 297 of 300 pass first try, 300 after repair, no warnings. All three failures are
  the same: for a one-line message with markup the model left out
  `id =`, in every locale at once. One repair round fixed each (since `qa-v3` the ID
  is put back without a request). The loop works live,
  but it has only met this trivial error; a first-try failure rate of 1% says nothing
  about meaning or grammar.
- Address form follows v4: es-ES has no tú/tu/ti (54 su/sus, like the references);
  es-MX is informal (54 tú/tu/ti, references 47); sk uses vy-forms only.
- en-GB scores no better than copying the source. Many differences are the model being
  right or stricter (adds the missing singular, "Finalise"), or house style ("web sites").
  It did leave "CSS color" and "Firefox Color", which the references localise.
- es-ES and es-MX are closer to each other (84.0 chrF++) than the references (78.0).
- Slovak decimals are wrong at least once ("0,5 expirovaných"): needs M4 checks.
- The references contain errors too ("Acivar buscador", "Actualizar carpeta" for a
  noun), and the models have probably seen them. Compare arms, not absolute scores.

## Stability and effort medium (2026-12-04)

Two more independent samples of haiku-low and one haiku-medium run on dev: $0.416 in
all (low $0.128 and $0.131, medium $0.157). Reports:
`bench/reports/firefox-dev-haiku-low-stability.md`, `firefox-dev-haiku-low-s2.md`,
`-s3.md`, `firefox-dev-haiku-medium.md`.

| | en-GB | es-ES | es-MX | sk-SK |
|---|---|---|---|---|
| Identical in all 3 low samples | 97.3% | 43.0% | 44.0% | 37.0% |
| chrF++ between low samples | 99.9 | 91.9 | 92.3 | 87.8 |
| chrF++ vs reference, low (3 samples) | 99.1 | 81.2–81.4 | 79.1–80.3 | 69.4–70.4 |
| chrF++ vs reference, medium | 99.2 | 81.8 | 80.3 | 70.1 |

- **The cache hides a lot.** Without it, more than half of the Spanish and Slovak
  entries come out differently on each draw. Most differences are wording ("Pruebe
  a" / "Intente", "na kartách" / "v kartách"), but some are structure: `[1]` versus
  `[one]` keys, a different access key, an added `[many]` variant. Any cache miss
  (new prompt version, model, termbase) churns about 60% of non-English translations,
  so a prompt bump must not silently re-translate a whole product.
- **Noise floor.** On 300 entries, the chrF++ of one draw moves by up to 1.2 points.
  Differences between single runs smaller than about 1.5 points mean nothing; compare
  arms on several samples or a larger set.
- **Medium is not measurably better.** It sits at or just above the top of the low
  range (es-ES +0.4), costs 25% more, and still writes the wrong Slovak decimal form.
  Medium thinks only 1.3× as much as low (941 output tokens per request against 743).
  Low stays the default; chrF++ can't see grammar, so this needs M4 checks or human
  review before it is settled.
- **QA:** all 17 first-try failures in the four runs (1–2% of entries) were the same
  missing `id =`, and one repair round fixed every one. Pass/fail never changed
  between samples.
- **Missing `id =` is now fixed without a model call** (`qa-v3`, plan 003): the
  reports above were regenerated offline from the same cached responses, and all
  four runs pass QA 300/300 on the first try, with `ftl.id.added` as a warning on 3
  entries per locale in each run. chrF++ moved by at most 0.1. The cost lines no longer
  include the 17 repair requests (about $0.001 in all), so they understate what was
  spent by that much; the actual total was $0.416.

Not known yet: whether Sonnet or Opus is worth its price.

## Steps

1. `bench fetch` for Firefox (pinned SHAs) ✅ + FLORES+ + WMT24++.
2. ✅ Fluent loader that pairs source/target messages by file + ID and tags strata.
3. Seeded errors from the corpus ✅; hand-built challenge set (start with ~50 items, grow with each new rule).
4. Metric runners (sacrebleu chrF++ ✅, COMET, CometKiwi) behind a common interface.
5. ✅ Report generator + committed baseline report.
