import pytest

from native.locales import (
    SOURCE_LOCALE,
    TARGET_LOCALES,
    from_mozilla_code,
    get_locale,
    plural_categories,
)


@pytest.mark.parametrize("code", [SOURCE_LOCALE, *TARGET_LOCALES])
def test_every_locale_has_config(code):
    config = get_locale(code)
    assert config.code == code
    assert "other" in config.plurals.all


@pytest.mark.parametrize(
    ("code", "required", "optional"),
    [
        ("en-US", ("one", "other"), ()),
        ("en-GB", ("one", "other"), ()),
        ("es-ES", ("one", "other"), ("many",)),
        ("es-MX", ("one", "other"), ("many",)),
        ("sk-SK", ("one", "few", "other"), ("many",)),
    ],
)
def test_plural_categories_from_cldr(code, required, optional):
    plurals = plural_categories(code)
    assert plurals.required == required
    assert plurals.optional == optional


def test_mozilla_code_mapping():
    assert get_locale("sk-SK").mozilla_code == "sk"
    assert from_mozilla_code("sk").code == "sk-SK"
    assert from_mozilla_code("es-MX").code == "es-MX"


def test_unknown_locale():
    with pytest.raises(KeyError):
        get_locale("fr-FR")


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("en-GB", "one = 1; other = 0, 2, 3, 4, 5, 6, …, 0.5, 1.5, 2.5"),
        ("es-MX", "one = 1; many = 1000000, 2000000; other = 0, 2, 3, 4, 5, 6, …, 0.5, 1.5, 2.5"),
        ("sk-SK", "one = 1; few = 2, 3, 4; many = 0.5, 1.5, 2.5; other = 0, 5, 6, 7, 8, 9, …"),
    ],
)
def test_plural_examples(code, expected):
    assert plural_categories(code).describe() == expected


def test_examples_cover_every_category():
    for code in (SOURCE_LOCALE, *TARGET_LOCALES):
        plurals = plural_categories(code)
        assert tuple(cat for cat, _ in plurals.examples) == plurals.all
        assert all(nums for _, nums in plurals.examples)


def test_slovak_term_cases():
    assert get_locale("sk-SK").term_cases == ("nom", "gen", "dat", "acc", "loc", "ins")
    assert get_locale("es-ES").term_cases == ()


@pytest.mark.parametrize(
    ("code", "decimal"),
    [("en-GB", ("other",)), ("es-ES", ("other",)), ("sk-SK", ("many",))],
)
def test_decimal_categories(code, decimal):
    assert plural_categories(code).decimal == decimal
