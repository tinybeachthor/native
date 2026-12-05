# native — on-demand translation service (prototype)

An LLM-backed translation service for UI strings that treats the model as a
*proposer* and verifies every result with deterministic rules.

- **Source locale:** `en-US`
- **Target locales (prototype):** `en-GB`, `es-ES`, `es-MX`, `sk-SK`
- **Format:** [Fluent](https://projectfluent.org/) (`.ftl`) — variables, terms,
  plurals, select expressions and attributes are first-class, so placeholders get
  grammatically correct, context-scoped values instead of plain substitution.

## Core ideas

1. **Reproducible output.** Every translation is keyed by a fingerprint of its inputs
   (source, context, locale, termbase snapshot, prompt version, model). Same inputs ⇒
   same output from the cache. (Sampling temperature can't be set on current Claude
   models, and never guaranteed bitwise determinism anyway — see
   [plan 001](plans/001-prototype-architecture.md).)
2. **Deterministic QA.** Placeholders, plural categories, terminology, typography,
   locale-variant rules (es-ES vs es-MX, en-US → en-GB), grammar/spelling,
   source similarity and cross-locale consistency are checked by code. Failures are
   auto-fixed or sent back to the model with the exact issue list.
3. **Terminology control.** A versioned termbase of do-not-translate items and
   mandated translations, enforced in prompts and in validation, with suggestions
   mined from translation history.

## Status

- **M0** done: Fluent parsing into translation units, and contract extraction
  (variables, terms, attributes, selects/plurals, markup) with CLDR plural
  requirements per target locale.
- **M1** done: Claude translation (default `claude-haiku-5-5`) with structured output,
  a content-addressed SQLite response cache, and prompt `translate-v4`. Terms are
  translated first and their target definitions (e.g. Slovak case forms) are given
  to the messages that use them. The 15-entry fixture translates into all four
  locales for about half a US cent (measured with v3; v4 has not been run yet);
  re-runs are served from the cache.
- **M2** done: 22 structural QA rules (placeholders, terms and case arguments,
  selects, CLDR plural categories, markup, access keys, term metadata, runtime
  rendering) check every translation. Locales with errors are re-prompted with the
  issue list (up to 2 cached rounds); what still fails is `needs_review`, left out of
  the output and listed in `<out>/<file>.qa.json`.
- **M3** started: Firefox corpus (13k entries × 4 locales), rules calibrated on the
  human translations, seeded errors, dev/test split, chrF++ and a benchmark runner.
  First dev run (Haiku 5.5, low effort, 300 messages, $0.125): chrF++ 81 es-ES,
  80 es-MX, 69 sk-SK; all pass QA after repair. Uncached draws differ in over half
  the non-English entries, and a single run's chrF++ moves by up to 1.2 points; effort
  medium isn't measurably better. See [`bench/reports/`](bench/reports/) and plan 002.

```bash
uv run native inspect tests/fixtures/ftl/browser.ftl -l sk-SK
```

```bash
uv run native translate tests/fixtures/ftl/browser.ftl --show-prompt
```

```bash
uv run native translate tests/fixtures/ftl/browser.ftl -o out
```

The last one calls the API (needs `ANTHROPIC_API_KEY`); re-running it is served from
`.cache/native.sqlite` and costs nothing. `--offline` refuses to call the API at all.

```bash
uv run native check tests/fixtures/ftl/browser.ftl tests/fixtures/ftl/sk-browser.ftl -l sk-SK
```

`check` runs the QA rules on an existing translation, such as a human reference.

Plans:

| # | Plan |
|---|---|
| 001 | [Prototype architecture](plans/001-prototype-architecture.md) |
| 002 | [Benchmark and translation corpus](plans/002-benchmark-and-corpus.md) |
| 003 | [Deterministic QA rules and repair loop](plans/003-deterministic-qa-rules.md) |
| 004 | [Termbase, DNT list and learning](plans/004-termbase-and-learning.md) |
| 005 | [Deterministic translation model: research survey](plans/005-deterministic-translation-model-research.md) |

## Benchmark at a glance

- **Primary:** Mozilla Firefox localisation
  ([`firefox-l10n-source`](https://github.com/mozilla-l10n/firefox-l10n-source) +
  [`firefox-l10n`](https://github.com/mozilla-l10n/firefox-l10n)) — real Fluent files
  with human references for exactly our four locales.
- **General domain:** WMT24++ (`en→es_MX`, `en→sk_SK`) and FLORES+ devtest
  (`spa_Latn`, `slk_Latn`).
- **Challenge set:** hand-built FTL fixtures for plurals, term cases, DNT, variant
  traps and seeded errors.

## Planned stack

Python 3.12+ with `uv`, the `anthropic` SDK (default model `claude-haiku-5-5`; override with `--model`),
`fluent.syntax` / `fluent.runtime`, `babel` (CLDR), LanguageTool + Hunspell,
`sacrebleu` / COMET for evaluation, SQLite for cache and translation memory.

## Development

```bash
uv sync
```

```bash
uv run pytest
```

```bash
uv run ruff check . && uv run ruff format --check .
```

## Benchmark commands

```bash
uv run native bench fetch
```

```bash
uv run native bench calibrate
```

```bash
uv run native bench run --suite firefox-dev --arm source-copy
```

```bash
uv run native bench run --suite firefox-dev --arm haiku-low --estimate
```

Without `--estimate`, a paid arm shows the estimate and asks before it spends anything.

To measure run-to-run stability, run extra samples of an arm (each is an independent
draw with its own cache entries, and costs as much as the first), then compare them
from the cache:

```bash
uv run native bench run --suite firefox-dev --arm haiku-low --sample 2
```

```bash
uv run native bench stability --suite firefox-dev --arm haiku-low --samples 3
```

To see how stable translations are under edits to the *input* (plan 005), count which
edits change which requests' cache keys. Nothing is sent to the model:

```bash
uv run native bench blast --ftl tests/fixtures/ftl/browser.ftl
```

```bash
uv run native bench blast --suite firefox-dev
```

Then measure whether a neutral edit moves answers beyond run-to-run noise. This asks the
requests the edit changes three ways (unchanged, unchanged again, perturbed), so it
costs money; it shows the estimate and asks first, and requests already in the cache
are free:

```bash
uv run native bench perturb --probe bug-ref --estimate
```
