"""``native bench`` commands."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from native.locales import TARGET_LOCALES

app = typer.Typer(help="Benchmark: corpus, rule calibration and scored runs.")

ARMS = {"haiku-low": ("claude-haiku-5-5", "low"), "haiku-medium": ("claude-haiku-5-5", "medium")}
SOURCE_COPY = "source-copy"

# Measured on firefox-dev, translate-v4 (low: 900 requests, medium: 300). Output tokens
# per first-round request include thinking, which is most of them (the visible answer
# is about 290). A rough guide, not a quote.
_CHARS_PER_INPUT_TOKEN = 2.35
_OUTPUT_TOKENS_PER_REQUEST = {"low": 743, "medium": 941}
_REPAIR_MARGIN = 1.1
DEFAULT_CACHE = Path(".cache/native.sqlite")


def _corpus():
    from native.bench.corpus import load_firefox

    try:
        return load_firefox()
    except FileNotFoundError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(code=1) from err


def _dollars(requests: int, user_chars: int, system_chars: int, model: str, effort: str) -> float:
    """Rough cost of ``requests`` first-round requests plus their repairs."""
    from native.bench import run as bench

    usage = {
        "input_tokens": round(user_chars / _CHARS_PER_INPUT_TOKEN),
        "cache_read_input_tokens": round(requests * system_chars / _CHARS_PER_INPUT_TOKEN),
        "output_tokens": requests * _OUTPUT_TOKENS_PER_REQUEST[effort],
    }
    return bench.cost(usage, model) * _REPAIR_MARGIN


def _split_name(suite: str) -> str:
    from native.bench.split import SIZES

    prefix, _, name = suite.partition("-")
    if prefix != "firefox" or name not in SIZES:
        typer.echo(f"Unknown suite {suite!r}", err=True)
        raise typer.Exit(code=2)
    return name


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
    cache: Annotated[Path, typer.Option(help="SQLite response cache.")] = DEFAULT_CACHE,
    offline: Annotated[bool, typer.Option(help="Only use cached responses.")] = False,
    sample: Annotated[
        int, typer.Option(min=1, help="Independent draw to run; 1 is the normal run.")
    ] = 1,
    estimate: Annotated[bool, typer.Option(help="Print the cost estimate and stop.")] = False,
    yes: Annotated[bool, typer.Option("--yes", help="Don't ask before spending.")] = False,
    concurrency: Annotated[int, typer.Option(min=1, max=16)] = 4,
) -> None:
    """Translate and score a suite. Paid arms show an estimate and ask first."""
    from native.bench import report
    from native.bench import run as bench
    from native.bench.split import load_split

    name = _split_name(suite)
    if arm != SOURCE_COPY and arm not in ARMS:
        typer.echo(f"Unknown arm {arm!r}", err=True)
        raise typer.Exit(code=2)
    if arm == SOURCE_COPY and sample != 1:
        typer.echo("The source-copy arm has only one sample", err=True)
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
        dollars = _dollars(sizes["requests"], sizes["user"], sizes["system"], model, effort)
        typer.echo(
            f"{suite} on {model} ({effort}), sample {sample}: {sizes['requests']} requests "
            f"plus repairs, roughly ${dollars:.2f} (cached requests are free)"
        )
        if estimate:
            raise typer.Exit()
        if not (offline or yes):
            typer.confirm("Run it?", abort=True)
        provider = CachedProvider(
            ClaudeProvider(model=model, effort=effort),
            ResponseCache(cache),
            offline=offline,
            sample=sample,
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
            **({"Sample": f"{sample} (an independent draw)"} if sample > 1 else {}),
            "Requests": sum(u.requests for u in result.units),
            "Units without a response": sum(u.error is not None for u in result.units),
            "Cost of all requests when first made": f"${bench.cost(result.total_usage, model):.4f}",
        }

    report_name = f"{suite}-{arm}" + (f"-s{sample}" if sample > 1 else "")
    path = report.write(report_name, report.run_report(suite, arm, scores, details))
    for s in scores:
        typer.echo(
            f"{s.locale}: chrF++ {s.chrf:.1f}, QA pass {s.accepted}/{s.entries} "
            f"({s.first_pass} first try)"
        )
    typer.echo(f"wrote {path}")


@app.command()
def stability(
    suite: Annotated[str, typer.Option(help="firefox-dev | firefox-test")] = "firefox-dev",
    arm: Annotated[str, typer.Option(help=" | ".join(ARMS))] = "haiku-low",
    samples: Annotated[int, typer.Option(min=2, help="Compare samples 1 to N.")] = 3,
    cache: Annotated[Path, typer.Option(help="SQLite response cache.")] = DEFAULT_CACHE,
) -> None:
    """Compare independent samples of an arm, from the cache only (free).

    Run each sample first with ``native bench run --sample N``.
    """
    from native.bench import report
    from native.bench import run as bench
    from native.bench.split import load_split
    from native.bench.stability import compare
    from native.prompts.translate import VERSION
    from native.providers import CachedProvider, ResponseCache
    from native.providers.claude import ClaudeProvider

    name = _split_name(suite)
    if arm not in ARMS:
        typer.echo(f"Unknown arm {arm!r}", err=True)
        raise typer.Exit(code=2)
    model, effort = ARMS[arm]
    corpus = _corpus()
    entries = load_split(corpus, name)
    store = ResponseCache(cache)
    runs = []
    for n in range(1, samples + 1):
        provider = CachedProvider(
            ClaudeProvider(model=model, effort=effort), store, offline=True, sample=n
        )
        result = bench.translate(corpus, entries, TARGET_LOCALES, provider)
        if any(u.error is not None or u.repair_error is not None for u in result.units):
            typer.echo(
                f"Sample {n} is not complete in the cache; run "
                f"`native bench run --suite {suite} --arm {arm} --sample {n}` first",
                err=True,
            )
            raise typer.Exit(code=1)
        runs.append(result)
    results = [compare(corpus, entries, runs, c) for c in TARGET_LOCALES]
    details = {"Arm": f"{model}, effort {effort}, prompt {VERSION}", "Samples": samples}
    path = report.write(
        f"{suite}-{arm}-stability", report.stability_report(suite, arm, results, details)
    )
    for r in results:
        low, high = r.chrf_range
        typer.echo(
            f"{r.locale}: identical {r.identical}/{r.entries}, chrF++ between samples "
            f"{r.pairwise_chrf:.1f}, vs reference {low:.1f}-{high:.1f}"
        )
    typer.echo(f"wrote {path}")


@app.command()
def blast(
    suite: Annotated[str | None, typer.Option(help="firefox-dev | firefox-test")] = None,
    ftl: Annotated[
        Path | None,
        typer.Option(help="A Fluent file, run the way `native translate` does: terms first."),
    ] = None,
    arm: Annotated[str, typer.Option(help=" | ".join(ARMS))] = "haiku-low",
) -> None:
    """How many requests each kind of edit re-keys (free: nothing is sent to the model).

    Plan 005, experiment E1, first half: a re-keyed request is asked again, and its new
    answer is a fresh draw. Give a benchmark ``--suite`` or one ``--ftl`` file.
    """
    from native.bench import perturb as experiment
    from native.bench import report
    from native.fluent import FluentParseError, UnitKind, parse_file
    from native.prompts.translate import VERSION
    from native.providers.claude import ClaudeProvider

    if (suite is None) == (ftl is None):
        typer.echo("Give exactly one of --suite and --ftl", err=True)
        raise typer.Exit(code=2)
    if arm not in ARMS:
        typer.echo(f"Unknown arm {arm!r}", err=True)
        raise typer.Exit(code=2)
    model, effort = ARMS[arm]

    if suite is not None:
        from native.bench.split import load_split

        name = _split_name(suite)
        corpus = _corpus()
        inputs = experiment.RunInputs.from_entries(load_split(corpus, name), corpus.terms)
        title, source = f"{suite} — which edits re-key requests", None
        report_name = f"{suite}-blast-radius"
    else:
        assert ftl is not None
        try:
            inputs = experiment.RunInputs.from_units(parse_file(ftl), ftl.name)
        except FluentParseError as err:
            typer.echo(str(err), err=True)
            raise typer.Exit(code=1) from err
        title = f"{ftl.name} — which edits re-key requests"
        source = f"`{ftl.name}`, run like `native translate`: terms in it are translated first"
        report_name = f"blast-radius-{ftl.stem}"

    blasts = experiment.survey(inputs, TARGET_LOCALES, ClaudeProvider(model=model, effort=effort))
    messages = sum(u.kind is UnitKind.MESSAGE for u in inputs.units)
    details = {
        "Arm": f"{model}, effort {effort}, prompt {VERSION}",
        "Requests": len(inputs.units),
    }
    fanout = experiment.term_fanout(inputs)
    path = report.write(
        report_name, report.blast_report(title, source, blasts, fanout, messages, details)
    )
    for b in blasts:
        shown = f"{len(b.rekeyed)}/{b.units} re-keyed" if b.applicable else "not applicable"
        typer.echo(f"{b.name}: {shown} ({b.edited} edited)")
    typer.echo(f"wrote {path}")


@app.command()
def perturb(
    probe: Annotated[str, typer.Option(help="bug-ref | comment-space")] = "bug-ref",
    suite: Annotated[str, typer.Option(help="firefox-dev | firefox-test")] = "firefox-dev",
    arm: Annotated[str, typer.Option(help=" | ".join(ARMS))] = "haiku-low",
    cache: Annotated[Path, typer.Option(help="SQLite response cache.")] = DEFAULT_CACHE,
    offline: Annotated[bool, typer.Option(help="Only use cached responses.")] = False,
    estimate: Annotated[bool, typer.Option(help="Print the cost estimate and stop.")] = False,
    yes: Annotated[bool, typer.Option("--yes", help="Don't ask before spending.")] = False,
    concurrency: Annotated[int, typer.Option(min=1, max=16)] = 4,
) -> None:
    """Do answers move more than they do anyway when a request is edited neutrally?

    Plan 005, experiment E1, second half. Asks the requests the probe changes three ways:
    unchanged (draw 1), unchanged again (draw 2, the control) and perturbed, and compares
    them. Requests the cache already holds are free (``native bench run`` and
    ``--sample 2`` fill it); paid arms show an estimate and ask first.
    """
    from native.bench import perturb as experiment
    from native.bench import report
    from native.bench import run as bench
    from native.bench.split import load_split
    from native.pipeline import RunAbortedError
    from native.prompts.translate import VERSION
    from native.providers import CachedProvider, ResponseCache
    from native.providers.claude import ClaudeProvider

    name = _split_name(suite)
    if arm not in ARMS:
        typer.echo(f"Unknown arm {arm!r}", err=True)
        raise typer.Exit(code=2)
    if probe not in experiment.PROBES:
        typer.echo(f"Unknown probe {probe!r}; choose {' | '.join(experiment.PROBES)}", err=True)
        raise typer.Exit(code=2)

    model, effort = ARMS[arm]
    corpus = _corpus()
    entries = load_split(corpus, name)
    claude = ClaudeProvider(model=model, effort=effort)
    plan = experiment.plan_probe(corpus, entries, probe, TARGET_LOCALES, claude)
    if plan is None:
        typer.echo(f"The probe {probe!r} changes none of the requests; nothing to measure.")
        raise typer.Exit()

    # Looking at the cache must not create it: an estimate of a missing one starts empty.
    store = ResponseCache(cache if cache.exists() or not (estimate or offline) else ":memory:")

    def provider_for(sample: int) -> CachedProvider:
        return CachedProvider(claude, store, offline=offline, sample=sample)

    todo = experiment.pending(plan, provider_for)
    uncached = [p for prompts in todo.values() for p in prompts]
    dollars = _dollars(
        len(uncached),
        sum(len(p.user) for p in uncached),
        len(plan.before_prompts[0].system),
        model,
        effort,
    )
    typer.echo(
        f"{suite} on {model} ({effort}), probe {probe}: {len(plan.entries)} of {plan.total} "
        f"requests change ({plan.detail})"
    )
    for arm_name, prompts in todo.items():
        typer.echo(f"  {arm_name}: {len(prompts)} of {len(plan.entries)} not cached")
    typer.echo(f"roughly ${dollars:.2f} including repairs (cached requests are free)")
    if estimate:
        raise typer.Exit()
    if uncached and not (offline or yes):
        typer.confirm("Run it?", abort=True)

    try:
        runs = experiment.run_probe(plan, provider_for, TARGET_LOCALES, concurrency=concurrency)
    except RunAbortedError as err:
        typer.echo(f"Aborted, no report written: {err}", err=True)
        raise typer.Exit(code=1) from err
    if runs.incomplete():
        typer.echo(
            "Some requests have no answer (not in the cache in offline mode, or the API "
            "failed); no report written",
            err=True,
        )
        raise typer.Exit(code=1)

    usage: dict[str, int] = {}
    for run in (runs.first, runs.redraw, runs.perturbed):
        for k, v in run.usage.items():
            usage[k] = usage.get(k, 0) + v
    results = [experiment.compare_probe(corpus, plan, runs, c) for c in TARGET_LOCALES]
    details = {
        "Arm": f"{model}, effort {effort}, prompt {VERSION}",
        "Cost of the requests made now": f"${bench.cost(usage, model):.4f}",
    }
    path = report.write(
        f"{suite}-{arm}-perturb-{probe}", report.perturb_report(suite, arm, plan, results, details)
    )
    for r in results:
        typer.echo(
            f"{r.locale}: identical {r.control.identical}/{r.entries} when the request is "
            f"unchanged, {r.perturbed.identical}/{r.entries} when perturbed "
            f"(intervals {'separate' if r.separated else 'overlap'})"
        )
    typer.echo(f"wrote {path}")
