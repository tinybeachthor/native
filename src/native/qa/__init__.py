"""Deterministic QA rules (plan 003)."""

from native.qa import structural as _structural  # noqa: F401  (registers the rules)
from native.qa.model import QA_VERSION, RULES, CheckInput, Issue, Rule, Severity
from native.qa.validate import Validation, validate_text, validate_unit

__all__ = [
    "QA_VERSION",
    "RULES",
    "CheckInput",
    "Issue",
    "Rule",
    "Severity",
    "Validation",
    "validate_text",
    "validate_unit",
]
