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
