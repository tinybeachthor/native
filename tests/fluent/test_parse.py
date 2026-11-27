import pytest

from native.fluent import FluentParseError, UnitKind, parse_file, parse_resource

from ..conftest import FIXTURES


def test_units_in_file_order(browser_units):
    ids = list(browser_units)
    assert ids[0] == "-brand-short-name"
    assert ids[1] == "newtab-welcome"
    assert ids[-1] == "last-synced"
    assert len(ids) == 15


def test_term_and_message_kinds(browser_units):
    assert browser_units["-brand-short-name"].kind is UnitKind.TERM
    assert browser_units["newtab-welcome"].kind is UnitKind.MESSAGE


def test_comments_are_attached_as_context(browser_units):
    unit = browser_units["tabs-from-site"]
    assert "$count (Number)" in unit.comment
    assert unit.group_comment == "Plain text and variables"
    assert unit.resource_comment.startswith("Hand-written fixtures")


def test_group_comment_carries_forward(browser_units):
    assert browser_units["privacy-notice"].group_comment == "Terms, attributes, markup"
    assert browser_units["update-restart"].comment is None


def test_source_is_canonical_ftl_without_comment(browser_units):
    source = browser_units["account-greeting"].source
    assert source == "account-greeting = Hello, { $user }!\n"


def test_source_round_trips(browser_units):
    for unit in browser_units.values():
        (reparsed,) = parse_resource(unit.source)
        assert reparsed.id == unit.id
        assert reparsed.source == unit.source


def test_junk_raises_with_location():
    with pytest.raises(FluentParseError) as excinfo:
        parse_file(FIXTURES / "junk.ftl")
    (issue,) = excinfo.value.issues
    assert issue.entry_line == 3
    assert issue.line == 4  # parser only notices the missing "}" at end of file
    assert issue.code == "E0003"
    assert "broken-message" in issue.content


def test_empty_resource():
    assert parse_resource("") == []
