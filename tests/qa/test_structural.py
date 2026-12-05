"""Fixture tests for the structural rules (plan 003, family A).

Each case is a source entry, a translation and the issues it must produce. Every rule
has at least one firing and one clean case.
"""

import pytest

from native.fluent import parse_file, parse_resource
from native.qa import RULES, Severity, validate_text, validate_unit
from native.terms import term_attribute_values

from ..conftest import FIXTURES

SOURCE = {u.id: u for u in parse_file(FIXTURES / "browser.ftl")}
SK_BROWSER = {u.id: u for u in parse_file(FIXTURES / "sk-browser.ftl")}
SK_TERMS = {u.id: u for u in parse_resource((FIXTURES / "sk-terms.ftl").read_text())}
ALLOWED = term_attribute_values(list(SOURCE.values()))
SK_BRAND = {"-brand-short-name": SK_BROWSER["-brand-short-name"]}


def unit(ftl: str):
    (parsed,) = parse_resource(ftl)
    return parsed


def issues(source, target: str, locale="sk-SK", term_defs=None, rule_prefix=None):
    """(rule_id, detail) of every issue, optionally only rules starting with a prefix."""
    src = SOURCE[source] if source in SOURCE else unit(source)
    allowed = ALLOWED.get(src.id, {})
    result = validate_text(src, locale, target, term_defs or {}, allowed)
    return [
        (i.rule_id, i.detail)
        for i in result.issues
        if rule_prefix is None or i.rule_id.startswith(rule_prefix)
    ]


def rule_ids(*args, **kwargs):
    return [rule_id for rule_id, _ in issues(*args, **kwargs)]


def test_rule_ids_are_unique_and_namespaced():
    ids = [r.id for r in RULES]
    assert len(ids) == len(set(ids))
    assert all(i.startswith("ftl.") for i in ids)


def test_human_style_slovak_reference_is_clean():
    for unit_id, src in SOURCE.items():
        result = validate_unit(
            src, "sk-SK", SK_BROWSER[unit_id], SK_BRAND, ALLOWED.get(unit_id, {})
        )
        assert result.issues == (), unit_id


@pytest.mark.parametrize("locale", ["en-GB", "es-ES", "es-MX"])
def test_source_is_structurally_valid_for_one_other_locales(locale):
    for src in SOURCE.values():
        assert validate_unit(src, locale, src, {}, ALLOWED.get(src.id, {})).issues == ()


def test_sk_terms_fixture_is_clean():
    for unit_id in ("update-restart", "downloads-remaining"):
        result = validate_unit(SOURCE[unit_id], "sk-SK", SK_TERMS[unit_id], SK_TERMS, {})
        assert result.issues == (), unit_id


# --- ftl.parse / ftl.id -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("target", "detail"),
    [
        (None, "no entry was returned"),
        ("  \n", "no entry was returned"),
        ("newtab-welcome = Ahoj\nother = x\n", "expected exactly one entry, got 2"),
        ("# just a comment\n", "expected exactly one entry, got 0"),
    ],
)
def test_parse(target, detail):
    assert issues("newtab-welcome", target) == [("ftl.parse", detail)]


def test_parse_reports_fluent_error():
    ((rule_id, detail),) = issues("newtab-welcome", "newtab-welcome = { $count")
    assert rule_id == "ftl.parse"
    assert detail.startswith("invalid Fluent (line ")
    assert "E0003" in detail


MARKUP = 'usage-left = <span data-l10n-name="usage">{ $used } GB</span> of { $max } GB left\n'


def test_missing_id_is_added_and_reported_as_a_warning():
    text = '<span data-l10n-name="usage">{ $used } GB</span> z { $max } GB k dispozícii'
    result = validate_text(unit(MARKUP), "sk-SK", text)
    assert [(i.rule_id, i.severity) for i in result.issues] == [("ftl.id.added", Severity.WARNING)]
    assert result.ftl is not None and result.ftl.startswith("usage-left = ")
    assert result.errors == ()


def test_missing_id_is_added_before_attributes_and_to_selects():
    source = "restart = Yes, restart { -brand-short-name }\n    .accesskey = Y\n"
    result = validate_text(
        unit(source), "es-ES", "Sí, reiniciar { -brand-short-name }\n    .accesskey = S"
    )
    assert [i.rule_id for i in result.issues] == ["ftl.id.added"]
    assert result.ftl.startswith("restart = Sí, reiniciar")
    select = "lost = { $n ->\n    [one] Lost { $n } packet\n   *[other] Lost { $n } packets\n}\n"
    text = "{ $n ->\n    [one] Perdido { $n } paquete\n   *[other] Perdidos { $n } paquetes\n}"
    assert [i.rule_id for i in validate_text(unit(select), "es-ES", text).issues] == [
        "ftl.id.added"
    ]


def test_missing_id_is_not_added_when_the_shape_is_wrong():
    # Attributes without an ID would otherwise read as a value containing ".label = x".
    source = "menu =\n    .label = Open\n    .accesskey = O\n"
    assert rule_ids(source, ".label = Abrir\n.accesskey = A") == ["ftl.parse"]
    # A value where the source has attributes only, and where the attributes differ.
    assert rule_ids(source, "Abrir") == ["ftl.parse"]
    two = "two = Open\n    .accesskey = O\n"
    assert rule_ids(two, "Abrir\n    .label = x") == ["ftl.parse"]


def test_missing_id_is_not_added_to_broken_fluent():
    assert rule_ids(MARKUP, "{ $used GB") == ["ftl.parse"]


def test_id():
    assert issues("newtab-welcome", "newtab-welcom = Vitajte\n") == [
        ("ftl.id", "the entry ID is 'newtab-welcom'; it must be 'newtab-welcome'")
    ]


def test_term_and_message_ids_differ():
    assert rule_ids("-brand-short-name", "brand-short-name = Firefox\n") == ["ftl.id"]


def test_comment_in_output_is_ignored():
    assert issues("newtab-welcome", "# Vitajte\nnewtab-welcome = Vitajte\n") == []


# --- value, attributes, variables, functions, references --------------------------------


def test_value_missing():
    assert issues("newtab-welcome", "newtab-welcome =\n    .label = Vitajte\n") == [
        ("ftl.value", "the source has a value but the translation has none"),
        ("ftl.attributes", "unexpected attribute .label (not in the source)"),
    ]


def test_value_added():
    target = (
        "bookmark-menu-item = Záložka\n    .label = Pridať\n    .accesskey = P\n"
        "    .tooltiptext = Pridať ({ $shortcut })\n"
    )
    assert issues("bookmark-menu-item", target) == [
        ("ftl.value", "the translation has a value but the source has only attributes")
    ]


def test_attributes():
    target = "bookmark-menu-item =\n    .label = Pridať\n    .accesskey = P\n    .title = x\n"
    assert issues("bookmark-menu-item", target, rule_prefix="ftl.attributes") == [
        ("ftl.attributes", "missing attribute .tooltiptext"),
        ("ftl.attributes", "unexpected attribute .title (not in the source)"),
    ]


def test_variables():
    target = "account-greeting = Dobrý deň, { $name }!\n"
    assert issues("account-greeting", target) == [
        ("ftl.variables", "missing variable { $user }"),
        ("ftl.variables", "unknown variable { $name }: variables must not be renamed or added"),
    ]


def test_variable_may_move():
    assert issues("tabs-from-site", "tabs-from-site = Z { $site }: { $count } kariet\n") == []


def test_functions():
    target = "last-synced = Posledná synchronizácia { $date }\n"
    assert issues("last-synced", target) == [
        ("ftl.functions", "$date is no longer formatted with DATETIME(); keep the call")
    ]


def test_functions_options_may_change():
    target = 'last-synced = Synchronizované { DATETIME($date, dateStyle: "long") }\n'
    assert issues("last-synced", target) == []


def test_terms():
    target = "update-restart = Reštartujte prehliadač kvôli aktualizácii\n"
    assert issues("update-restart", target) == [
        ("ftl.terms", "missing term reference { -brand-short-name }")
    ]
    target = 'newtab-welcome = Vitajte v { -brand-short-name(case: "loc") }\n'
    assert rule_ids("newtab-welcome", target) == ["ftl.terms"]


def test_messages():
    assert issues("about-dialog-title", "about-dialog-title = O aplikácii\n") == [
        ("ftl.messages", "missing message reference { newtab-welcome }")
    ]


# --- ftl.term.arguments -----------------------------------------------------------------


def test_term_argument_must_be_a_defined_case():
    target = 'update-restart = Reštartujte { -brand-short-name(case: "abl") }\n'
    assert issues("update-restart", target, term_defs=SK_BRAND) == [
        (
            "ftl.term.arguments",
            "{ -brand-short-name(case: \"abl\") }: 'abl' is not defined; "
            "use one of nom, gen, dat, acc, loc, ins",
        )
    ]


def test_term_argument_without_variants():
    es_brand = {"-brand-short-name": unit("-brand-short-name = Firefox\n    .gender = masculine\n")}
    target = 'update-restart = Reinicia { -brand-short-name(case: "acc") }\n'
    assert issues("update-restart", target, locale="es-ES", term_defs=es_brand) == [
        (
            "ftl.term.arguments.unused",
            '{ -brand-short-name(case: "acc") }: the es-ES definition has no $case variants',
        )
    ]


def test_term_argument_unchecked_without_definition():
    target = 'update-restart = Reštartujte { -brand-short-name(case: "abl") }\n'
    assert issues("update-restart", target) == []


# --- ftl.select -------------------------------------------------------------------------


def test_select_removed():
    assert issues("shortcut-hint", "shortcut-hint = Stlačte Ctrl+Shift+T\n") == [
        ("ftl.variables", "missing variable { $platform }"),
        ("ftl.select", "missing the select on $platform in the value"),
    ]


def test_select_keys_changed():
    target = (
        "shortcut-hint =\n    { $platform ->\n        [mac] Stlačte Cmd+Shift+T\n"
        "       *[other] Stlačte Ctrl+Shift+T\n    }\n"
    )
    assert issues("shortcut-hint", target) == [
        (
            "ftl.select",
            "the select on $platform in the value has variants [mac] *[other]; "
            "keep the source's [macos] *[other]",
        )
    ]


def test_non_plural_select_cannot_be_added():
    target = (
        "tabs-from-site =\n    { $site ->\n        [google] x { $count }\n"
        "       *[other] y { $count }\n    }\n"
    )
    assert issues("tabs-from-site", target) == [
        (
            "ftl.select",
            "unexpected select on $site in the value; only plural selects on source "
            "variables may be added",
        )
    ]


def test_added_plural_select_is_allowed_and_checked():
    target = (
        "tabs-from-site =\n    { $count ->\n        [one] { $count } karta z { $site }\n"
        "       *[other] { $count } kariet z { $site }\n    }\n"
    )
    assert issues("tabs-from-site", target) == [
        (
            "ftl.plural.coverage",
            "the plural select on $count in the value is missing few (few = 2, 3, 4)",
        )
    ]


# --- plurals ----------------------------------------------------------------------------


def downloads(*variants: str) -> str:
    lines = "\n".join(f"        {v}" for v in variants)
    return f"downloads-remaining =\n    {{ $count ->\n{lines}\n    }}\n"


def test_plural_category_not_in_locale():
    target = downloads("[one] a", "[two] b", "[few] c", "*[other] d")
    assert issues("downloads-remaining", target, rule_prefix="ftl.plural") == [
        (
            "ftl.plural.categories",
            "[two] in the plural select on $count is not an sk-SK plural category; "
            "use one, few, many, other",
        )
    ]


def test_plural_with_invalid_key_is_still_checked_as_plural():
    target = downloads("[one] a", "[several] b", "*[other] d")
    assert rule_ids("downloads-remaining", target) == [
        "ftl.plural.categories",
        "ftl.plural.coverage",
    ]


def test_plural_exact_keys_only_from_source():
    target = downloads("[0] nič", "[one] a", "[few] b", "*[other] c")
    assert issues("downloads-remaining", target, rule_prefix="ftl.plural") == [
        (
            "ftl.plural.categories",
            "[0] in the plural select on $count: exact numeric keys are only allowed "
            "where the source has them",
        )
    ]
    tabs = "tabs-closed =\n    { $count ->\n        [0] Nič\n        [one] a\n        [few] b\n"
    assert issues("tabs-closed", tabs + "       *[other] c\n    }\n") == []


@pytest.mark.parametrize(
    ("locale", "variants", "expected"),
    [
        ("sk-SK", ("[one] a", "*[other] b"), "missing few (few = 2, 3, 4)"),
        ("es-ES", ("*[other] b",), "missing one (one = 1)"),
        ("es-ES", ("[one] a", "*[other] b"), None),
    ],
)
def test_plural_coverage(locale, variants, expected):
    found = issues("downloads-remaining", downloads(*variants), locale=locale)
    if expected is None:
        assert found == []
    else:
        assert found == [
            (
                "ftl.plural.coverage",
                f"the plural select on $count in the value is {expected}",
            )
        ]


def test_plural_decimals_warning():
    source = "file-size"
    target = SK_BROWSER["file-size"].source.replace(
        "        [many] { NUMBER($size, maximumFractionDigits: 1) } megabajta\n", ""
    )
    assert issues(source, target) == [
        (
            "ftl.plural.decimals",
            "the plural select on NUMBER($size, maximumFractionDigits: 1) can show decimals "
            "but has no [many] (many = 0.5, 1.5, 2.5)",
        )
    ]
    result = validate_text(SOURCE[source], "sk-SK", target)
    assert result.issues[0].severity is Severity.WARNING


def test_plural_decimals_ignores_integer_counts():
    target = downloads("[one] a", "[few] b", "*[other] c")
    assert issues("downloads-remaining", target) == []


def test_plural_default():
    target = downloads("*[one] a", "[few] b", "[other] c")
    assert issues("downloads-remaining", target) == [
        ("ftl.plural.default", "the plural select on $count defaults to *[one]")
    ]


def test_nested_plural_is_checked():
    target = SK_BROWSER["nested-select"].source.replace(
        "                [few] { $count } okná\n", ""
    )
    assert rule_ids("nested-select", target) == ["ftl.plural.coverage"]


# --- markup -----------------------------------------------------------------------------


def test_markup_preserved():
    target = (
        'privacy-notice = Prečítajte si <a data-l10n-name="privacy">oznámenie</a> '
        "pre <b>podrobnosti</b>.\n"
    )
    assert issues("privacy-notice", target) == [
        ("ftl.markup", "missing markup </strong>"),
        ("ftl.markup", 'missing markup <a data-l10n-name="privacy-link">'),
        ("ftl.markup", "missing markup <strong>"),
        ("ftl.markup", "unexpected markup </b> (not in the source)"),
        ("ftl.markup", 'unexpected markup <a data-l10n-name="privacy"> (not in the source)'),
        ("ftl.markup", "unexpected markup <b> (not in the source)"),
    ]


def test_markup_may_move_and_change_attributes():
    target = (
        'privacy-notice = <strong>Podrobnosti</strong> nájdete v <a class="x" '
        'data-l10n-name="privacy-link">oznámení</a>.\n'
    )
    assert issues("privacy-notice", target) == []


def test_markup_balance():
    target = (
        'privacy-notice = Prečítajte si <a data-l10n-name="privacy-link">oznámenie '
        "</strong>pre <strong>podrobnosti</a>.\n"
    )
    assert issues("privacy-notice", target) == [
        ("ftl.markup", "</strong> without an open <strong> in the value"),
        ("ftl.markup", "</a> without an open <a> in the value"),
        ("ftl.markup", "<strong> is never closed in the value"),
        ("ftl.markup", "<a> is never closed in the value"),
    ]


def test_markup_void_and_self_closing_tags():
    source = 'line-break = One<br>two<img data-l10n-name="icon"/>\n'
    assert issues(source, 'line-break = Jeden<br>dva<img data-l10n-name="icon"/>\n') == []


# --- access keys ------------------------------------------------------------------------


def bookmark(label: str, key: str) -> str:
    return (
        f"bookmark-menu-item =\n    .label = {label}\n    .accesskey = {key}\n"
        "    .tooltiptext = Pridať ({ $shortcut })\n"
    )


@pytest.mark.parametrize(
    ("label", "key", "expected"),
    [
        ("Pridať do záložiek", "z", None),
        ("Pridať do záložiek", "Ž", None),  # case-insensitive
        ("Pridať do záložiek", "B", '.accesskey "B" does not appear in the label'),
        ("Pridať do záložiek", "Pr", '.accesskey "Pr" must be a single character'),
    ],
)
def test_accesskey(label, key, expected):
    found = issues("bookmark-menu-item", bookmark(label, key))
    if expected is None:
        assert found == []
    else:
        ((rule_id, detail),) = found
        assert rule_id == "ftl.accesskey"
        assert detail.startswith(expected)


def test_accesskey_from_term_definition():
    source = "restart-item =\n    .label = Restart { -brand-short-name }\n    .accesskey = F\n"
    target = (
        'restart-item =\n    .label = Reštartovať { -brand-short-name(case: "acc") }\n'
        "    .accesskey = F\n"
    )
    assert issues(source, target, term_defs=SK_BRAND) == []
    assert issues(source, target.replace("= F", "= Q"), term_defs=SK_BRAND) != []
    # Without the term definition the key may come from the term: not reported.
    assert issues(source, target.replace("= F", "= Q")) == []


# --- term definitions -------------------------------------------------------------------


def brand(value: str, gender: str = "masculine") -> str:
    return f"-brand-short-name =\n{value}\n    .gender = {gender}\n"


CASES = "\n".join(
    [
        "    { $case ->",
        "       *[nom] Firefox",
        "        [gen] Firefoxu",
        "        [dat] Firefoxu",
        "        [acc] Firefox",
        "        [loc] Firefoxe",
        "        [ins] Firefoxom",
        "    }",
    ]
)


def test_term_attribute_values_are_not_translated():
    assert issues("-brand-short-name", brand(CASES, "mužský")) == [
        (
            "ftl.term.attributes",
            ".gender = mužský is not allowed; use one of feminine, masculine "
            "(attribute values are identifiers, never translated)",
        )
    ]
    assert issues("-brand-short-name", brand(CASES, "feminine")) == []


def test_term_without_cases_is_a_warning_in_slovak():
    assert issues("-brand-short-name", brand("    Firefox")) == [
        (
            "ftl.term.no-cases",
            "the sk-SK value has no $case variants *[nom], [gen], [dat], [acc], [loc], [ins]",
        )
    ]
    assert issues("-brand-short-name", brand("    Firefox"), locale="es-ES") == []


def test_term_cases_keys_and_default():
    value = CASES.replace("        [ins] Firefoxom", "        [voc] Firefox").replace(
        "       *[nom] Firefox\n        [gen] Firefoxu",
        "        [nom] Firefox\n       *[gen] Firefoxu",
    )
    assert issues("-brand-short-name", brand(value), rule_prefix="ftl.term") == [
        ("ftl.term.cases", "the $case select is missing ins"),
        (
            "ftl.term.cases",
            "the $case select has unknown cases voc; use *[nom], [gen], [dat], [acc], [loc], [ins]",
        ),
        ("ftl.term.cases", "the $case select must default to *[nom], not *[gen]"),
    ]


def test_term_uninflected_warning():
    flat = CASES.replace("Firefoxu", "Firefox").replace("Firefoxe", "Firefox")
    flat = flat.replace("Firefoxom", "Firefox")
    assert issues("-brand-short-name", brand(flat)) == [
        (
            "ftl.term.uninflected",
            'all 6 case forms are "Firefox"; inflect them unless the name is indeclinable',
        )
    ]


# --- ftl.render -------------------------------------------------------------------------


def test_render_unknown_function():
    target = "last-synced = Synchronizované { DATE($date) }\n"
    assert issues("last-synced", target) == [
        ("ftl.functions", "$date is no longer formatted with DATETIME(); keep the call"),
        (
            "ftl.render",
            "value with $date=2026-01-15T09:30:00: FluentReferenceError: Unknown function: DATE",
        ),
    ]


def test_render_missing_term_attribute():
    sk_brand = {"-brand-short-name": unit("-brand-short-name = Firefox\n")}
    target = SK_BROWSER["brand-updated"].source
    assert issues("brand-updated", target, term_defs=sk_brand) == [
        (
            "ftl.render",
            "value with no arguments: FluentReferenceError: Unknown attribute: "
            "-brand-short-name.gender",
        )
    ]


# --- false positives found on the Firefox references (qa-v2) ----------------------------


def plural(*variants: str, shown: bool = False) -> str:
    text = "{ $n } x" if shown else "x"
    lines = "\n".join(f"        {v} {text}" for v in variants)
    return f"m =\n    {{ $n ->\n{lines}\n    }}\n"


@pytest.mark.parametrize(
    ("source", "target", "locale", "missing"),
    [
        # [1] covers "one"; without the number on screen Slovak needs no "few".
        (plural("[1]", "*[other]"), plural("[1]", "*[other]"), "sk-SK", False),
        (plural("[1]", "*[other]"), plural("[1]", "*[other]"), "es-ES", False),
        # With the number on screen it does.
        (
            plural("[1]", "*[other]", shown=True),
            plural("[1]", "*[other]", shown=True),
            "sk-SK",
            True,
        ),
        # A default-only source never shows 1, but Slovak still needs "few" for 2-4.
        (plural("*[other]", shown=True), plural("*[other]", shown=True), "es-ES", False),
        (plural("*[other]", shown=True), plural("*[other]", shown=True), "sk-SK", True),
        # A source that does distinguish "one" waives nothing.
        (plural("[one]", "*[other]"), plural("*[other]"), "es-ES", True),
        (plural("[one]", "*[other]"), plural("[one]", "*[other]"), "sk-SK", True),
    ],
)
def test_plural_coverage_follows_the_source(source, target, locale, missing):
    found = rule_ids(source, target, locale=locale)
    assert found == (["ftl.plural.coverage"] if missing else [])


def test_single_variant_select_may_be_dropped():
    assert issues(plural("*[other]", shown=True), "m = { $n } x\n", locale="es-ES") == []
    assert rule_ids(plural("[one]", "*[other]", shown=True), "m = { $n } x\n") == ["ftl.select"]


def test_text_that_looks_like_a_tag_may_be_translated():
    assert issues("m = <anonymous> <no label>\n", "m = <anonymná> <bez názvu>\n") == []
    assert rule_ids("m = <moz-x>a</moz-x>\n", "m = a\n") == ["ftl.markup"] * 2
    source = 'm = <embed data-l10n-name="x">\n'
    assert rule_ids(source, "m = nič\n") == ["ftl.markup"]


def test_term_may_add_attributes_but_messages_may_not():
    target = "-t = Pocket\n    .gender = masculine\n"
    assert rule_ids("-t = Pocket\n", target, locale="es-ES") == []
    assert rule_ids("m = Pocket\n", "m = Pocket\n    .x = y\n") == ["ftl.attributes"]


def test_nested_case_selects_are_checked():
    source = "-t =\n    { $form ->\n        [a] Window\n       *[b] Windows\n    }\n"
    nested = (
        "-t =\n    { $form ->\n        [a]\n            { $case ->\n"
        "               *[nom] Okno\n                [gen] Okna\n            }\n"
        "       *[b] Okná\n    }\n"
    )
    assert issues(source, nested) == [
        ("ftl.term.cases", "the $case select is missing dat, acc, loc, ins")
    ]


def test_accesskey_outside_the_source_label_is_allowed():
    source = "m =\n    .label = Inspect\n    .accesskey = Q\n"
    target = "m =\n    .label = Preskúmať\n    .accesskey = Q\n"
    assert issues(source, target) == []
    assert rule_ids(source, target.replace("= Q", "= X")) == ["ftl.accesskey"]
    result = validate_text(unit(source), "sk-SK", target.replace("= Q", "= X"))
    assert result.issues[0].severity is Severity.WARNING


def test_platform_function_renders():
    source = "m =\n    { PLATFORM() ->\n        [macos] a\n       *[other] b\n    }\n"
    assert issues(source, source) == []


def test_rendering_error_shared_with_the_source_is_not_reported():
    source = "m = { NUMBER($n, maxFractionalUnits: 2) }\n"
    assert issues(source, source) == []


def test_rule_applies_whenever_it_fires():
    """`applies` is the denominator of the calibration, so it must not miss a firing."""
    translated = list(SK_BROWSER.values())
    cases = [
        (src, unit(src.id + t.source[len(t.id) :]))
        for src in SOURCE.values()
        for t in translated
        if src.kind is t.kind
    ]
    for src, target in cases:
        result = validate_unit(src, "sk-SK", target, SK_BRAND, ALLOWED.get(src.id, {}))
        assert {i.rule_id for i in result.issues} <= set(result.applicable)


def test_self_reference_is_reported_not_a_crash():
    found = issues("newtab-welcome", "newtab-welcome = { newtab-welcome }\n")
    assert found[-1] == (
        "ftl.render",
        "value with no arguments: RecursionError: the entry references itself",
    )


def test_dropped_term_is_reported_even_if_a_select_still_uses_it():
    brand_updated = SK_BROWSER["brand-updated"].source
    target = brand_updated.replace("{ -brand-short-name } bol", "Prehliadač bol").replace(
        "{ -brand-short-name } bola", "Aplikácia bola"
    )
    target = target.replace("{ -brand-short-name }", "Aplikácia")
    assert issues("brand-updated", target) == [
        ("ftl.terms", "missing term reference { -brand-short-name }")
    ]
