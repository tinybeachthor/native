from native.fluent import extract_contract, parse_file, parse_resource
from native.fluent.render import (
    SAMPLE_DATE,
    VarType,
    render_unit,
    sample_arguments,
    sample_numbers,
    variable_types,
)

from ..conftest import FIXTURES

SK = {u.id: u for u in parse_file(FIXTURES / "sk-browser.ftl")}


def test_variable_types_from_comment_and_usage(browser_units, browser_contracts):
    # "$count (Number)" in the comment makes $count a number even without a select.
    unit = browser_units["tabs-from-site"]
    assert variable_types([browser_contracts["tabs-from-site"]], unit.comment) == {
        "count": VarType.NUMBER,
        "site": VarType.STRING,
    }
    assert variable_types([browser_contracts["last-synced"]]) == {"date": VarType.DATE}
    assert variable_types([browser_contracts["file-size"]]) == {"size": VarType.NUMBER}
    assert variable_types([browser_contracts["shortcut-hint"]]) == {"platform": VarType.STRING}


def test_target_plural_makes_a_number():
    source = extract_contract(parse_resource("m = { $n } items\n")[0])
    target = extract_contract(parse_resource("m = { $n ->\n  [one] a\n *[other] b\n}\n")[0])
    assert variable_types([source, target]) == {"n": VarType.NUMBER}


def test_sample_numbers_cover_every_category():
    assert sample_numbers("sk-SK") == (1, 2, 3, 0.5, 0, 5)
    assert sample_numbers("en-GB") == (1, 0, 2, 0.5)


def test_sample_arguments_vary_one_number_at_a_time():
    sets = sample_arguments({"n": VarType.NUMBER, "s": VarType.STRING}, "en-GB")
    assert sets == [
        {"n": 1, "s": "Example"},
        {"n": 0, "s": "Example"},
        {"n": 2, "s": "Example"},
        {"n": 0.5, "s": "Example"},
    ]
    assert sample_arguments({"d": VarType.DATE}, "sk-SK") == [{"d": SAMPLE_DATE}]


def test_render_slovak_plural_forms():
    types = {"size": VarType.NUMBER}
    texts = {r.args[0][1]: r.text for r in render_unit(SK["file-size"], "sk-SK", types)}
    assert texts == {
        "1": "1 megabajt",
        "2": "2 megabajty",
        "3": "3 megabajty",
        "0.5": "0,5 megabajta",
        "0": "0 megabajtov",
        "5": "5 megabajtov",
    }


def test_render_uses_term_context_and_stubs_the_rest():
    term = SK["-brand-short-name"]
    (with_term,) = render_unit(SK["update-restart"], "sk-SK", {}, [term])
    assert with_term.text == "Reštartujte Firefox pre aktualizáciu"
    assert with_term.errors == ()
    (stubbed,) = render_unit(SK["brand-updated"], "sk-SK", {})
    assert stubbed.errors == ()  # stub term has a .gender, the select takes the default
    (ref,) = render_unit(SK["about-dialog-title"], "sk-SK", {})
    assert ref.errors == ()


def test_render_term_probes_every_case():
    renderings = render_unit(SK["-brand-short-name"], "sk-SK", {})
    assert [(r.path, r.text) for r in renderings] == [
        ("-brand-short-name", "Firefox"),
        ('-brand-short-name(case: "nom")', "Firefox"),
        ('-brand-short-name(case: "gen")', "Firefoxu"),
        ('-brand-short-name(case: "dat")', "Firefoxu"),
        ('-brand-short-name(case: "acc")', "Firefox"),
        ('-brand-short-name(case: "loc")', "Firefoxe"),
        ('-brand-short-name(case: "ins")', "Firefoxom"),
    ]


def test_render_attributes():
    renderings = render_unit(SK["bookmark-menu-item"], "sk-SK", {"shortcut": VarType.STRING})
    assert [r.path for r in renderings] == [".label", ".accesskey", ".tooltiptext"]
    assert renderings[2].text == "Pridať túto stránku do záložiek (Example)"


def test_render_reports_unknown_function():
    (unit,) = parse_resource("m = { FOO($x) }\n")
    (rendering,) = render_unit(unit, "sk-SK", {"x": VarType.STRING})
    assert rendering.errors == ("FluentReferenceError: Unknown function: FOO",)
