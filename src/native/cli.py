"""Command-line interface."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from native.bench.cli import app as bench_app
from native.fluent import FluentParseError, extract_contract, parse_file, target_contract
from native.locales import TARGET_LOCALES, get_locale
from native.pipeline import DEFAULT_REPAIR_ROUNDS
from native.providers.claude import DEFAULT_MODEL
from native.terms import term_attribute_values

app = typer.Typer(help="On-demand translation service prototype.", no_args_is_help=True)
app.add_typer(bench_app, name="bench")

DEFAULT_CACHE = Path(".cache/native.sqlite")


def _parse_or_exit(path: Path):
    try:
        return parse_file(path)
    except FluentParseError as err:
        for issue in err.issues:
            typer.echo(
                f"{path}:{issue.entry_line}: {issue.code} {issue.message} "
                f"(detected at {issue.line}:{issue.column})",
                err=True,
            )
        raise typer.Exit(code=1) from err


def _locales_or_exit(locales: list[str] | None) -> tuple[str, ...]:
    codes = tuple(locales or TARGET_LOCALES)
    for code in codes:
        if code not in TARGET_LOCALES:
            typer.echo(f"Unsupported target locale {code!r}; use {TARGET_LOCALES}", err=True)
            raise typer.Exit(code=2)
        get_locale(code)
    return codes


@app.callback()
def main() -> None:
    """Keep ``native`` a command group even while it has a single subcommand."""


@app.command()
def inspect(
    path: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)],
    locale: Annotated[
        list[str] | None,
        typer.Option("--locale", "-l", help="Target locale(s) to specialise the contract for."),
    ] = None,
) -> None:
    """Print the translation contract of every message and term in an FTL file as JSON."""
    units = _parse_or_exit(path)
    locales = _locales_or_exit(locale)
    out = []
    for unit in units:
        contract = extract_contract(unit)
        out.append(
            {
                "id": unit.id,
                "comment": unit.comment,
                "group_comment": unit.group_comment,
                "source": unit.source,
                "contract": contract.to_dict(),
                "targets": {
                    code: [p.__dict__ for p in target_contract(contract, code).plurals]
                    for code in locales
                },
            }
        )
    typer.echo(json.dumps(out, indent=2, ensure_ascii=False))


@app.command()
def translate(
    path: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)],
    locale: Annotated[
        list[str] | None, typer.Option("--locale", "-l", help="Target locale(s); default all.")
    ] = None,
    out: Annotated[
        Path, typer.Option("--out", "-o", help="Output directory: <out>/<locale>/<file>.")
    ] = Path("out"),
    model: Annotated[str, typer.Option(help="Claude model ID.")] = DEFAULT_MODEL,
    effort: Annotated[str, typer.Option(help="low | medium | high | xhigh | max")] = "low",
    cache: Annotated[Path, typer.Option(help="SQLite response cache.")] = DEFAULT_CACHE,
    offline: Annotated[
        bool, typer.Option(help="Only use cached responses; never call the API.")
    ] = False,
    concurrency: Annotated[int, typer.Option(min=1, max=16)] = 4,
    repair_rounds: Annotated[
        int, typer.Option(min=0, max=5, help="Re-prompts per entry while QA finds errors.")
    ] = DEFAULT_REPAIR_ROUNDS,
    show_prompt: Annotated[
        bool, typer.Option(help="Print the prompt for the first entry and exit.")
    ] = False,
) -> None:
    """Translate an en-US FTL file into the target locales, with QA and repair.

    Writes <out>/<locale>/<file> with every accepted entry and <out>/<stem>.qa.json
    with every candidate, issue and status.
    """
    from native.pipeline import RunAbortedError, translate_units
    from native.prompts.translate import TranslationInput, build_prompt
    from native.providers import CachedProvider, ResponseCache
    from native.providers.claude import ClaudeProvider

    units = _parse_or_exit(path)
    locales = _locales_or_exit(locale)

    if show_prompt:
        if not units:
            raise typer.Exit()
        first = units[0]
        allowed = term_attribute_values(units).get(first.id, {})
        prompt = build_prompt(
            TranslationInput(first, extract_contract(first), locales, {}, allowed)
        )
        typer.echo(f"--- system ({prompt.version}) ---\n{prompt.system}")
        typer.echo(f"--- user ---\n{prompt.user}")
        typer.echo(f"--- schema ---\n{json.dumps(prompt.schema, indent=2)}")
        raise typer.Exit()

    provider = CachedProvider(
        ClaudeProvider(model=model, effort=effort), ResponseCache(cache), offline=offline
    )
    try:
        run = translate_units(
            units, locales, provider, concurrency=concurrency, repair_rounds=repair_rounds
        )
    except RunAbortedError as err:
        typer.echo(f"Aborted, no files written: {err}", err=True)
        raise typer.Exit(code=1) from err

    for code in locales:
        target = out / code / path.name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(run.resource(code), encoding="utf-8")
        typer.echo(f"wrote {target}")
    report = out / f"{path.stem}.qa.json"
    report.write_text(json.dumps(run.report(), indent=2, ensure_ascii=False) + "\n")
    typer.echo(f"wrote {report}")

    for code in locales:
        counts = run.status_counts(code)
        typer.echo(
            f"{code}: {counts['ok']} ok, {counts['warnings']} with warnings, "
            f"{counts['needs_review']} need review"
        )
    failed = [u for u in run.units if not u.ok]
    hits = sum(u.cached for u in run.units)
    requests = sum(u.requests for u in run.units)
    typer.echo(
        f"{len(run.units)} entries, {len(run.units) - len(failed)} ok, {len(failed)} failed; "
        f"requests {requests}, cache hits {hits}/{len(run.units)} entries; "
        f"new tokens {run.usage or 0}"
    )
    for unit in run.units:
        if unit.error:
            typer.echo(f"  {unit.unit_id}: {unit.error}", err=True)
        if unit.repair_error:
            typer.echo(f"  {unit.unit_id}: {unit.repair_error}", err=True)
        for res in unit.locales.values():
            for issue in res.issues:
                typer.echo(f"  {unit.unit_id} [{res.locale}] {issue.severity}: {issue}", err=True)
    if failed:
        raise typer.Exit(code=1)


@app.command()
def check(
    source: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)],
    target: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)],
    locale: Annotated[str, typer.Option("--locale", "-l", help="Locale of TARGET.")],
    as_json: Annotated[bool, typer.Option("--json", help="Print issues as JSON.")] = False,
) -> None:
    """Run the QA rules on an existing translation (e.g. a human reference) of SOURCE.

    Entries missing from TARGET are counted, not reported: Fluent falls back for them.
    Exits 1 if any error-severity issue is found.
    """
    from native.fluent import UnitKind
    from native.qa import Severity, validate_unit

    source_units = _parse_or_exit(source)
    (code,) = _locales_or_exit([locale])
    translated = {u.id: u for u in _parse_or_exit(target)}
    term_defs = {uid: u for uid, u in translated.items() if u.kind is UnitKind.TERM}
    allowed = term_attribute_values(source_units)

    issues = []
    missing = 0
    for unit in source_units:
        if unit.id not in translated:
            missing += 1
            continue
        result = validate_unit(unit, code, translated[unit.id], term_defs, allowed.get(unit.id))
        issues.extend(result.issues)

    if as_json:
        typer.echo(json.dumps([i.to_dict() for i in issues], indent=2, ensure_ascii=False))
    else:
        for issue in issues:
            typer.echo(f"{target}: {issue.unit_id}: {issue.severity}: {issue}")
    errors = sum(i.severity is Severity.ERROR for i in issues)
    checked = len(source_units) - missing
    typer.echo(
        f"{checked} entries checked, {missing} missing; "
        f"{errors} errors, {len(issues) - errors} warnings",
        err=True,
    )
    if errors:
        raise typer.Exit(code=1)
