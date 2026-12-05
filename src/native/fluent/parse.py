"""Parse Fluent resources into translation units.

A *unit* is one message or term together with the comments that give it context.
Parsing is strict: any ``Junk`` entry makes the resource invalid, because a unit we
cannot parse is a unit we cannot validate.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from fluent.syntax import FluentParser, FluentSerializer, ast


class UnitKind(StrEnum):
    MESSAGE = "message"
    TERM = "term"


@dataclass(frozen=True)
class Unit:
    """A single translatable entry with its context."""

    id: str
    """Message ID (``hello``) or term ID including the dash (``-brand-name``)."""
    kind: UnitKind
    entry: ast.Message | ast.Term
    source: str
    """Canonical FTL serialisation of the entry (without its comment)."""
    comment: str | None = None
    """Comment attached directly to the entry (``#``)."""
    group_comment: str | None = None
    """The closest preceding group comment (``##``)."""
    resource_comment: str | None = None
    """All resource comments (``###``) in the file, joined."""


@dataclass(frozen=True)
class ParseIssue:
    entry_line: int
    """Line where the invalid entry starts — usually what a human wants to see."""
    line: int
    """Line where the parser detected the error (may be past the entry, e.g. at EOF)."""
    column: int
    code: str
    message: str
    content: str


class FluentParseError(ValueError):
    def __init__(self, issues: list[ParseIssue]):
        self.issues = issues
        details = "; ".join(f"line {i.entry_line}: {i.code} {i.message}" for i in issues)
        super().__init__(f"Fluent resource contains {len(issues)} invalid entr(y/ies): {details}")


_parser = FluentParser(with_spans=True)
_serializer = FluentSerializer()


def _line_col(text: str, offset: int) -> tuple[int, int]:
    line = text.count("\n", 0, offset) + 1
    col = offset - (text.rfind("\n", 0, offset) + 1) + 1
    return line, col


def _junk_issues(text: str, junk: ast.Junk) -> list[ParseIssue]:
    entry_line, _ = _line_col(text, junk.span.start)
    issues = []
    for annotation in junk.annotations:
        offset = annotation.span.start if annotation.span else junk.span.start
        line, col = _line_col(text, offset)
        issues.append(
            ParseIssue(
                entry_line, line, col, annotation.code, annotation.message, junk.content.rstrip()
            )
        )
    return issues


def serialize_entry(entry: ast.Message | ast.Term) -> str:
    """Serialise an entry to canonical FTL, without its attached comment."""
    bare = entry.clone()
    bare.comment = None
    return _serializer.serialize_entry(bare)


def plain_text(pattern: ast.Pattern | None) -> str | None:
    """The stripped text of a pattern without placeables, else None (``masculine``)."""
    if pattern is None or not all(isinstance(e, ast.TextElement) for e in pattern.elements):
        return None
    return "".join(e.value for e in pattern.elements).strip() or None


def parse_resource(text: str) -> list[Unit]:
    """Parse FTL text into units. Raises :class:`FluentParseError` on any junk."""
    resource = _parser.parse(text)

    issues: list[ParseIssue] = []
    units: list[Unit] = []
    resource_comments: list[str] = []
    group_comment: str | None = None

    # Resource comments apply to the whole file regardless of position.
    for entry in resource.body:
        if isinstance(entry, ast.ResourceComment):
            resource_comments.append(entry.content)
    resource_comment = "\n".join(resource_comments) or None

    for entry in resource.body:
        if isinstance(entry, ast.Junk):
            issues.extend(_junk_issues(text, entry))
        elif isinstance(entry, ast.GroupComment):
            group_comment = entry.content or None
        elif isinstance(entry, ast.Message | ast.Term):
            kind = UnitKind.TERM if isinstance(entry, ast.Term) else UnitKind.MESSAGE
            prefix = "-" if kind is UnitKind.TERM else ""
            units.append(
                Unit(
                    id=f"{prefix}{entry.id.name}",
                    kind=kind,
                    entry=entry,
                    source=serialize_entry(entry),
                    comment=entry.comment.content if entry.comment else None,
                    group_comment=group_comment,
                    resource_comment=resource_comment,
                )
            )

    if issues:
        raise FluentParseError(issues)
    return units


def parse_file(path: str | Path) -> list[Unit]:
    return parse_resource(Path(path).read_text(encoding="utf-8"))
