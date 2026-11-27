"""Command-line interface."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from native.fluent import FluentParseError, extract_contract, parse_file, target_contract
from native.locales import TARGET_LOCALES

app = typer.Typer(help="On-demand translation service prototype.", no_args_is_help=True)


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
    try:
        units = parse_file(path)
    except FluentParseError as err:
        for issue in err.issues:
            typer.echo(
                f"{path}:{issue.entry_line}: {issue.code} {issue.message} "
                f"(detected at {issue.line}:{issue.column})",
                err=True,
            )
        raise typer.Exit(code=1) from err

    locales = locale or list(TARGET_LOCALES)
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
