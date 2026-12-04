"""``native bench`` commands."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from native.locales import TARGET_LOCALES

app = typer.Typer(help="Benchmark: corpus, rule calibration and scored runs.")

ARMS = {"haiku-low": ("claude-haiku-5-5", "low"), "haiku-medium": ("claude-haiku-5-5", "medium")}
SOURCE_COPY = "source-copy"

# Measured on the 15 cached translate-v3 calls at effort low: output tokens include
# thinking, so they are far more than the visible text. A rough guide, not a quote.
_CHARS_PER_INPUT_TOKEN = 2.35
_OUTPUT_TOKENS_PER_CHAR = 1 / 0.76
_REPAIR_MARGIN = 1.3


def _corpus():
    from native.bench.corpus import load_firefox

    try:
        return load_firefox()
    except FileNotFoundError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(code=1) from err


@app.command()
def fetch() -> None:
    """Download the pinned Firefox corpus into data/firefox (about 35 MB)."""
    from native.bench import fetch as f

    for name, checkout in f.firefox_checkouts().items():
        changed = f.fetch(checkout, f.DATA / "firefox" / name)
        typer.echo(f"{name}: {checkout.commit[:10]} {'fetched' if changed else 'up to date'}")


@app.command()
def split() -> None:
    """Regenerate the dev/test ID lists (they change only with the corpus)."""
    from native.bench.split import SIZES, ids_path, write_split

    write_split(_corpus())
    for name in SIZES:
        typer.echo(f"wrote {ids_path(name)}")


@app.command()
def calibrate() -> None:
    """Run the QA rules over every human reference; exit 1 if an error rule misfires."""
    from native.bench import report
    from native.bench.calibrate import calibrate as run
    from native.bench.seeded import measure
    from native.qa import QA_VERSION

    corpus = _corpus()
    stats = run(corpus, TARGET_LOCALES)
    totals = {code: sum(1 for _ in corpus.pairs(code)) for code in TARGET_LOCALES}
    recall = measure(corpus, TARGET_LOCALES)
    path = report.write(
        f"calibration-{QA_VERSION}", report.calibration_report(stats, totals, recall)
    )
    typer.echo(f"wrote {path}")
    over = [s for s in stats if s.over_limit]
    for s in over:
        typer.echo(f"over limit: {s.rule.id} {s.locale} {s.rate:.2%}", err=True)
    if over:
        raise typer.Exit(code=1)


@app.command()
def run(
    suite: Annotated[str, typer.Option(help="firefox-dev | firefox-test")] = "firefox-dev",
    arm: Annotated[str, typer.Option(help=f"{SOURCE_COPY} | {' | '.join(ARMS)}")] = SOURCE_COPY,
    cache: Annotated[Path, typer.Option(help="SQLite response cache.")] = Path(
        ".cache/native.sqlite"
    ),
    offline: Annotated[bool, typer.Option(help="Only use cached responses.")] = False,
    estimate: Annotated[bool, typer.Option(help="Print the cost estimate and stop.")] = False,
    yes: Annotated[bool, typer.Option("--yes", help="Don't ask before spending.")] = False,
    concurrency: Annotated[int, typer.Option(min=1, max=16)] = 4,
) -> None:
    """Translate and score a suite. Paid arms show an estimate and ask first."""
    from native.bench import report
    from native.bench import run as bench
    from native.bench.split import SIZES, load_split

    prefix, _, name = suite.partition("-")
    if prefix != "firefox" or name not in SIZES:
        typer.echo(f"Unknown suite {suite!r}", err=True)
        raise typer.Exit(code=2)
    if arm != SOURCE_COPY and arm not in ARMS:
        typer.echo(f"Unknown arm {arm!r}", err=True)
        raise typer.Exit(code=2)

    corpus = _corpus()
    entries = load_split(corpus, name)
    if arm == SOURCE_COPY:
        scores = [bench.score_source_copy(corpus, entries, c) for c in TARGET_LOCALES]
        details: dict[str, object] = {"Arm": "untranslated source, no API calls"}
    else:
        from native.pipeline import RunAbortedError
        from native.prompts.translate import VERSION
        from native.providers import CachedProvider, ResponseCache
        from native.providers.claude import ClaudeProvider

        model, effort = ARMS[arm]
        sizes = bench.prompt_sizes(corpus, entries, TARGET_LOCALES)
        usage = {
            "input_tokens": round(sizes["user"] / _CHARS_PER_INPUT_TOKEN),
            "cache_read_input_tokens": round(
                sizes["requests"] * sizes["system"] / _CHARS_PER_INPUT_TOKEN
            ),
            "output_tokens": round(sizes["output"] * _OUTPUT_TOKENS_PER_CHAR),
        }
        dollars = bench.cost(usage, model) * _REPAIR_MARGIN
        typer.echo(
            f"{suite} on {model} ({effort}): {sizes['requests']} requests plus repairs, "
            f"roughly ${dollars:.2f} (calibrated at effort low; cached requests are free)"
        )
        if estimate:
            raise typer.Exit()
        if not (offline or yes):
            typer.confirm("Run it?", abort=True)
        provider = CachedProvider(
            ClaudeProvider(model=model, effort=effort), ResponseCache(cache), offline=offline
        )
        try:
            result = bench.translate(
                corpus, entries, TARGET_LOCALES, provider, concurrency=concurrency
            )
        except RunAbortedError as err:
            typer.echo(f"Aborted, no report written: {err}", err=True)
            raise typer.Exit(code=1) from err
        scores = [bench.score_run(corpus, entries, result, c) for c in TARGET_LOCALES]
        details = {
            "Arm": f"{model}, effort {effort}, prompt {VERSION}",
            "Requests": sum(u.requests for u in result.units),
            "Units without a response": sum(u.error is not None for u in result.units),
            "Cost of all requests when first made": f"${bench.cost(result.total_usage, model):.4f}",
        }

    path = report.write(f"{suite}-{arm}", report.run_report(suite, arm, scores, details))
    for s in scores:
        typer.echo(
            f"{s.locale}: chrF++ {s.chrf:.1f}, QA pass {s.accepted}/{s.entries} "
            f"({s.first_pass} first try)"
        )
    typer.echo(f"wrote {path}")
