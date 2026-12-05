# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project

Prototype of an on-demand translation service: LLM translation of Fluent (`.ftl`)
messages from `en-US` into `en-GB`, `es-ES`, `es-MX`, `sk-SK`, verified by
deterministic QA rules and a terminology base. Read `README.md` and the plans before
making design changes.

## Plans

- Plans live in `plans/` as `NNN-short-slug.md` (three digits, zero-padded:
  `001-…`, `002-…`). Take the next free number; never renumber or reuse a number.
- Each plan starts with `# NNN — Title` and a `Status:` line
  (`proposed` / `accepted` / `in progress` / `done` / `superseded by NNN`) and date.
- A substantial change of direction gets a new plan that supersedes the old one;
  update the old plan's status rather than rewriting history.
- Keep the plan table in `README.md` in sync.

## Locales

- Source: `en-US`. Targets: `en-GB`, `es-ES`, `es-MX`, `sk-SK` (BCP 47 casing in code
  and config). Mozilla data uses `sk` for Slovak — map it at the loader boundary.
- Per-locale settings (CLDR plural categories, address form, quotes, thresholds,
  variant word lists) belong in `locales/<locale>.yaml`, not hard-coded in rules.

## Engineering rules

- **Determinism is a system property.** Every LLM call goes through the
  content-addressed cache. The cache key must include everything that affects the
  output: source FTL, message ID, context/comment, locales, termbase snapshot hash,
  prompt version, model ID, effort, and (for repair rounds) the issue list. If you
  change a prompt template, bump its `prompt_version`.
- Do not send `temperature`/`top_p`/`top_k` to the Claude API — current models reject
  them. Use structured outputs for response shape.
- QA rules must be pure functions (no network, no LLM, no clock). Each rule has an ID,
  severity, fixture tests in `tests/qa/`, and is calibrated against Firefox human
  references (a rule firing on > 2% of references is wrong or must be a warning).
- Fluent is parsed with `fluent.syntax`; never manipulate FTL with regexes.
- Use the official `anthropic` SDK; default model `claude-haiku-5-5` unless a
  benchmark arm says otherwise.
- Benchmark runs cost money: run on the dev split first and confirm with the user
  before running a full test set.
- Downloaded corpora go in `data/` (git-ignored) and are pinned to a commit / dataset
  revision.

## Code map

- `src/native/fluent/parse.py` — FTL → `Unit`s (message/term + comments); junk is an error.
- `src/native/fluent/contract.py` — `Contract` (what a translation must preserve) and
  `target_contract()` (adds the target locale's CLDR plural requirements).
- `src/native/locales.py` — locale config from `locales/*.yaml`; plural categories
  come from CLDR via Babel (required = reached by integers 0–1000, rest optional).
- `src/native/providers/` — `Provider` protocol (`payload()` builds the exact request,
  `execute()` sends it), `ClaudeProvider`, and `CachedProvider` + `ResponseCache`
  (SQLite; key = sha256 of provider name + canonical payload JSON, + sample number
  for extra benchmark draws).
- `src/native/prompts/translate.py` — prompt template (`VERSION`, history in the module
  docstring); pure function of its inputs.
  The system prompt must stay identical across messages (server-side prompt caching).
- `src/native/fluent/render.py` — `fluent.runtime` rendering with sample arguments
  (variable types from `$x (Type)` comments and usage; numbers per plural category;
  floats, not `Decimal`, which picks the wrong category); stubs unknown references.
- `src/native/qa/` — `model.py` (`Issue`, `Severity`, `Rule`, registry, `QA_VERSION`),
  `structural.py` (family A rules; each yields repair-ready detail strings),
  `validate.py` (`validate_text` parses model output and puts back a missing `id =`
  with the warning `ftl.id.added`; `validate_unit` runs the rules).
  Fixture tests in `tests/qa/`; `tests/fixtures/ftl/sk-browser.ftl` must stay clean.
- `src/native/prompts/repair.py` — repair prompt (`repair-v1`): original prompt for the
  failing locales + previous output + error list; same system prompt.
- `src/native/pipeline.py` — terms first, then messages with accepted target term
  definitions as context; validate → repair (max 2 rounds, stop on no progress) →
  keep the best candidate; `needs_review` entries are not written. `report()` is the
  JSON QA report. `translation_input()` builds a unit's prompt inputs; keep it the only
  place that does, because `bench/perturb.py` relies on it to build the same requests.
- `src/native/terms.py` — allowed term attribute values across a set of units.
- `src/native/bench/` — `fetch.py` (pinned checkouts → `data/firefox`), `corpus.py`
  (source/human pairs by file + ID), `calibrate.py` (firing rate per applicable
  reference), `seeded.py` (damaged references → rule recall), `split.py` (frozen ID
  lists in `bench/datasets/`), `score.py` (chrF++ on rendered text), `run.py`,
  `stability.py` (independent samples compared; `--sample N` salts the cache key),
  `perturb.py` (plan 005 E1: which edits change which requests' cache keys, free; and a
  paid probe that asks the changed requests again unchanged and perturbed, so an edit's
  effect is read against run-to-run noise; add a perturbation there to test a new kind
  of edit), `report.py` (Markdown in `bench/reports/`, committed), `cli.py`. After
  changing a rule, bump `QA_VERSION` and run `native bench calibrate`; check both tables.
- `src/native/cli.py` — `native` CLI (Typer).
- `tests/fixtures/ftl/` — hand-written FTL fixtures; extend them for new cases.
- `tests/fakes.py` — `FakeProvider`; tests never call the real API. Echoing the
  source is QA-clean only for en-GB/es-ES/es-MX (sk needs `few` and `$case`).

## Commands

```bash
uv sync                      # install
uv run pytest                # tests
uv run ruff check . && uv run ruff format --check .
uv run native inspect FILE.ftl -l sk-SK     # print contracts as JSON
uv run native translate FILE.ftl --show-prompt        # render prompt, no API call
uv run native translate FILE.ftl -l sk-SK -o out      # calls the API (costs money)
uv run native translate FILE.ftl --offline            # cache only
uv run native check SOURCE.ftl TARGET.ftl -l sk-SK    # QA rules on an existing file
uv run native bench fetch                             # corpus, ~35 MB, once
uv run native bench calibrate                         # rules vs. human references, free
uv run native bench run --suite firefox-dev --arm haiku-low --estimate   # no API call
uv run native bench run --suite firefox-dev --arm haiku-low              # asks, costs money
uv run native bench run --suite firefox-dev --arm haiku-low --sample 2   # another draw, costs money
uv run native bench stability --suite firefox-dev --arm haiku-low --samples 3  # cache only, free
uv run native bench blast --ftl FILE.ftl                  # which edits re-key which requests, free
uv run native bench blast --suite firefox-dev             # same on the dev split, free
uv run native bench perturb --probe bug-ref --estimate    # no API call
uv run native bench perturb --probe bug-ref               # asks, costs money (cached requests free)
```

