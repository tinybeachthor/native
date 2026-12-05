from native.fluent import SelectKind, TermUse, VariableUse, target_contract


def test_plain_message_has_empty_contract(browser_contracts):
    c = browser_contracts["newtab-welcome"]
    assert c.has_value
    assert c.variables == ()
    assert c.terms == ()
    assert c.selects == ()
    assert c.markup == ()


def test_variables_are_collected_once_and_sorted(browser_contracts):
    c = browser_contracts["tabs-from-site"]
    assert c.variables == (VariableUse("count"), VariableUse("site"))
    assert c.variable_names == {"count", "site"}


def test_plural_select(browser_contracts):
    c = browser_contracts["downloads-remaining"]
    (select,) = c.selects
    assert select.kind is SelectKind.PLURAL
    assert select.selector == "$count"
    assert select.variable == "count"
    assert select.keys == ("one", "other")
    assert select.default == "other"
    assert c.variables == (VariableUse("count", as_selector=True),)


def test_number_function_selector(browser_contracts):
    c = browser_contracts["file-size"]
    (select,) = c.selects
    assert select.kind is SelectKind.PLURAL
    assert select.variable == "size"
    assert select.selector == "NUMBER($size, maximumFractionDigits: 1)"
    assert c.variables == (VariableUse("size", functions=("NUMBER",), as_selector=True),)


def test_numeric_key_is_still_plural(browser_contracts):
    (select,) = browser_contracts["tabs-closed"].selects
    assert select.kind is SelectKind.PLURAL
    assert select.keys == ("0", "one", "other")


def test_term_reference(browser_contracts):
    assert browser_contracts["update-restart"].terms == (TermUse("-brand-short-name"),)


def test_term_attribute_select(browser_contracts):
    c = browser_contracts["brand-updated"]
    (select,) = c.selects
    assert select.kind is SelectKind.TERM_ATTRIBUTE
    assert select.selector == "-brand-short-name.gender"
    assert select.variable is None
    assert TermUse("-brand-short-name", attribute="gender") in c.terms
    assert TermUse("-brand-short-name") in c.terms


def test_attributes_without_value(browser_contracts):
    c = browser_contracts["bookmark-menu-item"]
    assert not c.has_value
    assert c.attributes == ("label", "accesskey", "tooltiptext")
    assert c.variable_names == {"shortcut"}


def test_markup_is_normalised(browser_contracts):
    assert browser_contracts["privacy-notice"].markup == (
        '<a data-l10n-name="privacy-link">',
        "</a>",
        "<strong>",
        "</strong>",
    )


def test_message_reference(browser_contracts):
    assert browser_contracts["about-dialog-title"].message_refs == ("newtab-welcome",)


def test_string_select_is_not_plural(browser_contracts):
    (select,) = browser_contracts["shortcut-hint"].selects
    assert select.kind is SelectKind.OTHER
    assert select.keys == ("macos", "other")


def test_nested_selects_record_depth(browser_contracts):
    outer, inner = browser_contracts["nested-select"].selects
    assert (outer.kind, outer.depth) == (SelectKind.OTHER, 0)
    assert (inner.kind, inner.depth, inner.variable) == (SelectKind.PLURAL, 1, "count")


def test_datetime_function(browser_contracts):
    assert browser_contracts["last-synced"].variables == (
        VariableUse("date", functions=("DATETIME",)),
    )


def test_term_definition_parameters(browser_contracts):
    c = browser_contracts["-brand-short-name"]
    assert c.attributes == ("gender",)
    assert c.selects == ()


def test_slovak_term_with_case_argument(sk_contracts):
    assert sk_contracts["update-restart"].terms == (
        TermUse("-brand-short-name", arguments=(("case", "acc"),)),
    )
    (select,) = sk_contracts["-brand-short-name"].selects
    assert select.selector == "$case"
    assert select.keys == ("nom", "gen", "dat", "acc", "loc", "ins")
    assert select.kind is SelectKind.OTHER  # case names are not plural categories


def test_target_contract_slovak_plurals(browser_contracts):
    tc = target_contract(browser_contracts["downloads-remaining"], "sk-SK")
    (plural,) = tc.plurals
    assert plural.required == ("one", "few", "other")
    assert plural.optional == ("many",)


def test_target_contract_spanish_and_english(browser_contracts):
    contract = browser_contracts["downloads-remaining"]
    for code in ("es-ES", "es-MX"):
        (plural,) = target_contract(contract, code).plurals
        assert (plural.required, plural.optional) == (("one", "other"), ("many",))
    (plural,) = target_contract(contract, "en-GB").plurals
    assert (plural.required, plural.optional) == (("one", "other"), ())


def test_target_contract_without_plurals(browser_contracts):
    assert target_contract(browser_contracts["newtab-welcome"], "sk-SK").plurals == ()


def test_slovak_target_covers_required_categories(sk_contracts):
    (select,) = sk_contracts["downloads-remaining"].selects
    (plural,) = target_contract(sk_contracts["downloads-remaining"], "sk-SK").plurals
    assert set(plural.required) <= set(select.keys)


def test_select_variable_for_every_variable_selector(browser_contracts):
    (select,) = browser_contracts["shortcut-hint"].selects
    assert (select.kind, select.variable) == (SelectKind.OTHER, "platform")


def test_number_selector_with_fraction_digits(browser_contracts):
    (select,) = browser_contracts["file-size"].selects
    assert select.decimals
    (select,) = browser_contracts["downloads-remaining"].selects
    assert not select.decimals
