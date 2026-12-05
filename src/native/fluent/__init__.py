"""Fluent parsing and contract extraction."""

from native.fluent.contract import (
    Contract,
    PluralRequirement,
    SelectInfo,
    SelectKind,
    TargetContract,
    TermUse,
    VariableUse,
    extract_contract,
    target_contract,
)
from native.fluent.parse import (
    FluentParseError,
    ParseIssue,
    Unit,
    UnitKind,
    parse_file,
    parse_resource,
    plain_text,
    serialize_entry,
)

__all__ = [
    "Contract",
    "FluentParseError",
    "ParseIssue",
    "PluralRequirement",
    "SelectInfo",
    "SelectKind",
    "TargetContract",
    "TermUse",
    "Unit",
    "UnitKind",
    "VariableUse",
    "extract_contract",
    "parse_file",
    "parse_resource",
    "plain_text",
    "serialize_entry",
    "target_contract",
]
