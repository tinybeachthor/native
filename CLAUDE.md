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
- Use the official `anthropic` SDK; default model `claude-opus-5-5` unless a
  benchmark arm says otherwise.
- Benchmark runs cost money: run on the dev split first and confirm with the user
  before running a full test set.
- Downloaded corpora go in `data/` (git-ignored) and are pinned to a commit / dataset
  revision.

## Commands (once the project is scaffolded)

```bash
uv sync                      # install
uv run pytest                # tests
uv run ruff check . && uv run ruff format --check .
uv run native translate FILE.ftl --locales en-GB,es-ES,es-MX,sk-SK
uv run native bench run --suite firefox-dev --arm opus-low
```
